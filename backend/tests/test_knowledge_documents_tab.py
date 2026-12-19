"""Documents tab: per-home listing, safe download headers, storage keys, page cap, and delete ordering."""
from io import BytesIO
from pathlib import Path
from urllib.parse import unquote

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.modules.knowledge import service as knowledge_service
from app.modules.knowledge.extraction.errors import TooManyPagesError
from app.modules.knowledge.extraction.extractors import DocumentExtraction, ExtractionLimits, build_registry
from app.modules.knowledge.extraction.pdf import read_text_layer
from app.modules.knowledge.models import KnowledgeDocument
from app.modules.knowledge.router import content_disposition, download_headers
from app.modules.knowledge.storage import DocumentStorage
from tests.assistant_helpers import auth_headers
from tests.onboarding_helpers import complete_hybrid_onboarding

DOCS = "/knowledge/documents"
WARRANTY = "Panel warranty: 25 years linear performance. Inverter warranty: 5 years from installation.\n"


def _upload(client, headers, name: str, text: str, *, household_id: str | None = None, doc_type="installation_warranty"):
    data = {"doc_type": doc_type, "title": name.rsplit(".", 1)[0]}
    if household_id:
        data["household_id"] = household_id
    return client.post(DOCS, headers=headers, data=data, files={"file": (name, text.encode(), "text/plain")})


@pytest.fixture
def storage_dir(tmp_path, monkeypatch) -> Path:
    monkeypatch.setattr(settings, "KNOWLEDGE_STORAGE_DIR", str(tmp_path))
    return tmp_path


# --- per home ------------------------------------------------------------------------------------------


async def test_documents_are_listed_per_home_and_homeless_ones_show_everywhere(client, storage_dir):
    headers = await auth_headers(client, "docs-two-homes@example.com")
    home_a = await complete_hybrid_onboarding(client, headers)
    home_b = await complete_hybrid_onboarding(client, headers, create_new=True)
    a = await _upload(client, headers, "home-a.txt", WARRANTY + "home a", household_id=home_a)
    b = await _upload(client, headers, "home-b.txt", WARRANTY + "home b", household_id=home_b)
    legacy = await _upload(client, headers, "legacy.txt", WARRANTY + "before homes")
    assert a.status_code == b.status_code == legacy.status_code == 201, (a.text, b.text, legacy.text)
    assert a.json()["household_id"] == home_a and legacy.json()["household_id"] is None
    assert a.json()["filename"] == "home-a.txt"

    def titles(response) -> set[str]:
        assert response.status_code == 200, response.text
        return {doc["title"] for doc in response.json()}

    assert titles(await client.get(DOCS, headers=headers, params={"household_id": home_a})) == {"home-a", "legacy"}
    assert titles(await client.get(DOCS, headers=headers, params={"household_id": home_b})) == {"home-b", "legacy"}
    assert titles(await client.get(DOCS, headers=headers)) == {"home-a", "home-b", "legacy"}


async def test_another_users_home_is_a_404_for_listing_and_upload(client, storage_dir):
    owner = await auth_headers(client, "docs-owner@example.com")
    home = await complete_hybrid_onboarding(client, owner)
    await _upload(client, owner, "mine.txt", WARRANTY, household_id=home)
    stranger = await auth_headers(client, "docs-stranger@example.com")

    listing = await client.get(DOCS, headers=stranger, params={"household_id": home})
    upload = await _upload(client, stranger, "theirs.txt", WARRANTY + "x", household_id=home)

    assert listing.status_code == 404
    assert upload.status_code == 404


# --- download headers ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    ['बिजली बिल मार्च.pdf', 'my "quoted" bill.pdf', "semi;colon%20.txt", "line\r\nbreak.pdf", "back\\slash.md", "plain.pdf"],
)
def test_content_disposition_is_rfc5987_with_a_safe_ascii_fallback(name):
    header = content_disposition(name)

    assert header.startswith('attachment; filename="')
    fallback = header.split('filename="', 1)[1].split('"', 1)[0]
    assert fallback.isascii() and all(c not in fallback for c in '"\\;\r\n%')
    encoded = header.split("filename*=UTF-8''", 1)[1]
    assert encoded.isascii() and " " not in encoded and '"' not in encoded and ";" not in encoded
    assert "\r" not in header and "\n" not in header
    expected = name.replace("\\", "/").rsplit("/", 1)[-1].strip()
    assert unquote(encoded) == expected  # the exact name survives, extension included
    assert Path(fallback).suffix == Path(expected).suffix


def test_content_disposition_never_carries_a_path_or_an_empty_name():
    assert unquote(content_disposition("../../etc/passwd").split("''", 1)[1]) == "passwd"
    assert 'filename="document"' in content_disposition("   ")


def test_download_headers_forbid_sniffing_and_shared_caching():
    headers = download_headers("bill.pdf")
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Cache-Control"] == "private, no-store"


async def test_download_sends_the_exact_name_and_the_safety_headers(client, storage_dir):
    headers = await auth_headers(client, "docs-download@example.com")
    created = await _upload(client, headers, 'वारंटी 2025.txt', WARRANTY)  # httpx percent-encodes quotes in multipart names
    assert created.status_code == 201, created.text

    response = await client.get(f"{DOCS}/{created.json()['id']}/file", headers=headers)

    assert response.status_code == 200
    assert response.content == WARRANTY.encode()
    disposition = response.headers["content-disposition"]
    assert unquote(disposition.split("filename*=UTF-8''", 1)[1]) == 'वारंटी 2025.txt'
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "private, no-store"


# --- storage keys --------------------------------------------------------------------------------------


@pytest.mark.parametrize("key", ["", "../x", "a/../../x", "/etc/passwd"])
def test_storage_rejects_keys_that_could_escape_the_root(tmp_path, key):
    with pytest.raises(ValueError):
        DocumentStorage(tmp_path / "root").read(key)


def test_storage_rejects_a_symlink_out_of_the_root(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    (tmp_path / "outside").mkdir()
    (root / "link").symlink_to(tmp_path / "outside", target_is_directory=True)
    with pytest.raises(ValueError):
        DocumentStorage(root).save("link/file.txt", b"x")


def test_storage_round_trip_for_a_normal_key(tmp_path):
    store = DocumentStorage(tmp_path)
    store.save("private/u1/doc.pdf", b"pdf")
    assert store.read("private/u1/doc.pdf") == b"pdf"
    store.delete("private/u1/doc.pdf")
    assert not (tmp_path / "private" / "u1").exists()


# --- page cap ------------------------------------------------------------------------------------------


def _blank_pdf(pages: int) -> bytes:
    from pypdf import PdfWriter

    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=72, height=72)
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def test_a_pdf_over_the_page_cap_is_refused_before_any_text_is_extracted():
    with pytest.raises(TooManyPagesError) as caught:
        read_text_layer(_blank_pdf(4), max_pages=3)
    assert caught.value.pages == 4 and caught.value.limit == 3
    layer = read_text_layer(_blank_pdf(3), max_pages=3)  # blank pages: within the cap, no text
    assert [page.text for page in layer] == ["", "", ""]


async def test_upload_over_the_page_cap_gets_a_plain_message(client, storage_dir, monkeypatch):
    capped = DocumentExtraction(build_registry(None, ExtractionLimits(max_pages=2)))
    monkeypatch.setattr(knowledge_service, "get_document_extraction", lambda: capped)
    headers = await auth_headers(client, "docs-pages@example.com")
    response = await client.post(
        DOCS, headers=headers, data={"doc_type": "installation_warranty", "title": "Huge"},
        files={"file": ("huge.pdf", _blank_pdf(3), "application/pdf")},
    )
    assert response.status_code == 422 and response.json()["error"]["code"] == "knowledge_rejected"
    assert "at most 2 pages" in response.json()["error"]["message"]


async def test_parsing_runs_in_a_worker_thread(client, storage_dir, monkeypatch):
    import threading

    seen: list[str] = []
    real = DocumentExtraction.process

    def spy(self, *args, **kwargs):
        seen.append(threading.current_thread().name)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(DocumentExtraction, "process", spy)
    headers = await auth_headers(client, "docs-thread@example.com")
    assert (await _upload(client, headers, "thread.txt", WARRANTY)).status_code == 201
    assert seen and seen[0] != threading.main_thread().name


# --- delete ordering -----------------------------------------------------------------------------------


async def test_delete_removes_the_file_only_after_the_row_is_committed(client, db_session, storage_dir, monkeypatch):
    headers = await auth_headers(client, "docs-delete@example.com")
    created = (await _upload(client, headers, "del.txt", WARRANTY)).json()
    key = (await db_session.execute(select(KnowledgeDocument.storage_key))).scalar_one()
    assert (storage_dir / key).is_file()

    order: list[str] = []
    real_commit, real_delete = db_session.commit, DocumentStorage.delete

    async def commit():
        order.append("commit")
        await real_commit()

    def delete(self, k):
        order.append("file")
        real_delete(self, k)

    monkeypatch.setattr(db_session, "commit", commit)
    monkeypatch.setattr(DocumentStorage, "delete", delete)
    assert (await client.delete(f"{DOCS}/{created['id']}", headers=headers)).status_code == 204
    assert order[:2] == ["commit", "file"]
    assert not (storage_dir / key).exists()


async def test_a_failed_commit_keeps_the_file(client, db_session, storage_dir, monkeypatch):
    headers = await auth_headers(client, "docs-delete-fail@example.com")
    created = (await _upload(client, headers, "keep.txt", WARRANTY)).json()
    key = (await db_session.execute(select(KnowledgeDocument.storage_key))).scalar_one()

    async def broken_commit():
        raise RuntimeError("database went away")

    monkeypatch.setattr(db_session, "commit", broken_commit)
    with pytest.raises(RuntimeError):
        await client.delete(f"{DOCS}/{created['id']}", headers=headers)
    assert (storage_dir / key).is_file()

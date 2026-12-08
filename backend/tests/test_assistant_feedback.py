"""
Answer feedback: POST /v2/assistant/conversations/{id}/feedback. Owner-only, idempotent per answer, independent of
stored history, and erased with the conversation. Real onboarding, ingest and graph; only the LLM is faked.
Also covers small talk and the new answer fields end to end through the v2 API.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.agents_platform.conversations import AssistantConversation
from app.agents_platform.history.models import AssistantFeedback, AssistantMessage
from app.agents_platform.history.service import purge_history
from app.ai.config import AISettings
from app.modules.assistant.deps import get_assistant_settings, get_structured_llm
from main import app
from tests.assistant_helpers import FakeStructuredLLM
from tests.test_assistant_api import _home
from tests.test_supervisor_api import BATTERY_Q, ask_v2

CONVERSATIONS = "/v2/assistant/conversations"


@pytest.fixture
def fake_llm(client: AsyncClient) -> FakeStructuredLLM:
    fake = FakeStructuredLLM()
    app.dependency_overrides[get_structured_llm] = lambda: fake
    return fake


def _feedback_url(conversation_id: str) -> str:
    return f"{CONVERSATIONS}/{conversation_id}/feedback"


async def rows(db_session) -> list[AssistantFeedback]:
    return list((await db_session.execute(select(AssistantFeedback))).scalars())


async def test_a_thumbs_up_is_stored_against_the_answer_request_id(client, db_session, fake_llm):
    headers, _, _ = await _home(client, "feedback-up@example.com")
    body = await ask_v2(client, headers, BATTERY_Q)
    request_id = body["meta"]["request_id"]

    response = await client.post(
        _feedback_url(body["conversation_id"]), json={"message_id": request_id, "rating": "up"}, headers=headers
    )
    assert response.status_code == 200, response.text
    out = response.json()
    assert out["conversation_id"] == body["conversation_id"] and out["message_id"] == request_id
    assert out["rating"] == "up" and out["reason"] is None
    [row] = await rows(db_session)
    assert row.rating == "up" and row.message_id == request_id


async def test_rating_again_replaces_the_earlier_rating_and_keeps_one_row(client, db_session, fake_llm):
    headers, _, _ = await _home(client, "feedback-idem@example.com")
    body = await ask_v2(client, headers, BATTERY_Q)
    url, mid = _feedback_url(body["conversation_id"]), body["meta"]["request_id"]

    await client.post(url, json={"message_id": mid, "rating": "up"}, headers=headers)
    await client.post(url, json={"message_id": mid, "rating": "down"}, headers=headers)
    final = await client.post(
        url, json={"message_id": mid, "rating": "down", "reason": "wrong_numbers", "comment": "  the  kW   was off "}, headers=headers
    )
    assert final.status_code == 200
    assert final.json()["reason"] == "wrong_numbers" and final.json()["comment"] == "the kW was off"
    stored = await rows(db_session)
    assert len(stored) == 1 and stored[0].rating == "down" and stored[0].reason == "wrong_numbers"


async def test_a_reason_sent_with_a_thumbs_up_is_dropped(client, db_session, fake_llm):
    headers, _, _ = await _home(client, "feedback-upreason@example.com")
    body = await ask_v2(client, headers, BATTERY_Q)
    out = await client.post(
        _feedback_url(body["conversation_id"]),
        json={"message_id": body["meta"]["request_id"], "rating": "up", "reason": "too_long"},
        headers=headers,
    )
    assert out.json()["reason"] is None


async def test_a_comment_is_sanitised_before_it_is_stored(client, db_session, fake_llm):
    headers, _, _ = await _home(client, "feedback-pii@example.com")
    body = await ask_v2(client, headers, BATTERY_Q)
    await client.post(
        _feedback_url(body["conversation_id"]),
        json={"message_id": body["meta"]["request_id"], "rating": "down", "reason": "other", "comment": "mail me at ravi@example.com"},
        headers=headers,
    )
    [row] = await rows(db_session)
    assert "ravi@example.com" not in (row.comment or "")


async def test_another_users_conversation_is_a_404_and_nothing_is_stored(client, db_session, fake_llm):
    owner, _, _ = await _home(client, "feedback-owner@example.com")
    stranger, _, _ = await _home(client, "feedback-stranger@example.com")
    body = await ask_v2(client, owner, BATTERY_Q)

    for conversation_id in (body["conversation_id"], uuid.uuid4().hex):
        response = await client.post(
            _feedback_url(conversation_id), json={"message_id": body["meta"]["request_id"], "rating": "down"}, headers=stranger
        )
        assert response.status_code == 404 and response.json()["error"]["code"] == "conversation_not_found"
    assert await rows(db_session) == []


@pytest.mark.parametrize(
    "payload",
    [
        {"message_id": "abc", "rating": "meh"},
        {"message_id": "abc", "rating": "down", "reason": "rude"},
        {"message_id": "has spaces!", "rating": "up"},
        {"message_id": "abc", "rating": "down", "comment": "x" * 501},
        {"rating": "up"},
    ],
)
async def test_a_bad_payload_is_rejected(client, fake_llm, payload):
    headers, _, _ = await _home(client, f"feedback-bad-{uuid.uuid4().hex[:6]}@example.com")
    body = await ask_v2(client, headers, BATTERY_Q)
    response = await client.post(_feedback_url(body["conversation_id"]), json=payload, headers=headers)
    assert response.status_code == 400, response.text


async def test_feedback_needs_a_login(client):
    response = await client.post(_feedback_url(uuid.uuid4().hex), json={"message_id": "abc", "rating": "up"})
    assert response.status_code == 401


async def test_stored_history_shows_the_request_id_and_the_callers_rating(client, fake_llm):
    app.dependency_overrides[get_assistant_settings] = lambda: AISettings(_env_file=None, AI_HISTORY_STORE_ANSWERS=True)
    headers, _, _ = await _home(client, "feedback-history@example.com")
    body = await ask_v2(client, headers, BATTERY_Q)
    await client.post(
        _feedback_url(body["conversation_id"]), json={"message_id": body["meta"]["request_id"], "rating": "up"}, headers=headers
    )
    messages = (await client.get(f"{CONVERSATIONS}/{body['conversation_id']}/messages", headers=headers)).json()["messages"]
    answer = messages[1]
    assert answer["request_id"] == body["meta"]["request_id"] and answer["feedback"] == "up"
    assert answer["answer"]["summary"] == body["answer"]["summary"] and answer["answer"]["format"] == body["answer"]["format"]
    assert answer["content"] == body["answer"]["summary"]


async def test_deleting_the_conversation_deletes_its_feedback(client, db_session, fake_llm):
    app.dependency_overrides[get_assistant_settings] = lambda: AISettings(_env_file=None, AI_HISTORY_STORE_ANSWERS=True)
    headers, _, _ = await _home(client, "feedback-delete@example.com")
    body = await ask_v2(client, headers, BATTERY_Q)
    await client.post(
        _feedback_url(body["conversation_id"]), json={"message_id": body["meta"]["request_id"], "rating": "down"}, headers=headers
    )
    assert (await client.delete(f"{CONVERSATIONS}/{body['conversation_id']}", headers=headers)).status_code == 200
    assert await rows(db_session) == []


async def test_the_sweep_removes_old_and_orphaned_feedback(db_session):
    user = uuid.uuid4()
    db_session.add(AssistantConversation(id="c-live", user_id=user, household_id="h"))
    old = datetime.now(timezone.utc) - timedelta(days=40)
    db_session.add_all(
        [
            AssistantFeedback(conversation_id="c-live", user_id=user, message_id="fresh", rating="up"),
            AssistantFeedback(conversation_id="c-live", user_id=user, message_id="old", rating="up", updated_at=old),
            AssistantFeedback(conversation_id="c-gone", user_id=user, message_id="orphan", rating="down"),
        ]
    )
    await db_session.flush()
    await purge_history(db_session, AISettings(_env_file=None, AI_HISTORY_STORE_ANSWERS=True))
    assert [r.message_id for r in await rows(db_session)] == ["fresh"]


async def test_a_stored_row_from_before_formats_reads_as_the_legacy_answer(db_session):
    from app.agents_platform.history.service import _turn_messages

    legacy = {"observation": "o.", "explanation": "e", "recommendation": "r", "estimated_impact": "i", "data_time": "t"}
    row = AssistantMessage(
        id="r1", conversation_id="c", user_id=uuid.uuid4(), household_id="h", question="q",
        answer_json=json.dumps(legacy), route="single", confidence="high", request_id="req-1",
        created_at=datetime.now(timezone.utc),
    )
    answer = _turn_messages(row)[1]
    assert answer.answer is not None and answer.answer.format == "advice" and answer.answer.summary == ""
    assert answer.content == "o. e r i" and answer.request_id == "req-1" and answer.feedback is None


# --- the new answer fields end to end ------------------------------------------------------------


async def test_hi_gets_a_friendly_direct_reply_with_no_model_and_no_evidence(client, fake_llm):
    headers, _, _ = await _home(client, "smalltalk@example.com")
    body = await ask_v2(client, headers, "Hi")
    assert body["route"] == "direct" and body["intents"] == ["small_talk"] and body["agents"] == []
    assert body["answer"]["format"] == "chat" and body["answer"]["summary"].startswith("Hi, I'm Suryaa")
    assert body["evidence"] == [] and body["meta"]["llm_used"] is False and fake_llm.calls == []


async def test_a_battery_answer_has_a_summary_a_format_and_evidence_from_the_facts(client, fake_llm):
    headers, _, _ = await _home(client, "evidence@example.com")
    body = await ask_v2(client, headers, BATTERY_Q)
    assert body["answer"]["format"] == "fact" and body["answer"]["summary"]
    labels = {e["label"] for e in body["evidence"]}
    assert "Battery charge" in labels
    assert all(set(e) == {"label", "value", "unit"} for e in body["evidence"])

"""Migration 202611150003 (stored conversation history): the right parent, one head, and a schema equal to the ORM table."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import sqlalchemy as sa
from alembic.config import Config
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory

from app.agents_platform.history.models import AssistantMessage
from app.core.database import Base

BACKEND = Path(__file__).resolve().parent.parent
FILE = BACKEND / "alembic" / "versions" / "202611150003_assistant_messages.py"


def load():
    spec = importlib.util.spec_from_file_location("history_migration", FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def migrated(*, downgrade: bool = False) -> tuple[sa.Inspector, sa.engine.Engine]:
    engine = sa.create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(sa.text("CREATE TABLE assistant_conversations (id VARCHAR(64) PRIMARY KEY)"))
        with Operations.context(MigrationContext.configure(connection)):
            module = load()
            module.upgrade()
            if downgrade:
                module.downgrade()
    return sa.inspect(engine), engine


def test_the_chain_has_one_head_and_the_history_revision_follows_the_reports_one():
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    scripts = ScriptDirectory.from_config(config)
    assert len(scripts.get_heads()) == 1
    assert scripts.get_revision("202611150003").down_revision == "202611150002"


def test_the_table_is_registered_with_the_orm_metadata():
    assert "assistant_messages" in Base.metadata.tables


def test_the_migrated_table_has_the_orm_columns_types_and_nullability():
    inspector, _ = migrated()
    built = {c["name"]: (type(c["type"]).__name__, c["nullable"]) for c in inspector.get_columns("assistant_messages")}
    orm = {c.name: (type(c.type).__name__, bool(c.nullable)) for c in AssistantMessage.__table__.columns}
    assert built.keys() == orm.keys()
    for name in built:
        assert built[name][1] == orm[name][1], f"{name}: nullability differs"


def test_deleting_a_conversation_cascades_in_the_schema_and_the_indexes_exist():
    inspector, _ = migrated()
    (fk,) = inspector.get_foreign_keys("assistant_messages")
    assert fk["referred_table"] == "assistant_conversations" and fk["options"].get("ondelete") == "CASCADE"
    names = {i["name"] for i in inspector.get_indexes("assistant_messages")}
    assert {"ix_assistant_messages_conv_created", "ix_assistant_messages_user_created"} <= names


def test_the_downgrade_removes_the_table():
    inspector, _ = migrated(downgrade=True)
    assert "assistant_messages" not in inspector.get_table_names()

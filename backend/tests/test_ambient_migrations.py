"""The ambient migrations: one head, the right parent, and the schema they build matches the ORM tables column for column."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import sqlalchemy as sa
from alembic.config import Config
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory

from app.agents_platform.ambient.recommender.tables import RecommendationRow, RecommenderRun
from app.agents_platform.ambient.reporter.tables import ReportRow
from app.core.database import Base

BACKEND = Path(__file__).resolve().parent.parent
VERSIONS = BACKEND / "alembic" / "versions"


def script_directory() -> ScriptDirectory:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    return ScriptDirectory.from_config(config)


def load(revision_file: str):
    spec = importlib.util.spec_from_file_location(revision_file, VERSIONS / f"{revision_file}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_chain_has_a_single_head_and_the_ambient_revisions_follow_the_outbox_and_rules():
    scripts = script_directory()
    assert len(scripts.get_heads()) == 1, "two heads would make `alembic upgrade head` ambiguous"
    recommendations, reports = scripts.get_revision("202611150001"), scripts.get_revision("202611150002")
    assert recommendations.down_revision == "202611140004" and reports.down_revision == "202611150001"


def test_the_tables_are_registered_with_the_orm_metadata():
    assert {"recommendations", "recommender_runs", "reports"} <= set(Base.metadata.tables)


def columns(metadata_table: sa.Table) -> dict[str, tuple[str, bool]]:
    return {c.name: (type(c.type).__name__.replace("Uuid", "GUID"), bool(c.nullable)) for c in metadata_table.columns}


def migrated_metadata() -> sa.MetaData:
    """Run both migrations on an in-memory SQLite and reflect what they built."""
    engine = sa.create_engine("sqlite://")
    with engine.begin() as connection:
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            load("202611150001_recommendations").upgrade()
            load("202611150002_reports").upgrade()
            load("2026120406_recommendation_snooze").upgrade()
        reflected = sa.MetaData()
        reflected.reflect(connection)
    return reflected


def test_the_migrations_build_what_the_models_declare():
    reflected = migrated_metadata()
    for model in (RecommendationRow, RecommenderRun, ReportRow):
        table = model.__table__
        built = reflected.tables[table.name]
        assert {c.name for c in built.columns} == {c.name for c in table.columns}, table.name
        for column in table.columns:
            assert built.columns[column.name].nullable == column.nullable, f"{table.name}.{column.name} nullability"
        built_indexes = {tuple(c.name for c in i.columns) for i in built.indexes}
        model_indexes = {tuple(c.name for c in i.columns) for i in table.indexes}
        assert model_indexes <= built_indexes, f"{table.name}: indexes {model_indexes - built_indexes} are missing from the migration"
        built_unique = {tuple(sorted(c.name for c in u.columns)) for u in built.constraints if isinstance(u, sa.UniqueConstraint)}
        model_unique = {tuple(sorted(c.name for c in u.columns)) for u in table.constraints if isinstance(u, sa.UniqueConstraint)}
        assert model_unique <= built_unique, f"{table.name}: unique constraints {model_unique - built_unique} are missing"


def test_the_downgrades_remove_everything_they_created():
    engine = sa.create_engine("sqlite://")
    with engine.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            first, second = load("202611150001_recommendations"), load("202611150002_reports")
            snooze = load("2026120406_recommendation_snooze")
            first.upgrade()
            second.upgrade()
            snooze.upgrade()
            snooze.downgrade()
            assert "snooze_until" not in {c["name"] for c in sa.inspect(connection).get_columns("recommendations")}
            second.downgrade()
            first.downgrade()
        assert sa.inspect(connection).get_table_names() == []

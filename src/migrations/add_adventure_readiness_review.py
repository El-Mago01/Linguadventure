"""Create the authoring-readiness evidence table for an existing database."""

from __future__ import annotations

from sqlalchemy import inspect
from sqlalchemy.engine import Engine

from src.models import AdventureReadinessReview


class AuthoringReadinessMigrationError(RuntimeError):
    """The configured database cannot be migrated safely."""


def upgrade(engine: Engine) -> bool:
    try:
        inspector = inspect(engine)
        table_names = set(inspector.get_table_names())
    except Exception as exc:
        raise AuthoringReadinessMigrationError(
            "could not inspect the configured database"
        ) from exc
    required = {"adventure", "student"}
    missing = sorted(required - table_names)
    if missing:
        raise AuthoringReadinessMigrationError(
            "database is missing required tables: " + ", ".join(missing)
        )

    table_name = "adventure_readiness_review"
    if table_name in table_names:
        actual = {
            column["name"] for column in inspector.get_columns(table_name)
        }
        expected = {
            column.name
            for column in AdventureReadinessReview.__table__.columns
        }
        if actual != expected:
            raise AuthoringReadinessMigrationError(
                f"{table_name} has an unsupported schema; "
                f"missing={sorted(expected - actual)}, "
                f"unexpected={sorted(actual - expected)}"
            )
        return False

    try:
        AdventureReadinessReview.__table__.create(engine, checkfirst=False)
    except Exception as exc:
        raise AuthoringReadinessMigrationError(
            f"could not create {table_name}"
        ) from exc
    return True

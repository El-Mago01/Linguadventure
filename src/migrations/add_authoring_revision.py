"""Create the durable AI authoring revision table for an existing database."""

from __future__ import annotations

from sqlalchemy import inspect
from sqlalchemy.engine import Engine

from src.models import AuthoringRevision


class AuthoringHistoryMigrationError(RuntimeError):
    """The configured database cannot be migrated safely."""


def upgrade(engine: Engine) -> bool:
    try:
        inspector = inspect(engine)
        table_names = set(inspector.get_table_names())
    except Exception as exc:
        raise AuthoringHistoryMigrationError(
            "could not inspect the configured database"
        ) from exc
    required = {"adventure", "student"}
    missing = sorted(required - table_names)
    if missing:
        raise AuthoringHistoryMigrationError(
            "database is missing required tables: " + ", ".join(missing)
        )

    if "authoring_revision" in table_names:
        actual = {
            column["name"]
            for column in inspector.get_columns("authoring_revision")
        }
        expected = {
            column.name for column in AuthoringRevision.__table__.columns
        }
        if actual != expected:
            raise AuthoringHistoryMigrationError(
                "authoring_revision has an unsupported schema; "
                f"missing={sorted(expected - actual)}, "
                f"unexpected={sorted(actual - expected)}"
            )
        return False

    try:
        AuthoringRevision.__table__.create(engine, checkfirst=False)
    except Exception as exc:
        raise AuthoringHistoryMigrationError(
            "could not create authoring_revision"
        ) from exc
    return True

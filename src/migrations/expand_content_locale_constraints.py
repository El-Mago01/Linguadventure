"""Expand persisted adventure and persona locale constraints safely."""

from __future__ import annotations

import argparse

from sqlalchemy import MetaData, create_engine, inspect
from sqlalchemy.dialects import sqlite
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.schema import CreateTable

from src.adventures.locale_registry import SUPPORTED_CONTENT_LOCALES
from src.models import Adventure, AdventureFamily, Persona, PersonaFamily


LOCALE_COLUMN_LENGTH = 35
TABLES = (
    ("adventure", Adventure.__table__, AdventureFamily.__table__),
    ("persona", Persona.__table__, PersonaFamily.__table__),
)


class LocaleSchemaMigrationError(RuntimeError):
    """Raised before commit when the locale schema cannot be rebuilt safely."""


def _needs_upgrade(connection: Connection, table_name: str) -> bool:
    inspector = inspect(connection)
    columns = {
        column["name"]: column for column in inspector.get_columns(table_name)
    }
    locale_columns = ["target_locale"]
    if table_name == "adventure":
        locale_columns.append("authoring_locale")
    if any(
        columns[column]["type"].length != LOCALE_COLUMN_LENGTH
        for column in locale_columns
    ):
        return True

    checks = {
        check["name"]: check.get("sqltext") or ""
        for check in inspector.get_check_constraints(table_name)
    }
    required_checks = [f"ck_{table_name}_target_locale"]
    if table_name == "adventure":
        required_checks.append("ck_adventure_authoring_locale")
    return any(
        not all(
            locale in checks.get(check_name, "")
            for locale in SUPPORTED_CONTENT_LOCALES
        )
        for check_name in required_checks
    )


def _temporary_table(model_table, family_table, temporary_name: str):
    metadata = MetaData()
    family_table.to_metadata(metadata)
    return model_table.to_metadata(metadata, name=temporary_name)


def _assert_known_schema(
    connection: Connection,
    table_name: str,
    model_table,
) -> None:
    existing_columns = {
        column["name"] for column in inspect(connection).get_columns(table_name)
    }
    expected_columns = {column.name for column in model_table.columns}
    if existing_columns != expected_columns:
        missing = sorted(expected_columns - existing_columns)
        unexpected = sorted(existing_columns - expected_columns)
        raise LocaleSchemaMigrationError(
            f"{table_name} columns do not match the supported schema; "
            f"missing={missing}, unexpected={unexpected}"
        )

    custom_objects = connection.exec_driver_sql(
        """
        SELECT type, name
        FROM sqlite_master
        WHERE tbl_name = ?
          AND type IN ('index', 'trigger')
          AND sql IS NOT NULL
        ORDER BY type, name
        """,
        (table_name,),
    ).all()
    if custom_objects:
        names = ", ".join(f"{kind}:{name}" for kind, name in custom_objects)
        raise LocaleSchemaMigrationError(
            f"{table_name} has custom schema objects that require manual "
            f"preservation: {names}"
        )


def _rebuild_table(
    connection: Connection,
    table_name: str,
    model_table,
    family_table,
) -> None:
    _assert_known_schema(connection, table_name, model_table)
    temporary_name = f"{table_name}__locale_migration"
    if temporary_name in inspect(connection).get_table_names():
        raise LocaleSchemaMigrationError(
            f"temporary migration table already exists: {temporary_name}"
        )

    temporary_table = _temporary_table(
        model_table,
        family_table,
        temporary_name,
    )
    connection.execute(CreateTable(temporary_table))
    quoted_columns = ", ".join(
        f'"{column.name}"' for column in model_table.columns
    )
    source_count = connection.exec_driver_sql(
        f'SELECT COUNT(*) FROM "{table_name}"'
    ).scalar_one()
    connection.exec_driver_sql(
        f'INSERT INTO "{temporary_name}" ({quoted_columns}) '
        f'SELECT {quoted_columns} FROM "{table_name}"'
    )
    copied_count = connection.exec_driver_sql(
        f'SELECT COUNT(*) FROM "{temporary_name}"'
    ).scalar_one()
    if copied_count != source_count:
        raise LocaleSchemaMigrationError(
            f"{table_name} row count changed during migration: "
            f"{source_count} -> {copied_count}"
        )

    connection.exec_driver_sql(f'DROP TABLE "{table_name}"')
    connection.exec_driver_sql(
        f'ALTER TABLE "{temporary_name}" RENAME TO "{table_name}"'
    )


def upgrade(engine: Engine) -> bool:
    """Rebuild stale SQLite locale schemas and report whether they changed."""
    if engine.dialect.name != "sqlite":
        raise LocaleSchemaMigrationError(
            "content-locale constraint expansion currently supports SQLite only"
        )

    with engine.connect() as connection:
        table_names = set(inspect(connection).get_table_names())
        required_tables = {
            "adventure",
            "adventure_family",
            "persona",
            "persona_family",
        }
        missing_tables = sorted(required_tables - table_names)
        if missing_tables:
            raise LocaleSchemaMigrationError(
                "database is missing required tables: "
                + ", ".join(missing_tables)
            )

        stale_tables = [
            table
            for table in TABLES
            if _needs_upgrade(connection, table[0])
        ]
        if not stale_tables:
            return False

        original_foreign_keys = int(
            connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one()
        )
        connection.commit()
        connection.exec_driver_sql("PRAGMA foreign_keys = OFF")
        connection.commit()
        try:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            for table_name, model_table, family_table in stale_tables:
                _rebuild_table(
                    connection,
                    table_name,
                    model_table,
                    family_table,
                )

            violations = connection.exec_driver_sql(
                "PRAGMA foreign_key_check"
            ).all()
            if violations:
                raise LocaleSchemaMigrationError(
                    f"foreign-key verification failed: {violations}"
                )
            integrity = connection.exec_driver_sql(
                "PRAGMA integrity_check"
            ).scalar_one()
            if integrity != "ok":
                raise LocaleSchemaMigrationError(
                    f"SQLite integrity verification failed: {integrity}"
                )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.exec_driver_sql(
                f"PRAGMA foreign_keys = {original_foreign_keys}"
            )
            connection.commit()

    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-uri",
        required=True,
        help="Explicit SQLAlchemy SQLite database URI to migrate.",
    )
    arguments = parser.parse_args(argv)
    changed = upgrade(create_engine(arguments.database_uri))
    print("Migration applied." if changed else "Migration already applied.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

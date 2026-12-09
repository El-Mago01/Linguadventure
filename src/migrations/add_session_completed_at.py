"""Add the nullable completion timestamp to an existing session table."""

import argparse

from sqlalchemy import create_engine, inspect, text


def upgrade(engine) -> bool:
    """Apply the migration once and report whether the schema changed."""
    inspector = inspect(engine)
    if "session" not in inspector.get_table_names():
        raise RuntimeError("The database has no session table.")
    if "completed_at" in {
        column["name"] for column in inspector.get_columns("session")
    }:
        return False

    with engine.begin() as connection:
        connection.execute(text(
            "ALTER TABLE session ADD COLUMN completed_at DATETIME"
        ))
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-uri",
        required=True,
        help="Explicit SQLAlchemy database URI to migrate.",
    )
    arguments = parser.parse_args()
    changed = upgrade(create_engine(arguments.database_uri))
    print("Migration applied." if changed else "Migration already applied.")


if __name__ == "__main__":
    main()

import importlib
import sqlite3

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError


def _migration_module():
    try:
        return importlib.import_module(
            "src.migrations.expand_content_locale_constraints"
        )
    except ModuleNotFoundError:
        pytest.fail("the content-locale schema migration is not implemented")


def _legacy_database(path):
    with sqlite3.connect(path) as connection:
        connection.executescript(
            """
            PRAGMA foreign_keys = ON;

            CREATE TABLE adventure_family (
                family_id CHAR(32) PRIMARY KEY NOT NULL,
                created_at DATETIME NOT NULL
            );
            CREATE TABLE persona_family (
                family_id CHAR(32) PRIMARY KEY NOT NULL,
                created_at DATETIME NOT NULL
            );
            CREATE TABLE adventure (
                adventure_id INTEGER PRIMARY KEY NOT NULL,
                content_id CHAR(32) UNIQUE NOT NULL,
                family_id CHAR(32) NOT NULL,
                source_content_id CHAR(32),
                slug VARCHAR(100) NOT NULL,
                target_locale VARCHAR(5) NOT NULL,
                authoring_locale VARCHAR(5) NOT NULL,
                version INTEGER NOT NULL,
                status VARCHAR(12) NOT NULL,
                title VARCHAR(100) NOT NULL,
                creator VARCHAR(100),
                complexity VARCHAR(10) NOT NULL,
                minutes INTEGER NOT NULL,
                current_scene INTEGER,
                setting VARCHAR(200),
                description VARCHAR(200),
                intro VARCHAR(200),
                objectives VARCHAR(200),
                story_outline VARCHAR(500),
                cliff_hanger VARCHAR(200),
                poster_visual_direction VARCHAR(1000) NOT NULL,
                image_url VARCHAR(100),
                CONSTRAINT uq_adventure_family_locale_version
                    UNIQUE (family_id, target_locale, version),
                CONSTRAINT uq_adventure_locale_slug_version
                    UNIQUE (target_locale, slug, version),
                CONSTRAINT ck_adventure_target_locale CHECK (
                    target_locale IN (
                        'en-GB', 'nl-NL', 'de-DE', 'pt-PT',
                        'es-ES', 'it-IT', 'pl-PL'
                    )
                ),
                CONSTRAINT ck_adventure_authoring_locale CHECK (
                    authoring_locale IN (
                        'en-GB', 'nl-NL', 'de-DE', 'pt-PT',
                        'es-ES', 'it-IT', 'pl-PL'
                    )
                ),
                CONSTRAINT ck_adventure_status CHECK (
                    status IN ('draft', 'review', 'published', 'retired')
                ),
                CONSTRAINT ck_adventure_complexity CHECK (
                    complexity IN ('simple', 'moderate', 'complex')
                ),
                CONSTRAINT ck_adventure_version CHECK (version >= 1),
                CONSTRAINT ck_adventure_minutes CHECK (
                    minutes >= 1 AND minutes <= 120
                ),
                FOREIGN KEY (family_id) REFERENCES adventure_family (family_id)
            );
            CREATE TABLE persona (
                persona_id INTEGER PRIMARY KEY NOT NULL,
                content_id CHAR(32) UNIQUE NOT NULL,
                family_id CHAR(32) NOT NULL,
                source_content_id CHAR(32),
                slug VARCHAR(100) NOT NULL,
                target_locale VARCHAR(5) NOT NULL,
                version INTEGER NOT NULL,
                status VARCHAR(12) NOT NULL,
                first_name VARCHAR(100) NOT NULL,
                last_name VARCHAR(100) NOT NULL,
                nationality VARCHAR(100),
                description VARCHAR(400) NOT NULL,
                gender VARCHAR(100) NOT NULL,
                age INTEGER NOT NULL,
                role VARCHAR NOT NULL,
                portrait_description VARCHAR(2000) NOT NULL,
                image_url VARCHAR(100),
                CONSTRAINT uq_persona_family_locale_version
                    UNIQUE (family_id, target_locale, version),
                CONSTRAINT uq_persona_locale_slug_version
                    UNIQUE (target_locale, slug, version),
                CONSTRAINT ck_persona_target_locale CHECK (
                    target_locale IN (
                        'en-GB', 'nl-NL', 'de-DE', 'pt-PT',
                        'es-ES', 'it-IT', 'pl-PL'
                    )
                ),
                CONSTRAINT ck_persona_status CHECK (
                    status IN ('draft', 'review', 'published', 'retired')
                ),
                CONSTRAINT ck_persona_version CHECK (version >= 1),
                CONSTRAINT ck_persona_age CHECK (age >= 4 AND age <= 130),
                FOREIGN KEY (family_id) REFERENCES persona_family (family_id)
            );
            CREATE TABLE scene (
                scene_id INTEGER PRIMARY KEY NOT NULL,
                adventure_id INTEGER NOT NULL,
                persona_id INTEGER,
                title VARCHAR(150) NOT NULL,
                FOREIGN KEY (adventure_id) REFERENCES adventure (adventure_id),
                FOREIGN KEY (persona_id) REFERENCES persona (persona_id)
            );

            INSERT INTO adventure_family VALUES (
                '11111111111111111111111111111111', '2026-01-01'
            );
            INSERT INTO persona_family VALUES (
                '22222222222222222222222222222222', '2026-01-01'
            );
            INSERT INTO adventure VALUES (
                7, '33333333333333333333333333333333',
                '11111111111111111111111111111111', NULL,
                'existing-adventure', 'pt-PT', 'en-GB', 1, 'published',
                'Existing adventure', 'author@example.test', 'moderate', 20,
                1, 'Porto', 'Description', 'Introduction', 'Objectives',
                'Story', 'Ending', 'Poster direction', '/adventure.jpg'
            );
            INSERT INTO persona VALUES (
                9, '44444444444444444444444444444444',
                '22222222222222222222222222222222', NULL,
                'existing-persona', 'pt-PT', 1, 'published', 'Sofia',
                'Silva', 'Portuguese', 'Helpful owner', 'female', 46,
                'Bakery owner', 'Apron', '/persona.jpg'
            );
            INSERT INTO scene VALUES (11, 7, 9, 'Existing scene');
            """
        )


def _insert_filipino_content(connection):
    connection.exec_driver_sql(
        """
        INSERT INTO persona VALUES (
            10, '55555555555555555555555555555555',
            '22222222222222222222222222222222',
            '44444444444444444444444444444444',
            'juan-dela-cruz', 'fil-PH', 1, 'draft', 'Juan', 'Dela Cruz',
            'Filipino', 'Helpful café owner', 'male', 48, 'Café owner',
            'Barong and apron', ''
        )
        """
    )
    connection.exec_driver_sql(
        """
        INSERT INTO adventure VALUES (
            8, '66666666666666666666666666666666',
            '11111111111111111111111111111111',
            '33333333333333333333333333333333',
            'localized-adventure', 'fil-PH', 'en-GB', 1, 'draft',
            'Localized adventure', 'author@example.test', 'moderate', 20,
            1, 'Batac', 'Description', 'Introduction', 'Objectives',
            'Story', 'Ending', '', ''
        )
        """
    )


def test_upgrade_preserves_relations_and_allows_filipino_content(tmp_path):
    migration = _migration_module()
    database_path = tmp_path / "legacy.sqlite"
    _legacy_database(database_path)
    engine = create_engine(f"sqlite:///{database_path}")

    changed = migration.upgrade(engine)

    assert changed is True
    with engine.begin() as connection:
        assert connection.exec_driver_sql(
            "SELECT adventure_id, persona_id, title FROM scene"
        ).one() == (7, 9, "Existing scene")
        assert connection.exec_driver_sql(
            "PRAGMA foreign_key_check"
        ).all() == []
        _insert_filipino_content(connection)
        with pytest.raises(IntegrityError, match="target_locale"):
            connection.exec_driver_sql(
                "UPDATE persona SET target_locale = 'fr-FR' WHERE persona_id = 9"
            )

    inspector = inspect(engine)
    persona_columns = {
        column["name"]: column for column in inspector.get_columns("persona")
    }
    adventure_columns = {
        column["name"]: column
        for column in inspector.get_columns("adventure")
    }
    assert persona_columns["target_locale"]["type"].length == 35
    assert adventure_columns["target_locale"]["type"].length == 35
    assert adventure_columns["authoring_locale"]["type"].length == 35


def test_upgrade_is_a_no_op_after_locale_schema_is_current(tmp_path):
    migration = _migration_module()
    database_path = tmp_path / "legacy.sqlite"
    _legacy_database(database_path)
    engine = create_engine(f"sqlite:///{database_path}")
    assert migration.upgrade(engine) is True

    assert migration.upgrade(engine) is False

import json
import sqlite3


def create_legacy_content_database(database_path):
    connection = sqlite3.connect(database_path)
    connection.executescript(
        """
        CREATE TABLE adventure (
            adventure_id INTEGER PRIMARY KEY,
            title TEXT NOT NULL,
            creator TEXT,
            language TEXT,
            level TEXT,
            minutes INTEGER,
            current_scene INTEGER,
            setting TEXT,
            description TEXT,
            intro TEXT,
            objectives TEXT,
            story_outline TEXT,
            cliff_hanger TEXT,
            image_url TEXT,
            is_active BOOLEAN NOT NULL
        );
        CREATE TABLE persona (
            persona_id INTEGER PRIMARY KEY,
            first_name TEXT NOT NULL,
            last_name TEXT NOT NULL,
            nationality TEXT,
            description TEXT NOT NULL,
            gender TEXT NOT NULL,
            age INTEGER NOT NULL,
            role TEXT NOT NULL,
            image_url TEXT
        );
        CREATE TABLE scene (
            scene_id INTEGER PRIMARY KEY,
            adventure_id INTEGER,
            persona_id INTEGER,
            scene_order_nr INTEGER NOT NULL,
            title TEXT,
            situation TEXT,
            goal TEXT,
            steps TEXT,
            location TEXT,
            intro TEXT,
            vocabulary TEXT,
            grammar TEXT,
            must TEXT,
            must_not TEXT,
            exit TEXT,
            ending TEXT
        );
        """
    )
    connection.execute(
        """
        INSERT INTO persona VALUES (
            7, 'Miguel', 'Pereira', 'Portuguese',
            'A friendly café owner', 'male', 34, 'Café owner',
            '/static/images/personas/miguel.jpg'
        )
        """
    )
    connection.execute(
        """
        INSERT INTO adventure VALUES (
            11, 'The Lost Backpack', 'admin@example.com', 'Portuguese',
            'A1-A2', 15, NULL, 'Lisbon', 'Find a missing backpack',
            'Your backpack is missing.', 'Ask for help',
            'Visit the café.', 'A new clue appears.',
            '/static/images/adventures/backpack.jpg', 1
        )
        """
    )
    connection.execute(
        """
        INSERT INTO scene VALUES (
            19, 11, 7, 1, 'The Café', 'The learner enters a café.',
            'Ask about the backpack.', 'Greet Miguel and describe the bag.',
            'Rossio, Lisbon', 'Miguel is behind the counter.',
            'mochila; preta', 'Você viu...?', 'Miguel remembers the learner.',
            'Do not find the bag yet.', 'Learn that a taxi driver may help.',
            'Miguel points toward the taxi rank.'
        )
        """
    )
    connection.commit()
    connection.close()


def test_export_writes_valid_bundle_with_portable_references_and_assets(tmp_path):
    """Losing relationships or assets during export must break this test."""
    from src.adventures.content_contract import LocaleBundleV2
    from src.adventures.static_export import export_static_content

    database_path = tmp_path / "legacy.sqlite"
    static_root = tmp_path / "static"
    output_root = tmp_path / "v2"
    create_legacy_content_database(database_path)

    persona_image = static_root / "images" / "personas" / "miguel.jpg"
    adventure_image = static_root / "images" / "adventures" / "backpack.jpg"
    persona_image.parent.mkdir(parents=True)
    adventure_image.parent.mkdir(parents=True)
    persona_image.write_bytes(b"persona-image")
    adventure_image.write_bytes(b"adventure-image")

    report = export_static_content(database_path, static_root, output_root)

    assert report.success is True
    assert report.errors == []
    assert report.bundles[0].target_locale == "pt-PT"
    assert report.bundles[0].adventures == 1
    assert report.bundles[0].scenes == 1
    assert report.bundles[0].personas == 1

    exported_data = json.loads(
        (output_root / "pt-PT" / "content.json").read_text(encoding="utf-8")
    )
    bundle = LocaleBundleV2.model_validate(exported_data)
    persona = bundle.personas[0]
    adventure = bundle.adventures[0]

    assert adventure.scenes[0].persona_ref == persona.content_id
    assert persona.asset_ref is not None
    assert adventure.asset_ref is not None
    assert (output_root / "pt-PT" / persona.asset_ref).read_bytes() == b"persona-image"
    assert (output_root / "pt-PT" / adventure.asset_ref).read_bytes() == b"adventure-image"
    assert "persona_id" not in exported_data["personas"][0]
    assert "adventure_id" not in exported_data["adventures"][0]
    assert (output_root / "export-report.json").is_file()


def test_export_reports_persona_without_inferable_locale(tmp_path):
    """Silently dropping an unused persona must break this test."""
    from src.adventures.static_export import export_static_content

    database_path = tmp_path / "legacy.sqlite"
    create_legacy_content_database(database_path)
    connection = sqlite3.connect(database_path)
    connection.execute(
        """
        INSERT INTO persona VALUES (
            8, 'Unused', 'Persona', '', 'Not attached to a scene',
            'other', 30, 'Observer', ''
        )
        """
    )
    connection.commit()
    connection.close()

    report = export_static_content(
        database_path,
        tmp_path / "static",
        tmp_path / "v2",
    )

    assert report.success is False
    assert [issue.code for issue in report.errors] == ["unassigned_persona"]
    assert report.errors[0].entity == "persona:8"


def test_export_derives_duration_when_legacy_value_is_blank(tmp_path):
    """A blank legacy duration must not invalidate the preservation bundle."""
    from src.adventures.static_export import export_static_content

    database_path = tmp_path / "legacy.sqlite"
    create_legacy_content_database(database_path)
    with sqlite3.connect(database_path) as connection:
        connection.execute("UPDATE adventure SET minutes = '' WHERE adventure_id = 11")

    output_root = tmp_path / "v2"
    report = export_static_content(
        database_path,
        tmp_path / "static",
        output_root,
    )

    assert report.success is True
    assert report.errors == []
    assert [issue.code for issue in report.warnings].count("derived_minutes") == 1
    exported = json.loads(
        (output_root / "pt-PT" / "content.json").read_text(encoding="utf-8")
    )
    assert exported["adventures"][0]["minutes"] == 5


def test_cli_exports_with_explicit_paths_and_prints_summary(tmp_path, capsys):
    """Removing the repeatable command interface must break this test."""
    from src.adventures.static_export import main

    database_path = tmp_path / "legacy.sqlite"
    static_root = tmp_path / "static"
    output_root = tmp_path / "v2"
    create_legacy_content_database(database_path)

    exit_code = main(
        [
            "--database",
            str(database_path),
            "--static-root",
            str(static_root),
            "--output",
            str(output_root),
        ]
    )

    output = capsys.readouterr().out
    assert exit_code == 0
    assert "pt-PT: 1 adventure, 1 scene, 1 persona" in output
    assert "Warnings: 2" in output
    assert "Errors: 0" in output


def test_export_warns_when_legacy_persona_is_cloned_across_locales(tmp_path):
    """Hiding a cross-locale legacy persona clone must break this test."""
    from src.adventures.static_export import export_static_content

    database_path = tmp_path / "legacy.sqlite"
    create_legacy_content_database(database_path)
    connection = sqlite3.connect(database_path)
    connection.execute(
        """
        INSERT INTO adventure VALUES (
            12, 'Coffee in Bologna', 'admin@example.com', 'Italian',
            'A1', 10, NULL, 'Bologna', 'Order a coffee', 'Enter the café.',
            'Order politely', 'Speak to the barista.', '', '', 1
        )
        """
    )
    connection.execute(
        """
        INSERT INTO scene VALUES (
            20, 12, 7, 1, 'At the Counter', '', '', 'Order an espresso.',
            'Bologna', '', 'espresso', '', '', '', '', ''
        )
        """
    )
    connection.commit()
    connection.close()

    report = export_static_content(
        database_path,
        tmp_path / "static",
        tmp_path / "v2",
    )

    cross_locale = [
        issue for issue in report.warnings if issue.code == "cross_locale_persona"
    ]
    assert len(cross_locale) == 1
    assert cross_locale[0].entity == "persona:7"
    assert "it-IT" in cross_locale[0].message
    assert "pt-PT" in cross_locale[0].message

import importlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import zipfile

import pytest
from flask import Flask

from src.models import db


def _backup_module():
    try:
        return importlib.import_module("src.operations.application_backup")
    except ModuleNotFoundError:
        pytest.fail("MC-5C application backup service is not implemented")


def test_inspection_rejects_archive_path_traversal(tmp_path: Path):
    backup = _backup_module()
    archive_path = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("../outside.txt", b"not allowed")

    with pytest.raises(
        backup.ApplicationBackupValidationError,
        match="unsafe archive path",
    ):
        backup.inspect_application_backup(archive_path)


def test_inspection_rejects_extreme_zip_compression_ratio(tmp_path: Path):
    backup = _backup_module()
    archive_path = tmp_path / "zip-bomb.zip"
    with zipfile.ZipFile(
        archive_path,
        "w",
        compression=zipfile.ZIP_DEFLATED,
    ) as archive:
        archive.writestr("manifest.json", b"0" * (2 * 1024 * 1024))

    with pytest.raises(
        backup.ApplicationBackupValidationError,
        match="compression ratio",
    ):
        backup.inspect_application_backup(archive_path)


def test_inspection_rejects_special_file_members(tmp_path: Path):
    backup = _backup_module()
    archive_path = tmp_path / "special-file.zip"
    member = zipfile.ZipInfo("manifest.json")
    member.create_system = 3
    member.external_attr = (stat.S_IFIFO | 0o600) << 16
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr(member, b"{}")

    with pytest.raises(
        backup.ApplicationBackupValidationError,
        match="unsupported archive member",
    ):
        backup.inspect_application_backup(archive_path)


REQUIRED_TABLES = (
    "student",
    "adventure_family",
    "persona_family",
    "adventure",
    "persona",
    "scene",
    "student_adventure",
    "session",
    "message",
    "authoring_revision",
)


def _application_database(path: Path) -> None:
    with sqlite3.connect(path) as connection:
        for table in REQUIRED_TABLES:
            if table == "student":
                connection.execute(
                    'CREATE TABLE "student" ('
                    "id INTEGER PRIMARY KEY, value TEXT, is_admin INTEGER)"
                )
            else:
                connection.execute(
                    f'CREATE TABLE "{table}" '
                    "(id INTEGER PRIMARY KEY, value TEXT)"
                )
        connection.execute(
            "INSERT INTO student (id, value, is_admin) "
            "VALUES (7, 'administrator', 1)"
        )
        connection.execute(
            "INSERT INTO session (id, value) VALUES (11, 'completed')"
        )
        connection.execute(
            "INSERT INTO authoring_revision (id, value) "
            "VALUES (23, 'accepted-draft')"
        )


def test_create_and_inspect_application_backup(tmp_path: Path):
    backup = _backup_module()
    database_path = tmp_path / "linguadventure.sqlite"
    static_root = tmp_path / "static"
    adventure_image = static_root / "images" / "adventures" / "poster.jpg"
    persona_image = static_root / "images" / "personas" / "portrait.jpg"
    adventure_image.parent.mkdir(parents=True)
    persona_image.parent.mkdir(parents=True)
    adventure_image.write_bytes(b"adventure-image-bytes")
    persona_image.write_bytes(b"persona-image-bytes")
    _application_database(database_path)
    archive_path = tmp_path / "application-backup.zip"

    result = backup.create_application_backup(
        database_path,
        static_root,
        archive_path,
    )
    inspection = backup.inspect_application_backup(archive_path)

    assert result.archive_path == archive_path.resolve()
    assert len(result.content_digest) == 64
    assert inspection.content_digest == result.content_digest
    assert inspection.table_counts["student"] == 1
    assert inspection.administrator_count == 1
    assert inspection.table_counts["session"] == 1
    assert inspection.table_counts["authoring_revision"] == 1
    assert inspection.asset_count == 2
    assert inspection.asset_bytes == (
        len(b"adventure-image-bytes") + len(b"persona-image-bytes")
    )
    assert inspection.can_restore is True
    assert os.stat(archive_path).st_mode & 0o777 == 0o600
    with zipfile.ZipFile(archive_path) as archive:
        assert set(archive.namelist()) == {
            "manifest.json",
            "database/linguadventure.sqlite",
            "static/images/adventures/poster.jpg",
            "static/images/personas/portrait.jpg",
        }


def _database_values(path: Path, table: str) -> list[tuple[int, str]]:
    with sqlite3.connect(path) as connection:
        return connection.execute(
            f'SELECT id, value FROM "{table}" ORDER BY id'
        ).fetchall()


def test_confirmed_restore_replaces_persisted_state_and_keeps_rollback(
    tmp_path: Path,
):
    backup = _backup_module()
    source_root = tmp_path / "source"
    source_root.mkdir()
    source_database = source_root / "linguadventure.sqlite"
    source_static = source_root / "static"
    source_image = source_static / "images" / "personas" / "source.jpg"
    source_image.parent.mkdir(parents=True)
    source_image.write_bytes(b"source-persona")
    _application_database(source_database)
    archive_path = tmp_path / "incoming.zip"
    created = backup.create_application_backup(
        source_database,
        source_static,
        archive_path,
    )

    target_root = tmp_path / "target"
    target_root.mkdir()
    target_database = target_root / "linguadventure.sqlite"
    target_static = target_root / "static"
    old_image = target_static / "images" / "personas" / "old.jpg"
    extra_image = target_static / "images" / "adventures" / "extra.jpg"
    old_image.parent.mkdir(parents=True)
    extra_image.parent.mkdir(parents=True)
    old_image.write_bytes(b"old-persona")
    extra_image.write_bytes(b"old-adventure")
    _application_database(target_database)
    with sqlite3.connect(target_database) as connection:
        connection.execute("DELETE FROM student")
        connection.execute(
            "INSERT INTO student (id, value) VALUES (99, 'target-only')"
        )
    rollback_path = tmp_path / "pre-restore.zip"

    result = backup.restore_application_backup(
        archive_path,
        target_database,
        target_static,
        execute=True,
        confirmation="RESTORE FULL APPLICATION",
        rollback_output=rollback_path,
    )

    assert result.executed is True
    assert result.content_digest == created.content_digest
    assert result.rollback_path == rollback_path.resolve()
    assert _database_values(target_database, "student") == [
        (7, "administrator")
    ]
    assert _database_values(target_database, "session") == [(11, "completed")]
    assert _database_values(target_database, "authoring_revision") == [
        (23, "accepted-draft")
    ]
    assert (target_static / "images" / "personas" / "source.jpg").read_bytes() == b"source-persona"
    assert not old_image.exists()
    assert not extra_image.exists()

    rollback = backup.inspect_application_backup(rollback_path)
    assert rollback.table_counts["student"] == 1
    with zipfile.ZipFile(rollback_path) as archive:
        assert archive.read(
            "static/images/personas/old.jpg"
        ) == b"old-persona"
        assert archive.read(
            "static/images/adventures/extra.jpg"
        ) == b"old-adventure"


def test_restore_preserves_raw_rollback_when_target_database_is_corrupt(
    tmp_path: Path,
):
    backup = _backup_module()
    source_database = tmp_path / "source.sqlite"
    source_static = tmp_path / "source-static"
    _application_database(source_database)
    archive_path = tmp_path / "incoming.zip"
    backup.create_application_backup(
        source_database,
        source_static,
        archive_path,
    )

    target_database = tmp_path / "target.sqlite"
    target_database.write_bytes(b"not a SQLite database")
    target_static = tmp_path / "target-static"
    old_image = target_static / "images" / "personas" / "old.jpg"
    old_image.parent.mkdir(parents=True)
    old_image.write_bytes(b"old-image")
    rollback_path = tmp_path / "raw-rollback.zip"

    result = backup.restore_application_backup(
        archive_path,
        target_database,
        target_static,
        execute=True,
        confirmation="RESTORE FULL APPLICATION",
        rollback_output=rollback_path,
    )

    assert result.executed is True
    assert _database_values(target_database, "student") == [
        (7, "administrator")
    ]
    with zipfile.ZipFile(rollback_path) as archive:
        assert archive.read(
            "database/linguadventure.sqlite"
        ) == b"not a SQLite database"
        assert archive.read(
            "static/images/personas/old.jpg"
        ) == b"old-image"


def test_application_backup_cli_creates_and_inspects_json_report(
    tmp_path: Path,
    caplog,
):
    try:
        cli = importlib.import_module("src.operations.application_backup_cli")
    except ModuleNotFoundError:
        pytest.fail("MC-5C application backup CLI is not implemented")

    database_path = tmp_path / "linguadventure.sqlite"
    static_root = tmp_path / "static"
    image = static_root / "images" / "adventures" / "poster.jpg"
    image.parent.mkdir(parents=True)
    image.write_bytes(b"poster")
    app = Flask("application-backup-cli", static_folder=str(static_root))
    app.config.update(
        SECRET_KEY="test-secret",
        SQLALCHEMY_DATABASE_URI=f"sqlite:///{database_path}",
    )
    db.init_app(app)
    app.cli.add_command(cli.application_backup_cli)
    with app.app_context():
        db.create_all()
    archive_path = tmp_path / "backup.zip"

    with caplog.at_level("INFO", logger="security.audit"):
        created = app.test_cli_runner().invoke(args=[
            "application-backup",
            "create",
            "--output",
            str(archive_path),
            "--json",
        ])
        inspected = app.test_cli_runner().invoke(args=[
            "application-backup",
            "inspect",
            str(archive_path),
            "--json",
        ])

    assert created.exit_code == 0, created.output
    assert inspected.exit_code == 0, inspected.output
    assert json.loads(created.output)["asset_count"] == 1
    assert json.loads(inspected.output)["can_restore"] is True
    audit_actions = [
        json.loads(record.message)["action"]
        for record in caplog.records
        if record.name == "security.audit"
    ]
    assert audit_actions == [
        "application_backup.create",
        "application_backup.inspect",
    ]


def test_cli_create_reports_unavailable_output_directory(tmp_path: Path):
    cli = importlib.import_module("src.operations.application_backup_cli")
    database_path = tmp_path / "linguadventure.sqlite"
    static_root = tmp_path / "static"
    app = Flask("backup-output-error", static_folder=str(static_root))
    app.config.update(
        SECRET_KEY="test-secret",
        SQLALCHEMY_DATABASE_URI=f"sqlite:///{database_path}",
    )
    db.init_app(app)
    app.cli.add_command(cli.application_backup_cli)
    with app.app_context():
        db.create_all()
    unavailable_directory = tmp_path / "not-a-directory"
    unavailable_directory.write_text("occupied by a file", encoding="utf-8")

    result = app.test_cli_runner().invoke(args=[
        "application-backup",
        "create",
        "--output",
        str(unavailable_directory / "backup.zip"),
    ])

    assert result.exit_code == 4
    assert "backup output directory is unavailable" in result.output
    assert str(unavailable_directory.resolve()) in result.output
    assert "Traceback" not in result.output


def test_application_factory_registers_backup_cli(tmp_path: Path):
    from src.app import create_app

    app = create_app(
        f"sqlite:///{tmp_path / 'factory.sqlite'}",
        config={"SECRET_KEY": "test-secret", "TESTING": True},
    )

    result = app.test_cli_runner().invoke(
        args=["application-backup", "--help"]
    )

    assert result.exit_code == 0, result.output
    assert "create" in result.output
    assert "inspect" in result.output
    assert "restore" in result.output


def test_default_app_resolves_backup_database_inside_repository_data():
    from src.app import create_app
    from src.operations.application_backup_cli import _configured_paths

    repository_root = Path(__file__).resolve().parents[2]
    app = create_app(config={"TESTING": True, "SECRET_KEY": "test-secret"})

    with app.app_context():
        database_path, _static_root = _configured_paths()

    assert database_path == (
        repository_root / "data" / "linguadventure.sqlite"
    ).resolve()


def test_cli_uses_distinct_exit_code_for_invalid_archive(tmp_path: Path):
    cli = importlib.import_module("src.operations.application_backup_cli")
    database_path = tmp_path / "current.sqlite"
    static_root = tmp_path / "static"
    app = Flask("backup-exit-codes", static_folder=str(static_root))
    app.config.update(
        SECRET_KEY="test-secret",
        SQLALCHEMY_DATABASE_URI=f"sqlite:///{database_path}",
    )
    db.init_app(app)
    app.cli.add_command(cli.application_backup_cli)
    with app.app_context():
        db.create_all()
    invalid_archive = tmp_path / "invalid.zip"
    invalid_archive.write_bytes(b"not a ZIP archive")

    result = app.test_cli_runner().invoke(args=[
        "application-backup",
        "inspect",
        str(invalid_archive),
    ])

    assert result.exit_code == 3
    assert "not a readable ZIP archive" in result.output


def test_cli_inspection_blocks_schema_incompatible_backup(tmp_path: Path):
    cli = importlib.import_module("src.operations.application_backup_cli")
    backup = _backup_module()
    source_database = tmp_path / "source.sqlite"
    source_static = tmp_path / "source-static"
    _application_database(source_database)
    archive_path = tmp_path / "incompatible.zip"
    backup.create_application_backup(
        source_database,
        source_static,
        archive_path,
    )

    target_database = tmp_path / "current.sqlite"
    target_static = tmp_path / "current-static"
    app = Flask("backup-schema-check", static_folder=str(target_static))
    app.config.update(
        SECRET_KEY="test-secret",
        SQLALCHEMY_DATABASE_URI=f"sqlite:///{target_database}",
    )
    db.init_app(app)
    app.cli.add_command(cli.application_backup_cli)
    with app.app_context():
        db.create_all()

    result = app.test_cli_runner().invoke(args=[
        "application-backup",
        "inspect",
        str(archive_path),
        "--json",
    ])

    assert result.exit_code == 0, result.output
    report = json.loads(result.output)
    assert report["can_restore"] is False
    assert report["blockers"] == [
        "The backup database schema is incompatible with this application "
        "version."
    ]


def test_restore_dry_run_reports_schema_blocker_without_writes(tmp_path: Path):
    backup = _backup_module()
    database_path = tmp_path / "linguadventure.sqlite"
    static_root = tmp_path / "static"
    _application_database(database_path)
    archive_path = tmp_path / "backup.zip"
    backup.create_application_backup(
        database_path,
        static_root,
        archive_path,
    )
    original_database = database_path.read_bytes()

    result = backup.restore_application_backup(
        archive_path,
        database_path,
        static_root,
        execute=False,
        expected_schema_fingerprint="f" * 64,
    )

    assert result.executed is False
    assert result.can_restore is False
    assert result.blockers == [
        "The backup database schema is incompatible with this application "
        "version."
    ]
    assert database_path.read_bytes() == original_database


def test_creation_rejects_missing_database_referenced_managed_image(
    tmp_path: Path,
):
    backup = _backup_module()
    database_path = tmp_path / "linguadventure.sqlite"
    static_root = tmp_path / "static"
    _application_database(database_path)
    with sqlite3.connect(database_path) as connection:
        connection.execute("ALTER TABLE adventure ADD COLUMN image_url TEXT")
        connection.execute(
            "INSERT INTO adventure (id, value, image_url) "
            "VALUES (1, 'story', '/static/images/adventures/missing.jpg')"
        )
    archive_path = tmp_path / "backup.zip"

    with pytest.raises(
        backup.ApplicationBackupCreationError,
        match="referenced managed image is missing",
    ):
        backup.create_application_backup(
            database_path,
            static_root,
            archive_path,
        )

    assert not archive_path.exists()


def test_restore_rejects_rollback_output_inside_managed_images(tmp_path: Path):
    backup = _backup_module()
    source_database = tmp_path / "source.sqlite"
    source_static = tmp_path / "source-static"
    _application_database(source_database)
    archive_path = tmp_path / "incoming.zip"
    backup.create_application_backup(
        source_database,
        source_static,
        archive_path,
    )
    target_database = tmp_path / "target.sqlite"
    target_static = tmp_path / "target-static"
    _application_database(target_database)
    unsafe_rollback = (
        target_static / "images" / "personas" / "rollback.zip"
    )
    original_database = target_database.read_bytes()

    with pytest.raises(
        backup.ApplicationRestoreError,
        match="rollback output path is unsafe",
    ):
        backup.restore_application_backup(
            archive_path,
            target_database,
            target_static,
            execute=True,
            confirmation="RESTORE FULL APPLICATION",
            rollback_output=unsafe_rollback,
        )

    assert target_database.read_bytes() == original_database
    assert not unsafe_rollback.exists()


def test_restore_blocks_when_sqlite_sidecar_indicates_active_database(
    tmp_path: Path,
):
    backup = _backup_module()
    source_database = tmp_path / "source.sqlite"
    source_static = tmp_path / "source-static"
    _application_database(source_database)
    archive_path = tmp_path / "incoming.zip"
    backup.create_application_backup(
        source_database,
        source_static,
        archive_path,
    )
    target_database = tmp_path / "target.sqlite"
    target_static = tmp_path / "target-static"
    _application_database(target_database)
    wal_path = Path(f"{target_database}-wal")
    wal_path.write_bytes(b"active-or-unclean")
    original_database = target_database.read_bytes()
    rollback_path = tmp_path / "rollback.zip"

    with pytest.raises(
        backup.ApplicationRestoreError,
        match="SQLite sidecar",
    ):
        backup.restore_application_backup(
            archive_path,
            target_database,
            target_static,
            execute=True,
            confirmation="RESTORE FULL APPLICATION",
            rollback_output=rollback_path,
        )

    assert target_database.read_bytes() == original_database
    assert wal_path.read_bytes() == b"active-or-unclean"
    assert not rollback_path.exists()


def test_publication_failure_restores_every_original_target(
    tmp_path: Path,
    monkeypatch,
):
    backup = _backup_module()
    source_database = tmp_path / "source.sqlite"
    source_static = tmp_path / "source-static"
    source_image = source_static / "images" / "personas" / "source.jpg"
    source_image.parent.mkdir(parents=True)
    source_image.write_bytes(b"source")
    _application_database(source_database)
    archive_path = tmp_path / "incoming.zip"
    backup.create_application_backup(
        source_database,
        source_static,
        archive_path,
    )

    target_database = tmp_path / "target.sqlite"
    target_static = tmp_path / "target-static"
    old_persona = target_static / "images" / "personas" / "old.jpg"
    old_adventure = target_static / "images" / "adventures" / "old.jpg"
    old_persona.parent.mkdir(parents=True)
    old_adventure.parent.mkdir(parents=True)
    old_persona.write_bytes(b"old-persona")
    old_adventure.write_bytes(b"old-adventure")
    _application_database(target_database)
    original_database = target_database.read_bytes()
    rollback_path = tmp_path / "rollback.zip"
    real_replace = backup.os.replace

    def fail_persona_publication(source, destination):
        if (
            ".application-restore-images-" in str(source)
            and Path(destination).name == "personas"
        ):
            raise OSError("forced persona publication failure")
        return real_replace(source, destination)

    monkeypatch.setattr(backup.os, "replace", fail_persona_publication)

    with pytest.raises(
        backup.ApplicationRestoreRolledBackError,
        match="original targets were restored",
    ):
        backup.restore_application_backup(
            archive_path,
            target_database,
            target_static,
            execute=True,
            confirmation="RESTORE FULL APPLICATION",
            rollback_output=rollback_path,
        )

    assert target_database.read_bytes() == original_database
    assert old_persona.read_bytes() == b"old-persona"
    assert old_adventure.read_bytes() == b"old-adventure"
    assert rollback_path.is_file()

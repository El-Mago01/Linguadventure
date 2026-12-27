import os
from pathlib import Path
import subprocess
import sys

from sqlalchemy import inspect
from sqlalchemy.exc import OperationalError

from click.testing import CliRunner

from src.models import Student, db


def _operator_app(tmp_path: Path):
    from src.app import create_app

    static_root = tmp_path / "static"
    (static_root / "images" / "adventures").mkdir(parents=True)
    (static_root / "images" / "personas").mkdir(parents=True)
    app = create_app(
        f"sqlite:///{tmp_path / 'linguadventure.sqlite'}",
        config={"SECRET_KEY": "test-secret", "TESTING": True},
    )
    app.static_folder = str(static_root)
    with app.app_context():
        db.create_all()
    return app


def test_operator_backup_creates_timestamped_recovery_set(
    tmp_path: Path,
    monkeypatch,
):
    import src.linguadventure as operator_cli

    app = _operator_app(tmp_path)
    monkeypatch.setattr(operator_cli, "_create_app", lambda: app, raising=False)
    backup_root = tmp_path / "backups"

    result = CliRunner().invoke(
        operator_cli.main,
        ["backup", "--root", str(backup_root)],
    )

    assert result.exit_code == 0, result.output
    backup_sets = list(backup_root.iterdir())
    assert len(backup_sets) == 1
    backup_set = backup_sets[0]
    assert backup_set.is_dir()
    assert set(path.name for path in backup_set.iterdir()) == {
        "linguadventure-application.zip",
        "linguadventure-catalog.json",
    }
    assert os.stat(backup_set).st_mode & 0o777 == 0o700
    for path in backup_set.iterdir():
        assert os.stat(path).st_mode & 0o777 == 0o600
    assert f"Created backup set {backup_set}" in result.output


def test_operator_verify_detects_tampered_backup_set(
    tmp_path: Path,
    monkeypatch,
):
    import src.linguadventure as operator_cli

    app = _operator_app(tmp_path)
    monkeypatch.setattr(operator_cli, "_create_app", lambda: app)
    backup_root = tmp_path / "backups"
    runner = CliRunner()
    created = runner.invoke(
        operator_cli.main,
        ["backup", "--root", str(backup_root)],
    )
    assert created.exit_code == 0, created.output
    backup_set = next(backup_root.iterdir())

    verified = runner.invoke(
        operator_cli.main,
        ["verify", "--root", str(backup_root)],
    )

    assert verified.exit_code == 0, verified.output
    assert f"Verified backup set {backup_set}" in verified.output

    (backup_set / "linguadventure-catalog.json").write_text(
        "{}",
        encoding="utf-8",
    )
    rejected = runner.invoke(
        operator_cli.main,
        ["verify", str(backup_set)],
    )

    assert rejected.exit_code == 3
    assert "Verification failed" in rejected.output
    assert "Traceback" not in rejected.output


def test_operator_restore_replaces_state_and_keeps_automatic_rollback(
    tmp_path: Path,
    monkeypatch,
):
    import src.linguadventure as operator_cli

    app = _operator_app(tmp_path)
    monkeypatch.setattr(operator_cli, "_create_app", lambda: app)
    backup_root = tmp_path / "backups"
    runner = CliRunner()
    created = runner.invoke(
        operator_cli.main,
        ["backup", "--root", str(backup_root)],
    )
    assert created.exit_code == 0, created.output
    backup_set = next(backup_root.iterdir())
    with app.app_context():
        db.session.add(Student(
            first_name="After",
            last_name="Backup",
            email="after-backup@example.com",
            password_hash="not-a-real-password-hash",
        ))
        db.session.commit()
        db.session.remove()
        db.engine.dispose()

    restored = runner.invoke(
        operator_cli.main,
        ["restore", "--root", str(backup_root)],
        input="RESTORE FULL APPLICATION\n",
    )

    assert restored.exit_code == 0, restored.output
    assert f"Restored backup set {backup_set}" in restored.output
    rollback_archives = list((backup_root / "rollbacks").glob("*.zip"))
    assert len(rollback_archives) == 1
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(Student.student_id))) == 0


def test_operator_restore_recovers_a_deleted_database(
    tmp_path: Path,
    monkeypatch,
):
    import src.linguadventure as operator_cli

    app = _operator_app(tmp_path)
    monkeypatch.setattr(operator_cli, "_create_app", lambda: app)
    backup_root = tmp_path / "backups"
    runner = CliRunner()
    created = runner.invoke(
        operator_cli.main,
        ["backup", "--root", str(backup_root)],
    )
    assert created.exit_code == 0, created.output
    database_path = tmp_path / "linguadventure.sqlite"
    with app.app_context():
        db.session.remove()
        db.engine.dispose()
    database_path.unlink()

    restored = runner.invoke(
        operator_cli.main,
        ["restore", "--root", str(backup_root)],
        input="RESTORE FULL APPLICATION\n",
    )

    assert restored.exit_code == 0, restored.output
    assert database_path.is_file()
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(Student.student_id))) == 0


def test_restoring_a_rollback_keeps_new_safety_archive_in_rollback_folder(
    tmp_path: Path,
    monkeypatch,
):
    import src.linguadventure as operator_cli

    app = _operator_app(tmp_path)
    monkeypatch.setattr(operator_cli, "_create_app", lambda: app)
    backup_root = tmp_path / "backups"
    runner = CliRunner()
    created = runner.invoke(
        operator_cli.main,
        ["backup", "--root", str(backup_root)],
    )
    assert created.exit_code == 0, created.output
    backup_set = next(backup_root.iterdir())
    with app.app_context():
        db.session.add(Student(
            first_name="After",
            last_name="Backup",
            email="after-backup@example.com",
            password_hash="not-a-real-password-hash",
        ))
        db.session.commit()
        db.session.remove()
        db.engine.dispose()
    first_restore = runner.invoke(
        operator_cli.main,
        ["restore", str(backup_set), "--root", str(backup_root)],
        input="RESTORE FULL APPLICATION\n",
    )
    assert first_restore.exit_code == 0, first_restore.output
    first_rollback = next((backup_root / "rollbacks").glob("*.zip"))

    rollback_restore = runner.invoke(
        operator_cli.main,
        ["restore", str(first_rollback), "--root", str(backup_root)],
        input="RESTORE FULL APPLICATION\n",
    )

    assert rollback_restore.exit_code == 0, rollback_restore.output
    assert len(list((backup_root / "rollbacks").glob("*.zip"))) == 2
    assert not (backup_root / "rollbacks" / "rollbacks").exists()


def test_installed_operator_command_needs_no_pythonpath(
    tmp_path: Path,
    monkeypatch,
):
    import src.linguadventure as operator_cli

    app = _operator_app(tmp_path)
    monkeypatch.setattr(operator_cli, "_create_app", lambda: app)
    backup_root = tmp_path / "backups"
    created = CliRunner().invoke(
        operator_cli.main,
        ["backup", "--root", str(backup_root)],
    )
    assert created.exit_code == 0, created.output
    outside_repository = tmp_path / "outside"
    outside_repository.mkdir()
    environment = os.environ.copy()
    environment.pop("PYTHONPATH", None)
    environment["LINGUADVENTURE_LOG_FILE"] = str(tmp_path / "operator.log")
    executable = Path(sys.executable).with_name("linguadventure")

    verified = subprocess.run(
        [str(executable), "verify", "--root", str(backup_root)],
        cwd=outside_repository,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )

    assert verified.returncode == 0, verified.stderr
    assert "Verified backup set" in verified.stdout


def test_operator_migrate_authoring_history_is_idempotent_and_preserves_data(
    tmp_path: Path,
    monkeypatch,
):
    import src.linguadventure as operator_cli
    from src.models import AuthoringRevision

    app = _operator_app(tmp_path)
    monkeypatch.setattr(operator_cli, "_create_app", lambda: app)
    with app.app_context():
        db.session.add(Student(
            first_name="Existing",
            last_name="Administrator",
            email="existing@example.com",
            password_hash="not-a-real-password-hash",
            is_admin=True,
        ))
        db.session.commit()
        AuthoringRevision.__table__.drop(db.engine)

    runner = CliRunner()
    first = runner.invoke(operator_cli.main, ["migrate-authoring-history"])
    second = runner.invoke(operator_cli.main, ["migrate-authoring-history"])

    assert first.exit_code == 0, first.output
    assert "Migration applied" in first.output
    assert second.exit_code == 0, second.output
    assert "already current" in second.output
    with app.app_context():
        assert "authoring_revision" in inspect(db.engine).get_table_names()
        assert db.session.scalar(
            db.select(db.func.count(Student.student_id))
        ) == 1

    import src.migrations.add_authoring_revision as migration

    def fail_inspection(_engine):
        raise OperationalError(
            "inspect database",
            {},
            OSError("configured database cannot be opened"),
        )

    monkeypatch.setattr(migration, "inspect", fail_inspection)
    inaccessible = runner.invoke(
        operator_cli.main,
        ["migrate-authoring-history"],
    )
    assert inaccessible.exit_code == 4
    assert "migration failed" in inaccessible.output.lower()
    assert "could not inspect the configured database" in inaccessible.output


def test_operator_migrate_authoring_readiness_is_idempotent_and_preserves_data(
    tmp_path: Path,
    monkeypatch,
):
    import src.linguadventure as operator_cli
    from src.models import AdventureReadinessReview

    app = _operator_app(tmp_path)
    monkeypatch.setattr(operator_cli, "_create_app", lambda: app)
    with app.app_context():
        db.session.add(Student(
            first_name="Existing",
            last_name="Administrator",
            email="readiness-existing@example.com",
            password_hash="not-a-real-password-hash",
            is_admin=True,
        ))
        db.session.commit()
        AdventureReadinessReview.__table__.drop(db.engine)

    runner = CliRunner()
    first = runner.invoke(operator_cli.main, ["migrate-authoring-readiness"])
    second = runner.invoke(operator_cli.main, ["migrate-authoring-readiness"])

    assert first.exit_code == 0, first.output
    assert "Migration applied" in first.output
    assert second.exit_code == 0, second.output
    assert "already current" in second.output
    with app.app_context():
        assert "adventure_readiness_review" in inspect(db.engine).get_table_names()
        assert db.session.scalar(
            db.select(db.func.count(Student.student_id))
        ) == 1

"""Short operator commands for LinguAdventure administration and recovery."""

from __future__ import annotations

from datetime import UTC, datetime
import os
from pathlib import Path
import shutil
import sys
import tempfile

import click


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
DEFAULT_BACKUP_ROOT = PROJECT_ROOT / "secure" / "backup"
APPLICATION_ARCHIVE = "linguadventure-application.zip"
CATALOG_ARCHIVE = "linguadventure-catalog.json"


class OperatorCliError(click.ClickException):
    """Operator failure with a stable automation-facing exit code."""

    def __init__(self, message: str, exit_code: int):
        super().__init__(message)
        self.exit_code = exit_code


def _create_app():
    from src.app import create_app

    return create_app()


def _record_operator_action(
    action: str,
    target: str,
    success: bool,
) -> None:
    from src.security_audit import record_admin_action

    record_admin_action(
        actor_id="cli",
        action=action,
        target=target,
        success=success,
    )


@click.group()
def main() -> None:
    """LinguAdventure operator commands."""


@main.command("migrate-authoring-history")
def migrate_authoring_history_command() -> None:
    """Add durable AI authoring history to the configured application database."""
    from src.migrations.add_authoring_revision import (
        AuthoringHistoryMigrationError,
        upgrade,
    )
    from src.models import db

    try:
        app = _create_app()
        with app.app_context():
            changed = upgrade(db.engine)
    except (AuthoringHistoryMigrationError, OSError, RuntimeError) as exc:
        _record_operator_action(
            "authoring_history.migrate",
            "database:configured",
            False,
        )
        raise OperatorCliError(
            f"Authoring history migration failed: {exc}",
            4,
        ) from exc
    _record_operator_action(
        "authoring_history.migrate",
        "database:configured",
        True,
    )
    click.echo(
        "Migration applied."
        if changed
        else "Authoring history schema is already current."
    )


@main.command("migrate-authoring-readiness")
def migrate_authoring_readiness_command() -> None:
    """Add saved readiness-review evidence to the configured database."""
    from src.migrations.add_adventure_readiness_review import (
        AuthoringReadinessMigrationError,
        upgrade,
    )
    from src.models import db

    try:
        app = _create_app()
        with app.app_context():
            changed = upgrade(db.engine)
    except (AuthoringReadinessMigrationError, OSError, RuntimeError) as exc:
        _record_operator_action(
            "authoring_readiness.migrate",
            "database:configured",
            False,
        )
        raise OperatorCliError(
            f"Authoring readiness migration failed: {exc}",
            4,
        ) from exc
    _record_operator_action(
        "authoring_readiness.migrate",
        "database:configured",
        True,
    )
    click.echo(
        "Migration applied."
        if changed
        else "Authoring readiness schema is already current."
    )


@main.command("backup")
@click.option(
    "--root",
    "backup_root",
    type=click.Path(path_type=Path, file_okay=False),
    default=DEFAULT_BACKUP_ROOT,
    envvar="LINGUADVENTURE_BACKUP_ROOT",
    show_default=True,
)
def backup_command(backup_root: Path) -> None:
    """Create one dated application and portable-catalog backup set."""

    from src.adventures.catalog_backup import CatalogBackupError
    from src.data_manager import DataManager
    from src.operations.application_backup import (
        ApplicationBackupError,
        create_application_backup,
    )
    from src.operations.application_backup_cli import _configured_paths

    backup_root = backup_root.expanduser().resolve()
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    destination = backup_root / timestamp
    staging: Path | None = None
    try:
        backup_root.mkdir(parents=True, exist_ok=True)
        backup_root.chmod(0o700)
        if destination.exists():
            raise OperatorCliError(
                f"A backup set already exists for {timestamp}",
                4,
            )
        staging = Path(
            tempfile.mkdtemp(prefix=".backup-set-", dir=backup_root)
        )
        staging.chmod(0o700)
        app = _create_app()
        with app.app_context():
            database_path, static_root = _configured_paths()
            catalog = DataManager.export_catalog_backup(
                static_root,
                static_url_path=app.static_url_path or "/static",
            )
            application_result = create_application_backup(
                database_path,
                static_root,
                staging / APPLICATION_ARCHIVE,
            )
        catalog_path = staging / CATALOG_ARCHIVE
        catalog_path.write_text(
            catalog.model_dump_json(indent=2) + "\n",
            encoding="utf-8",
        )
        catalog_path.chmod(0o600)
        os.replace(staging, destination)
        staging = None
    except OperatorCliError:
        _record_operator_action("backup_set.create", "backup-set", False)
        raise
    except (
        ApplicationBackupError,
        CatalogBackupError,
        OSError,
        RuntimeError,
    ) as exc:
        _record_operator_action("backup_set.create", "backup-set", False)
        raise OperatorCliError(f"Backup failed: {exc}", 4) from exc
    finally:
        if staging is not None:
            shutil.rmtree(staging, ignore_errors=True)

    _record_operator_action(
        "backup_set.create",
        f"backup-set:{application_result.content_digest}",
        True,
    )
    click.echo(f"Created backup set {destination}")
    click.echo(f"Application digest: {application_result.content_digest}")
    click.echo(f"Catalog digest: {catalog.content_digest}")


def _resolve_backup_target(
    target: Path | None,
    backup_root: Path,
) -> Path:
    if target is not None:
        return target.expanduser().resolve()
    backup_root = backup_root.expanduser().resolve()
    candidates = []
    if backup_root.is_dir():
        candidates = sorted(
            path
            for path in backup_root.iterdir()
            if path.is_dir() and not path.name.startswith(".")
        )
        candidates.reverse()
    for candidate in candidates:
        if (candidate / APPLICATION_ARCHIVE).is_file():
            return candidate
    legacy_archive = backup_root / APPLICATION_ARCHIVE
    if legacy_archive.is_file():
        return legacy_archive
    raise OperatorCliError(
        f"No backup set was found in {backup_root}",
        3,
    )


def _verify_backup_target(target: Path):
    from pydantic import ValidationError

    from src.adventures.catalog_backup import CatalogBackupV1
    from src.operations.application_backup import (
        ApplicationBackupError,
        inspect_application_backup,
    )
    from src.operations.application_backup_cli import (
        _configured_schema_fingerprint,
    )

    application_path = (
        target / APPLICATION_ARCHIVE if target.is_dir() else target
    )
    catalog_path = target / CATALOG_ARCHIVE if target.is_dir() else None
    if not application_path.is_file():
        raise OperatorCliError(
            "Verification failed: application archive is missing from "
            f"{target}",
            3,
        )
    if catalog_path is not None and not catalog_path.is_file():
        raise OperatorCliError(
            f"Verification failed: catalog archive is missing from {target}",
            3,
        )
    try:
        application = inspect_application_backup(
            application_path,
            expected_schema_fingerprint=_configured_schema_fingerprint(),
        )
        catalog = (
            CatalogBackupV1.model_validate_json(
                catalog_path.read_text(encoding="utf-8")
            )
            if catalog_path is not None
            else None
        )
    except ApplicationBackupError as exc:
        raise OperatorCliError(f"Verification failed: {exc}", 3) from exc
    except (OSError, ValidationError, ValueError) as exc:
        raise OperatorCliError(
            "Verification failed: catalog backup is invalid",
            3,
        ) from exc
    return application_path, application, catalog


@main.command("verify")
@click.argument(
    "target",
    required=False,
    type=click.Path(path_type=Path, exists=True),
)
@click.option(
    "--root",
    "backup_root",
    type=click.Path(path_type=Path, file_okay=False),
    default=DEFAULT_BACKUP_ROOT,
    envvar="LINGUADVENTURE_BACKUP_ROOT",
    show_default=True,
)
def verify_command(target: Path | None, backup_root: Path) -> None:
    """Verify a backup set, or the newest set when TARGET is omitted."""

    try:
        resolved_target = _resolve_backup_target(target, backup_root)
        app = _create_app()
        with app.app_context():
            _application_path, application, catalog = _verify_backup_target(
                resolved_target
            )
    except OperatorCliError:
        _record_operator_action("backup_set.verify", "backup-set", False)
        raise
    except (OSError, RuntimeError) as exc:
        _record_operator_action("backup_set.verify", "backup-set", False)
        raise OperatorCliError(f"Verification failed: {exc}", 3) from exc
    _record_operator_action(
        "backup_set.verify",
        f"backup-set:{application.content_digest}",
        True,
    )
    label = "backup set" if resolved_target.is_dir() else "backup archive"
    click.echo(f"Verified {label} {resolved_target}")
    click.echo(f"Application digest: {application.content_digest}")
    if catalog is not None:
        click.echo(f"Catalog digest: {catalog.content_digest}")


@main.command("restore")
@click.argument(
    "target",
    required=False,
    type=click.Path(path_type=Path, exists=True),
)
@click.option(
    "--root",
    "backup_root",
    type=click.Path(path_type=Path, file_okay=False),
    default=DEFAULT_BACKUP_ROOT,
    envvar="LINGUADVENTURE_BACKUP_ROOT",
    show_default=True,
)
def restore_command(target: Path | None, backup_root: Path) -> None:
    """Verify and restore a set, or the newest set when TARGET is omitted."""

    from src.models import db
    from src.operations.application_backup import (
        ApplicationBackupError,
        ApplicationRestoreNeedsAttentionError,
        ApplicationRestoreRolledBackError,
        restore_application_backup,
    )
    from src.operations.application_backup_cli import _configured_paths

    resolved_target = _resolve_backup_target(target, backup_root)
    try:
        app = _create_app()
    except (OSError, RuntimeError) as exc:
        _record_operator_action("backup_set.restore", "backup-set", False)
        raise OperatorCliError(f"Restore failed: {exc}", 4) from exc
    with app.app_context():
        application_path, _application, _catalog = _verify_backup_target(
            resolved_target
        )
        database_path, static_root = _configured_paths()
        confirmation = click.prompt(
            "Type RESTORE FULL APPLICATION to continue",
            default="",
            show_default=False,
        )
        if confirmation != "RESTORE FULL APPLICATION":
            _record_operator_action(
                "backup_set.restore",
                "backup-set",
                False,
            )
            raise OperatorCliError(
                "Restore cancelled: confirmation did not match",
                4,
            )

        rollback_root = backup_root.expanduser().resolve() / "rollbacks"
        try:
            rollback_root.mkdir(parents=True, exist_ok=True)
            rollback_root.chmod(0o700)
        except OSError as exc:
            _record_operator_action(
                "backup_set.restore",
                "backup-set",
                False,
            )
            raise OperatorCliError(
                "Restore failed: rollback directory is unavailable: "
                f"{rollback_root}",
                4,
            ) from exc
        rollback_timestamp = datetime.now(UTC).strftime(
            "%Y%m%dT%H%M%S%fZ"
        )
        rollback_path = (
            rollback_root / f"pre-restore-{rollback_timestamp}.zip"
        )
        created_placeholder = False
        if not database_path.exists():
            try:
                database_path.parent.mkdir(parents=True, exist_ok=True)
                descriptor = os.open(
                    database_path,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                    0o600,
                )
                os.close(descriptor)
                created_placeholder = True
            except OSError as exc:
                _record_operator_action(
                    "backup_set.restore",
                    "backup-set",
                    False,
                )
                raise OperatorCliError(
                    "Restore failed: database target is unavailable: "
                    f"{database_path}",
                    4,
                ) from exc
        db.session.remove()
        db.engine.dispose()
        try:
            result = restore_application_backup(
                application_path,
                database_path,
                static_root,
                execute=True,
                confirmation=confirmation,
                rollback_output=rollback_path,
            )
        except ApplicationRestoreNeedsAttentionError as exc:
            _record_operator_action(
                "backup_set.restore",
                "backup-set",
                False,
            )
            raise OperatorCliError(
                f"Restore needs operator attention: {exc}",
                6,
            ) from exc
        except ApplicationRestoreRolledBackError as exc:
            if (
                created_placeholder
                and database_path.is_file()
                and database_path.stat().st_size == 0
            ):
                database_path.unlink()
            _record_operator_action(
                "backup_set.restore",
                "backup-set",
                False,
            )
            raise OperatorCliError(
                f"Restore failed and was rolled back: {exc}",
                5,
            ) from exc
        except ApplicationBackupError as exc:
            if (
                created_placeholder
                and database_path.is_file()
                and database_path.stat().st_size == 0
            ):
                database_path.unlink()
            _record_operator_action(
                "backup_set.restore",
                "backup-set",
                False,
            )
            raise OperatorCliError(f"Restore failed: {exc}", 4) from exc

    _record_operator_action(
        "backup_set.restore",
        f"backup-set:{result.content_digest}",
        True,
    )
    label = "backup set" if resolved_target.is_dir() else "backup archive"
    click.echo(f"Restored {label} {resolved_target}")
    click.echo(f"Application digest: {result.content_digest}")
    click.echo(f"Pre-restore rollback: {result.rollback_path}")

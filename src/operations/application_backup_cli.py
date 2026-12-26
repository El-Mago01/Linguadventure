"""Offline Flask CLI for persisted application backup and recovery."""

from __future__ import annotations

import json
from pathlib import Path

import click
from flask import current_app
from flask.cli import with_appcontext

from src.models import db
from src.operations.application_backup import (
    ApplicationBackupCreationError,
    ApplicationBackupError,
    ApplicationBackupValidationError,
    ApplicationRestoreNeedsAttentionError,
    ApplicationRestoreRolledBackError,
    create_application_backup,
    database_schema_fingerprint,
    inspect_application_backup,
    restore_application_backup,
)
from src.security_audit import record_admin_action


class ApplicationBackupCliError(click.ClickException):
    """Click failure with a stable automation-facing exit code."""

    def __init__(self, message: str, exit_code: int):
        super().__init__(message)
        self.exit_code = exit_code


def _cli_failure(error: Exception) -> ApplicationBackupCliError:
    if isinstance(error, ApplicationBackupValidationError):
        return ApplicationBackupCliError(str(error), 3)
    if isinstance(error, ApplicationRestoreNeedsAttentionError):
        return ApplicationBackupCliError(str(error), 6)
    if isinstance(error, ApplicationRestoreRolledBackError):
        return ApplicationBackupCliError(str(error), 5)
    if isinstance(error, ApplicationBackupCreationError):
        return ApplicationBackupCliError(str(error), 4)
    return ApplicationBackupCliError(str(error), 4)


def _configured_paths() -> tuple[Path, Path]:
    engine_url = db.engine.url
    if engine_url.get_backend_name() != "sqlite" or not engine_url.database:
        raise click.ClickException(
            "Application backup currently requires file-backed SQLite."
        )
    if engine_url.database == ":memory:":
        raise click.ClickException(
            "Application backup cannot use an in-memory SQLite database."
        )
    static_folder = current_app.static_folder
    if not static_folder:
        raise click.ClickException("The application static folder is missing.")
    return Path(engine_url.database).resolve(), Path(static_folder).resolve()


def _emit_model(value, as_json: bool, summary: str) -> None:
    if as_json:
        click.echo(json.dumps(value.model_dump(mode="json"), sort_keys=True))
    else:
        click.echo(summary)


def _configured_schema_fingerprint() -> str | None:
    database_path, _static_root = _configured_paths()
    if not database_path.is_file():
        return None
    try:
        return database_schema_fingerprint(database_path)
    except ApplicationBackupError:
        return None


@click.group("application-backup")
def application_backup_cli() -> None:
    """Create, inspect, and restore persisted application backups."""


@application_backup_cli.command("create")
@click.option(
    "--output",
    type=click.Path(path_type=Path, dir_okay=False),
    required=True,
)
@click.option("--json", "as_json", is_flag=True)
@with_appcontext
def create_command(output: Path, as_json: bool) -> None:
    """Create a protected SQLite and managed-image recovery bundle."""

    try:
        database_path, static_root = _configured_paths()
        result = create_application_backup(
            database_path,
            static_root,
            output,
        )
    except (ApplicationBackupError, click.ClickException) as exc:
        record_admin_action(
            actor_id="cli",
            action="application_backup.create",
            target="application-backup:output",
            success=False,
        )
        if isinstance(exc, click.ClickException):
            raise _cli_failure(exc) from exc
        raise _cli_failure(exc) from exc
    record_admin_action(
        actor_id="cli",
        action="application_backup.create",
        target=f"application-backup:{result.content_digest}",
        success=True,
    )
    _emit_model(
        result,
        as_json,
        (
            f"Created {result.archive_path} ({result.asset_count} assets, "
            f"digest {result.content_digest})."
        ),
    )


@application_backup_cli.command("inspect")
@click.argument(
    "archive",
    type=click.Path(path_type=Path, exists=True, dir_okay=False),
)
@click.option("--json", "as_json", is_flag=True)
@with_appcontext
def inspect_command(archive: Path, as_json: bool) -> None:
    """Validate and report on a backup without writing application state."""

    try:
        result = inspect_application_backup(
            archive,
            expected_schema_fingerprint=_configured_schema_fingerprint(),
        )
    except ApplicationBackupError as exc:
        record_admin_action(
            actor_id="cli",
            action="application_backup.inspect",
            target="application-backup:archive",
            success=False,
        )
        raise _cli_failure(exc) from exc
    record_admin_action(
        actor_id="cli",
        action="application_backup.inspect",
        target=f"application-backup:{result.content_digest}",
        success=True,
    )
    _emit_model(
        result,
        as_json,
        (
            f"Valid backup: {result.asset_count} assets, "
            f"digest {result.content_digest}, "
            f"restore allowed: {'yes' if result.can_restore else 'no'}."
        ),
    )


@application_backup_cli.command("restore")
@click.argument(
    "archive",
    type=click.Path(path_type=Path, exists=True, dir_okay=False),
)
@click.option("--execute", is_flag=True)
@click.option("--confirm")
@click.option(
    "--rollback-output",
    type=click.Path(path_type=Path, dir_okay=False),
)
@click.option("--json", "as_json", is_flag=True)
@with_appcontext
def restore_command(
    archive: Path,
    execute: bool,
    confirm: str | None,
    rollback_output: Path | None,
    as_json: bool,
) -> None:
    """Inspect by default, or restore while the web application is stopped."""

    try:
        database_path, static_root = _configured_paths()
        result = restore_application_backup(
            archive,
            database_path,
            static_root,
            execute=execute,
            confirmation=confirm,
            rollback_output=rollback_output,
            expected_schema_fingerprint=_configured_schema_fingerprint(),
        )
    except (ApplicationBackupError, click.ClickException) as exc:
        record_admin_action(
            actor_id="cli",
            action="application_backup.restore",
            target="application-backup:archive",
            success=False,
        )
        if isinstance(exc, click.ClickException):
            raise _cli_failure(exc) from exc
        raise _cli_failure(exc) from exc
    record_admin_action(
        actor_id="cli",
        action="application_backup.restore",
        target=f"application-backup:{result.content_digest}",
        success=True,
    )
    verb = "Restored" if result.executed else "Inspected"
    _emit_model(
        result,
        as_json,
        f"{verb} application backup {result.content_digest}.",
    )

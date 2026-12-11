"""Guarded MC-3 recreation of the development SQLite database."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import UTC, datetime
import json
from pathlib import Path
import sqlite3

from flask import Flask
from pydantic import ValidationError

from src.adventures.content_contract import LocaleBundleV2
from src.models import db


CONFIRMATION_TOKEN = "MC-3-RESET"


class ResetBlockedError(RuntimeError):
    """Raised before any mutation when an MC-3 reset safety gate fails."""


@dataclass(frozen=True)
class ResetResult:
    executed: bool
    bundles: int
    adventures: int
    scenes: int
    personas: int
    backup_path: Path | None = None


def _read_checkpoint(bundle_root: Path, report_path: Path) -> ResetResult:
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ResetBlockedError(f"MC-2 checkpoint report cannot be read: {exc}") from exc

    if report.get("success") is not True or report.get("errors"):
        raise ResetBlockedError("MC-2 checkpoint is not successful or contains errors")

    report_bundles = report.get("bundles")
    if not isinstance(report_bundles, list) or not report_bundles:
        raise ResetBlockedError("MC-2 checkpoint contains no locale bundles")

    bundle_root = bundle_root.resolve()
    adventure_count = 0
    scene_count = 0
    persona_count = 0
    for entry in report_bundles:
        relative_content = entry.get("content_file", "")
        content_path = (bundle_root / relative_content).resolve()
        if not content_path.is_relative_to(bundle_root):
            raise ResetBlockedError("checkpoint content path escapes the bundle root")
        try:
            raw_bundle = json.loads(content_path.read_text(encoding="utf-8"))
            bundle = LocaleBundleV2.model_validate(raw_bundle)
        except (OSError, json.JSONDecodeError, ValidationError) as exc:
            raise ResetBlockedError(
                f"checkpoint bundle {relative_content!r} is invalid: {exc}"
            ) from exc

        if bundle.target_locale != entry.get("target_locale"):
            raise ResetBlockedError(
                f"checkpoint locale mismatch for {relative_content!r}"
            )

        bundle_scenes = sum(len(adventure.scenes) for adventure in bundle.adventures)
        expected_counts = (
            entry.get("adventures"),
            entry.get("scenes"),
            entry.get("personas"),
        )
        actual_counts = (len(bundle.adventures), bundle_scenes, len(bundle.personas))
        if expected_counts != actual_counts:
            raise ResetBlockedError(
                f"checkpoint counts do not match {relative_content!r}"
            )

        locale_root = content_path.parent
        asset_refs = [persona.asset_ref for persona in bundle.personas]
        asset_refs.extend(adventure.asset_ref for adventure in bundle.adventures)
        for asset_ref in (reference for reference in asset_refs if reference):
            if not (locale_root / asset_ref).is_file():
                raise ResetBlockedError(
                    f"checkpoint asset is missing: {bundle.target_locale}/{asset_ref}"
                )

        adventure_count += actual_counts[0]
        scene_count += actual_counts[1]
        persona_count += actual_counts[2]

    return ResetResult(
        executed=False,
        bundles=len(report_bundles),
        adventures=adventure_count,
        scenes=scene_count,
        personas=persona_count,
    )


def _create_empty_schema(database_path: Path) -> None:
    app = Flask("linguadventure-mc3-reset")
    app.config.update(
        SQLALCHEMY_DATABASE_URI=f"sqlite:///{database_path.as_posix()}",
        SECRET_KEY="mc3-reset-command-not-for-serving",
    )
    db.init_app(app)
    with app.app_context():
        db.create_all()


def _verify_empty_schema(database_path: Path) -> None:
    required_tables = {
        "student",
        "adventure_family",
        "persona_family",
        "adventure",
        "persona",
        "scene",
        "student_adventure",
        "session",
        "message",
    }
    with sqlite3.connect(database_path) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        missing = required_tables - tables
        if missing:
            raise ResetBlockedError(
                "new database is missing tables: " + ", ".join(sorted(missing))
            )
        for table in required_tables:
            count = connection.execute(
                f'SELECT COUNT(*) FROM "{table}"'
            ).fetchone()[0]
            if count:
                raise ResetBlockedError(f"new database table {table!r} is not empty")


def reset_development_database(
    *,
    database_path: str | Path,
    allowed_database_path: str | Path,
    bundle_root: str | Path,
    report_path: str | Path,
    execute: bool,
    confirmation: str | None = None,
) -> ResetResult:
    """Validate the MC-2 checkpoint and optionally recreate one exact database."""
    database_path = Path(database_path).resolve()
    allowed_database_path = Path(allowed_database_path).resolve()
    bundle_root = Path(bundle_root).resolve()
    report_path = Path(report_path).resolve()

    if database_path != allowed_database_path:
        raise ResetBlockedError(
            "reset target is not the allowed development database"
        )

    checked = _read_checkpoint(bundle_root, report_path)
    if not execute:
        return checked
    if confirmation != CONFIRMATION_TOKEN:
        raise ResetBlockedError(
            f"confirmation must be exactly {CONFIRMATION_TOKEN!r}"
        )
    if not database_path.is_file():
        raise ResetBlockedError("development database does not exist")

    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    backup_path = database_path.with_name(
        f"{database_path.name}.pre-mc3-{timestamp}.bak"
    )
    if backup_path.exists():
        raise ResetBlockedError(f"backup path already exists: {backup_path}")

    database_path.replace(backup_path)
    try:
        _create_empty_schema(database_path)
        _verify_empty_schema(database_path)
    except Exception:
        if database_path.exists():
            database_path.unlink()
        backup_path.replace(database_path)
        raise

    return ResetResult(
        executed=True,
        bundles=checked.bundles,
        adventures=checked.adventures,
        scenes=checked.scenes,
        personas=checked.personas,
        backup_path=backup_path,
    )


def main(argv: list[str] | None = None) -> int:
    project_root = Path(__file__).resolve().parents[2]
    default_database = project_root / "data" / "linguadventure.sqlite"
    default_bundle_root = project_root / "Adventure-schemes" / "v2"
    parser = argparse.ArgumentParser(
        description="Validate the MC-2 checkpoint and recreate the MC-3 development database."
    )
    parser.add_argument("--database", type=Path, default=default_database)
    parser.add_argument("--bundle-root", type=Path, default=default_bundle_root)
    parser.add_argument(
        "--report", type=Path, default=default_bundle_root / "export-report.json"
    )
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--confirm")
    arguments = parser.parse_args(argv)

    try:
        result = reset_development_database(
            database_path=arguments.database,
            allowed_database_path=default_database,
            bundle_root=arguments.bundle_root,
            report_path=arguments.report,
            execute=arguments.execute,
            confirmation=arguments.confirm,
        )
    except ResetBlockedError as exc:
        parser.exit(1, f"MC-3 reset blocked: {exc}\n")

    action = "recreated" if result.executed else "validated"
    print(
        f"MC-3 {action}: {result.bundles} bundles, "
        f"{result.adventures} adventures, {result.scenes} scenes, "
        f"{result.personas} personas"
    )
    if result.backup_path:
        print(f"Backup: {result.backup_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

import importlib
import json
import sqlite3
from pathlib import Path
from uuid import uuid4

import pytest


def _reset_module():
    try:
        return importlib.import_module("src.adventures.development_reset")
    except ModuleNotFoundError:
        pytest.fail("MC-3 development reset service is not implemented")


def _valid_bundle() -> dict:
    persona_id = str(uuid4())
    return {
        "schema_version": 2,
        "bundle_version": 1,
        "target_locale": "pt-PT",
        "authoring_locale": "en-GB",
        "personas": [
            {
                "content_id": persona_id,
                "family_id": str(uuid4()),
                "slug": "miguel-pereira",
                "target_locale": "pt-PT",
                "source_content_id": None,
                "version": 1,
                "status": "published",
                "first_name": "Miguel",
                "last_name": "Pereira",
                "nationality": "Portuguese",
                "description": "A helpful café owner",
                "gender": "male",
                "age": 42,
                "role": "Café owner",
                "asset_ref": None,
            }
        ],
        "adventures": [
            {
                "content_id": str(uuid4()),
                "family_id": str(uuid4()),
                "slug": "lost-backpack",
                "target_locale": "pt-PT",
                "authoring_locale": "en-GB",
                "source_content_id": None,
                "version": 1,
                "status": "published",
                "title": "Lost Backpack",
                "level": "A1",
                "minutes": 10,
                "setting": "Lisbon",
                "description": "Find a missing backpack",
                "intro": "",
                "objectives": "Ask simple questions",
                "story_outline": "Follow the clues",
                "cliff_hanger": "",
                "asset_ref": None,
                "scenes": [
                    {
                        "scene_key": "cafe",
                        "persona_ref": persona_id,
                        "title": "Café",
                        "situation": "",
                        "goal": "Find a clue",
                        "steps": "Ask Miguel for help",
                        "location": "Lisbon",
                        "intro": "",
                        "learning_focus": "Questions",
                        "vocabulary": "",
                        "grammar": "",
                        "must": "",
                        "must_not": "",
                        "exit": "",
                        "ending": "",
                    }
                ],
            }
        ],
    }


def _checkpoint(tmp_path: Path, *, success: bool = True, errors=None):
    bundle_root = tmp_path / "v2"
    locale_root = bundle_root / "pt-PT"
    locale_root.mkdir(parents=True)
    content_file = locale_root / "content.json"
    content_file.write_text(json.dumps(_valid_bundle()), encoding="utf-8")
    report_file = bundle_root / "export-report.json"
    report_file.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "success": success,
                "bundles": [
                    {
                        "target_locale": "pt-PT",
                        "adventures": 1,
                        "scenes": 1,
                        "personas": 1,
                        "assets_copied": 0,
                        "content_file": "pt-PT/content.json",
                    }
                ],
                "warnings": [],
                "errors": errors or [],
            }
        ),
        encoding="utf-8",
    )
    return bundle_root, report_file


def _legacy_database(path: Path) -> bytes:
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE legacy_record (value TEXT NOT NULL)")
        connection.execute("INSERT INTO legacy_record VALUES ('keep until reset')")
    return path.read_bytes()


def test_invalid_checkpoint_blocks_reset_without_changing_database(tmp_path):
    reset = _reset_module()
    bundle_root, report_file = _checkpoint(
        tmp_path,
        success=False,
        errors=[{"code": "broken", "entity": "bundle", "message": "bad"}],
    )
    database_path = tmp_path / "development.sqlite"
    original_bytes = _legacy_database(database_path)

    with pytest.raises(reset.ResetBlockedError, match="checkpoint"):
        reset.reset_development_database(
            database_path=database_path,
            allowed_database_path=database_path,
            bundle_root=bundle_root,
            report_path=report_file,
            execute=True,
            confirmation="MC-3-RESET",
        )

    assert database_path.read_bytes() == original_bytes
    assert not list(tmp_path.glob("*.pre-mc3-*.bak"))


def test_check_mode_validates_checkpoint_without_touching_database(tmp_path):
    reset = _reset_module()
    bundle_root, report_file = _checkpoint(tmp_path)
    database_path = tmp_path / "development.sqlite"
    original_bytes = _legacy_database(database_path)

    result = reset.reset_development_database(
        database_path=database_path,
        allowed_database_path=database_path,
        bundle_root=bundle_root,
        report_path=report_file,
        execute=False,
    )

    assert result.executed is False
    assert result.bundles == 1
    assert result.adventures == 1
    assert result.scenes == 1
    assert result.personas == 1
    assert result.backup_path is None
    assert database_path.read_bytes() == original_bytes


def test_confirmed_reset_backs_up_database_and_creates_empty_mc3_schema(tmp_path):
    reset = _reset_module()
    bundle_root, report_file = _checkpoint(tmp_path)
    database_path = tmp_path / "development.sqlite"
    original_bytes = _legacy_database(database_path)

    result = reset.reset_development_database(
        database_path=database_path,
        allowed_database_path=database_path,
        bundle_root=bundle_root,
        report_path=report_file,
        execute=True,
        confirmation="MC-3-RESET",
    )

    assert result.executed is True
    assert result.backup_path is not None
    assert result.backup_path.read_bytes() == original_bytes
    with sqlite3.connect(database_path) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        assert {"adventure_family", "persona_family", "adventure", "persona"} <= tables
        assert connection.execute("SELECT COUNT(*) FROM adventure").fetchone()[0] == 0
        columns = {
            row[1] for row in connection.execute("PRAGMA table_info(adventure)")
        }
        assert {
            "content_id",
            "family_id",
            "slug",
            "target_locale",
            "authoring_locale",
            "source_content_id",
            "version",
            "status",
        } <= columns


def test_reset_rejects_any_path_other_than_the_allowed_database(tmp_path):
    reset = _reset_module()
    bundle_root, report_file = _checkpoint(tmp_path)
    database_path = tmp_path / "other.sqlite"
    _legacy_database(database_path)

    with pytest.raises(reset.ResetBlockedError, match="allowed development database"):
        reset.reset_development_database(
            database_path=database_path,
            allowed_database_path=tmp_path / "development.sqlite",
            bundle_root=bundle_root,
            report_path=report_file,
            execute=True,
            confirmation="MC-3-RESET",
        )

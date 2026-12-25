import base64
import hashlib
import json
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID

import pytest
from flask import Flask
from PIL import Image
from pydantic import ValidationError

from src.models import (
    Adventure,
    AdventureFamily,
    Persona,
    PersonaFamily,
    Scene,
    db,
)


@pytest.fixture
def catalog_app(tmp_path):
    static_root = tmp_path / "static"
    app = Flask(__name__, static_folder=str(static_root))
    app.config.update(
        SECRET_KEY="test-secret",
        SQLALCHEMY_DATABASE_URI="sqlite://",
        TESTING=True,
    )
    db.init_app(app)
    with app.app_context():
        db.create_all()
        yield app, static_root
        db.session.remove()
        db.drop_all()


def _seed_catalog():
    persona_family = PersonaFamily(
        family_id=UUID("10000000-0000-0000-0000-000000000001"),
        created_at=datetime(2026, 1, 2, 3, 4, tzinfo=UTC),
    )
    adventure_family = AdventureFamily(
        family_id=UUID("20000000-0000-0000-0000-000000000001"),
        created_at=datetime(2026, 1, 3, 3, 4, tzinfo=UTC),
    )
    persona = Persona(
        content_id=UUID("30000000-0000-0000-0000-000000000001"),
        family=persona_family,
        slug="ines-costa",
        target_locale="pt-PT",
        version=1,
        status="published",
        first_name="Inês",
        last_name="Costa",
        nationality="Portuguese",
        description="A careful station clerk.",
        gender="female",
        age=41,
        role="Station clerk",
        portrait_description="At the ticket counter.",
        image_url="",
    )
    adventure = Adventure(
        content_id=UUID("40000000-0000-0000-0000-000000000001"),
        family=adventure_family,
        slug="last-train-home",
        target_locale="pt-PT",
        authoring_locale="en-GB",
        version=2,
        status="retired",
        title="The Last Train Home",
        creator="admin@example.com",
        complexity="moderate",
        minutes=15,
        setting="Porto station",
        description="Find a route home.",
        intro="The final train was cancelled.",
        objectives="Ask for alternatives.",
        story_outline="Speak with the station clerk.",
        cliff_hanger="",
        poster_visual_direction="Evening travel poster.",
        image_url="",
    )
    db.session.add_all([persona, adventure])
    db.session.flush()
    scene = Scene(
        adventure_id=adventure.adventure_id,
        persona_id=persona.persona_id,
        scene_order_nr=1,
        scene_key="station-counter",
        title="At the counter",
        situation="The learner needs another route.",
        goal="Find a valid connection.",
        steps="Explain the cancellation and offer a route.",
        location="Porto Campanhã",
        intro="Inês looks up from the timetable.",
        learning_focus="Travel questions",
        vocabulary="comboio; ligação",
        grammar="poder + infinitive",
        must="The direct train is cancelled.",
        must_not="Do not invent a direct train.",
        exit="The learner identifies the replacement route.",
        ending="Inês hands over the updated itinerary.",
    )
    db.session.add(scene)
    db.session.commit()
    return persona, adventure


def _rehash_payload(payload):
    canonical_payload = {
        key: value
        for key, value in payload.items()
        if key not in {"exported_at", "content_digest"}
    }
    payload["content_digest"] = hashlib.sha256(
        json.dumps(
            canonical_payload,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()


def test_export_preserves_portable_content_relationships(catalog_app):
    from src.adventures.catalog_backup import export_catalog_backup

    app, static_root = catalog_app
    with app.app_context():
        persona, adventure = _seed_catalog()

        backup = export_catalog_backup(static_root)

    assert backup.format == "linguadventure-catalog-backup"
    assert backup.schema_version == 1
    assert [item.family_id for item in backup.persona_families] == [
        UUID("10000000-0000-0000-0000-000000000001")
    ]
    assert [item.family_id for item in backup.adventure_families] == [
        UUID("20000000-0000-0000-0000-000000000001")
    ]
    assert backup.personas[0].content_id == persona.content_id
    assert backup.adventures[0].content_id == adventure.content_id
    assert backup.adventures[0].scenes[0].persona_ref == persona.content_id
    assert backup.adventures[0].scenes[0].scene_key == "station-counter"
    assert backup.adventures[0].scenes[0].scene_order_nr == 1
    serialized = backup.model_dump(mode="json")
    assert "persona_id" not in str(serialized)
    assert "adventure_id" not in str(serialized)
    assert "scene_id" not in str(serialized)


def test_export_embeds_and_deduplicates_managed_jpeg_assets(catalog_app):
    from src.adventures.catalog_backup import export_catalog_backup

    app, static_root = catalog_app
    image_buffer = BytesIO()
    Image.new("RGB", (40, 40), color=(12, 34, 56)).save(
        image_buffer,
        format="JPEG",
    )
    image_bytes = image_buffer.getvalue()
    expected_hash = hashlib.sha256(image_bytes).hexdigest()
    persona_image = static_root / "images" / "personas" / "shared.jpg"
    adventure_image = static_root / "images" / "adventures" / "shared.jpg"
    persona_image.parent.mkdir(parents=True)
    adventure_image.parent.mkdir(parents=True)
    persona_image.write_bytes(image_bytes)
    adventure_image.write_bytes(image_bytes)

    with app.app_context():
        persona, adventure = _seed_catalog()
        persona.image_url = "/static/images/personas/shared.jpg"
        adventure.image_url = "/static/images/adventures/shared.jpg"
        db.session.commit()

        backup = export_catalog_backup(static_root)

    assert backup.personas[0].asset_sha256 == expected_hash
    assert backup.adventures[0].asset_sha256 == expected_hash
    assert len(backup.assets) == 1
    assert backup.assets[0].sha256 == expected_hash
    assert backup.assets[0].size_bytes == len(image_bytes)
    assert base64.b64decode(backup.assets[0].data_base64) == image_bytes


def test_backup_contract_rejects_tampered_asset_bytes(catalog_app):
    from src.adventures.catalog_backup import (
        CatalogBackupV1,
        export_catalog_backup,
    )

    app, static_root = catalog_app
    image_buffer = BytesIO()
    Image.new("RGB", (40, 40), color=(90, 80, 70)).save(
        image_buffer,
        format="JPEG",
    )
    image_path = static_root / "images" / "personas" / "portrait.jpg"
    image_path.parent.mkdir(parents=True)
    image_path.write_bytes(image_buffer.getvalue())
    with app.app_context():
        persona, _adventure = _seed_catalog()
        persona.image_url = "/static/images/personas/portrait.jpg"
        db.session.commit()
        payload = export_catalog_backup(static_root).model_dump(mode="json")

    payload["assets"][0]["data_base64"] = base64.b64encode(
        b"different bytes"
    ).decode("ascii")
    with pytest.raises(ValidationError, match="asset"):
        CatalogBackupV1.model_validate(payload)


def test_content_digest_is_stable_and_rejects_tampering(catalog_app):
    from src.adventures.catalog_backup import (
        CatalogBackupV1,
        export_catalog_backup,
    )

    app, static_root = catalog_app
    with app.app_context():
        _seed_catalog()
        first = export_catalog_backup(static_root)
        second = export_catalog_backup(static_root)

    assert first.content_digest == second.content_digest
    payload = first.model_dump(mode="json")
    payload["adventures"][0]["title"] = "Tampered title"
    with pytest.raises(ValidationError, match="catalog content digest"):
        CatalogBackupV1.model_validate(payload)


def test_export_rejects_scene_with_missing_persona(catalog_app):
    from src.adventures.catalog_backup import (
        CatalogBackupError,
        export_catalog_backup,
    )

    app, static_root = catalog_app
    with app.app_context():
        _seed_catalog()
        scene = db.session.execute(db.select(Scene)).scalar_one()
        scene.persona_id = 9999
        db.session.commit()

        with pytest.raises(CatalogBackupError, match="persona"):
            export_catalog_backup(static_root)


def test_export_wraps_invalid_portable_lineage_as_backup_error(catalog_app):
    from src.adventures.catalog_backup import (
        CatalogBackupError,
        export_catalog_backup,
    )

    app, static_root = catalog_app
    with app.app_context():
        _persona, adventure = _seed_catalog()
        adventure.source_content_id = UUID(
            "90000000-0000-0000-0000-000000000004"
        )
        db.session.commit()

        with pytest.raises(CatalogBackupError, match="validation"):
            export_catalog_backup(static_root)


def test_backup_contract_rejects_unresolved_persona_reference(catalog_app):
    from src.adventures.catalog_backup import (
        CatalogBackupV1,
        export_catalog_backup,
    )

    app, static_root = catalog_app
    with app.app_context():
        _seed_catalog()
        payload = export_catalog_backup(static_root).model_dump(mode="json")

    payload["adventures"][0]["scenes"][0]["persona_ref"] = (
        "90000000-0000-0000-0000-000000000001"
    )
    _rehash_payload(payload)

    with pytest.raises(ValidationError, match="persona_ref"):
        CatalogBackupV1.model_validate(payload)


def test_backup_contract_rejects_missing_family_reference(catalog_app):
    from src.adventures.catalog_backup import (
        CatalogBackupV1,
        export_catalog_backup,
    )

    app, static_root = catalog_app
    with app.app_context():
        _seed_catalog()
        payload = export_catalog_backup(static_root).model_dump(mode="json")

    payload["adventures"][0]["family_id"] = (
        "90000000-0000-0000-0000-000000000002"
    )
    _rehash_payload(payload)

    with pytest.raises(ValidationError, match="family_id"):
        CatalogBackupV1.model_validate(payload)


def test_backup_contract_rejects_missing_source_content(catalog_app):
    from src.adventures.catalog_backup import (
        CatalogBackupV1,
        export_catalog_backup,
    )

    app, static_root = catalog_app
    with app.app_context():
        _seed_catalog()
        payload = export_catalog_backup(static_root).model_dump(mode="json")

    payload["adventures"][0]["source_content_id"] = (
        "90000000-0000-0000-0000-000000000003"
    )
    _rehash_payload(payload)

    with pytest.raises(ValidationError, match="source_content_id"):
        CatalogBackupV1.model_validate(payload)


def test_backup_contract_requires_contiguous_scene_order(catalog_app):
    from src.adventures.catalog_backup import (
        CatalogBackupV1,
        export_catalog_backup,
    )

    app, static_root = catalog_app
    with app.app_context():
        _seed_catalog()
        payload = export_catalog_backup(static_root).model_dump(mode="json")

    payload["adventures"][0]["scenes"][0]["scene_order_nr"] = 2
    _rehash_payload(payload)

    with pytest.raises(ValidationError, match="scene_order_nr"):
        CatalogBackupV1.model_validate(payload)


def test_backup_contract_rejects_missing_asset_reference(catalog_app):
    from src.adventures.catalog_backup import (
        CatalogBackupV1,
        export_catalog_backup,
    )

    app, static_root = catalog_app
    with app.app_context():
        _seed_catalog()
        payload = export_catalog_backup(static_root).model_dump(mode="json")

    payload["personas"][0]["asset_sha256"] = "f" * 64
    _rehash_payload(payload)

    with pytest.raises(ValidationError, match="asset_sha256"):
        CatalogBackupV1.model_validate(payload)


def test_backup_contract_requires_scene_persona_locale_match(catalog_app):
    from src.adventures.catalog_backup import (
        CatalogBackupV1,
        export_catalog_backup,
    )

    app, static_root = catalog_app
    with app.app_context():
        _seed_catalog()
        payload = export_catalog_backup(static_root).model_dump(mode="json")

    payload["personas"][0]["target_locale"] = "it-IT"
    _rehash_payload(payload)

    with pytest.raises(ValidationError, match="target_locale"):
        CatalogBackupV1.model_validate(payload)


def test_backup_contract_enforces_current_schema_numeric_bounds(catalog_app):
    from src.adventures.catalog_backup import (
        CatalogBackupV1,
        export_catalog_backup,
    )

    app, static_root = catalog_app
    with app.app_context():
        _seed_catalog()
        payload = export_catalog_backup(static_root).model_dump(mode="json")

    invalid_version = json.loads(json.dumps(payload))
    invalid_version["personas"][0]["version"] = 0
    _rehash_payload(invalid_version)
    with pytest.raises(ValidationError, match="version"):
        CatalogBackupV1.model_validate(invalid_version)

    invalid_duration = json.loads(json.dumps(payload))
    invalid_duration["adventures"][0]["minutes"] = 121
    _rehash_payload(invalid_duration)
    with pytest.raises(ValidationError, match="minutes"):
        CatalogBackupV1.model_validate(invalid_duration)


def test_admin_can_download_validated_catalog_backup(catalog_app, caplog):
    from src.admin import routes as admin_routes
    from src.adventures.catalog_backup import CatalogBackupV1

    app, _static_root = catalog_app
    app.register_blueprint(admin_routes.admin)
    administrator = SimpleNamespace(
        student_id=7,
        email="admin@example.com",
        is_authenticated=True,
        is_active=True,
        is_admin=True,
    )
    with app.app_context():
        _seed_catalog()

    with (
        patch.object(admin_routes, "current_user", administrator),
        app.test_client() as client,
        caplog.at_level("INFO", logger="security.audit"),
    ):
        response = client.get("/api/admin/catalog-backup")

    assert response.status_code == 200
    assert response.mimetype == "application/json"
    assert response.headers["Content-Disposition"].startswith(
        "attachment; filename=linguadventure-catalog-"
    )
    backup = CatalogBackupV1.model_validate_json(response.data)
    assert len(backup.adventures) == 1
    audit_events = [
        json.loads(record.message)
        for record in caplog.records
        if record.name == "security.audit"
    ]
    assert audit_events == [{
        "action": "catalog_backup.export",
        "actor_id": 7,
        "success": True,
        "target": "catalog:all",
    }]


def test_catalog_download_reports_inconsistent_content_safely(catalog_app, caplog):
    from src.admin import routes as admin_routes

    app, _static_root = catalog_app
    app.register_blueprint(admin_routes.admin)
    administrator = SimpleNamespace(
        student_id=7,
        email="admin@example.com",
        is_authenticated=True,
        is_active=True,
        is_admin=True,
    )
    with app.app_context():
        persona, _adventure = _seed_catalog()
        persona.image_url = "/static/images/personas/missing.jpg"
        db.session.commit()

    with (
        patch.object(admin_routes, "current_user", administrator),
        app.test_client() as client,
        caplog.at_level("INFO", logger="security.audit"),
    ):
        response = client.get("/api/admin/catalog-backup")

    assert response.status_code == 409
    assert response.get_json() == {
        "message": (
            "The catalog backup could not be created because stored content "
            "or a managed image is inconsistent."
        )
    }
    audit_events = [
        json.loads(record.message)
        for record in caplog.records
        if record.name == "security.audit"
    ]
    assert audit_events == [{
        "action": "catalog_backup.export",
        "actor_id": 7,
        "success": False,
        "target": "catalog:all",
    }]

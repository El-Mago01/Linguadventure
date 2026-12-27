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
    Message,
    Persona,
    PersonaFamily,
    Scene,
    Session,
    Student,
    Student_Adventure,
    db,
)


@pytest.fixture
def catalog_app(tmp_path):
    static_root = tmp_path / "static"
    app = Flask(__name__, static_folder=str(static_root))
    app.config.update(
        SECRET_KEY="test-secret",
        SQLALCHEMY_DATABASE_URI=f"sqlite:///{tmp_path / 'catalog.sqlite'}",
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


def _delete_catalog_content():
    for model in (
        Message,
        Session,
        Student_Adventure,
        Scene,
        Adventure,
        Persona,
        AdventureFamily,
        PersonaFamily,
    ):
        db.session.execute(db.delete(model))
    db.session.commit()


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


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (
            lambda payload: payload["personas"][0].update(
                target_locale="xx-ZZ"
            ),
            "supported",
        ),
        (
            lambda payload: payload["adventures"][0].update(
                authoring_locale="xx-ZZ"
            ),
            "supported",
        ),
        (
            lambda payload: payload["adventures"][0].update(current_scene=1),
            "current_scene",
        ),
        (
            lambda payload: payload["persona_families"].append(
                dict(payload["persona_families"][0])
            ),
            "family_id",
        ),
        (
            lambda payload: payload["personas"].append(
                dict(payload["personas"][0])
            ),
            "content_id",
        ),
        (
            lambda payload: payload["adventures"][0]["scenes"].append(
                {
                    **payload["adventures"][0]["scenes"][0],
                    "scene_order_nr": 2,
                }
            ),
            "scene_key",
        ),
    ],
)
def test_backup_contract_rejects_nonportable_catalog_shapes(
    catalog_app,
    mutate,
    message,
):
    from src.adventures.catalog_backup import (
        CatalogBackupV1,
        export_catalog_backup,
    )

    app, static_root = catalog_app
    with app.app_context():
        _seed_catalog()
        payload = export_catalog_backup(static_root).model_dump(mode="json")

    mutate(payload)
    _rehash_payload(payload)

    with pytest.raises(ValidationError, match=message):
        CatalogBackupV1.model_validate(payload)


def test_backup_contract_rejects_duplicate_edition_and_published_slots(
    catalog_app,
):
    from src.adventures.catalog_backup import (
        CatalogBackupV1,
        export_catalog_backup,
    )

    app, static_root = catalog_app
    with app.app_context():
        _seed_catalog()
        payload = export_catalog_backup(static_root).model_dump(mode="json")

    duplicate = dict(payload["personas"][0])
    duplicate["content_id"] = "30000000-0000-0000-0000-000000000002"
    payload["personas"].append(duplicate)
    _rehash_payload(payload)
    with pytest.raises(ValidationError, match="family.*locale.*version"):
        CatalogBackupV1.model_validate(payload)

    duplicate["version"] = 2
    duplicate["status"] = "published"
    payload["personas"][0]["status"] = "published"
    _rehash_payload(payload)
    with pytest.raises(ValidationError, match="published"):
        CatalogBackupV1.model_validate(payload)


def test_backup_contract_rejects_cross_family_lineage_and_unused_assets(
    catalog_app,
):
    from src.adventures.catalog_backup import (
        CatalogBackupV1,
        export_catalog_backup,
    )

    app, static_root = catalog_app
    with app.app_context():
        _seed_catalog()
        payload = export_catalog_backup(static_root).model_dump(mode="json")

    source = dict(payload["personas"][0])
    source["content_id"] = "30000000-0000-0000-0000-000000000002"
    source["family_id"] = "10000000-0000-0000-0000-000000000002"
    source["version"] = 2
    payload["persona_families"].append({
        "family_id": "10000000-0000-0000-0000-000000000002",
        "created_at": payload["persona_families"][0]["created_at"],
    })
    payload["personas"].append(source)
    payload["personas"][0]["source_content_id"] = source["content_id"]
    _rehash_payload(payload)
    with pytest.raises(ValidationError, match="same family"):
        CatalogBackupV1.model_validate(payload)

    payload["personas"][0]["source_content_id"] = None
    unused_image = BytesIO()
    Image.new("RGB", (2, 2), color=(1, 2, 3)).save(
        unused_image,
        format="JPEG",
    )
    unused_bytes = unused_image.getvalue()
    payload["assets"].append({
        "sha256": hashlib.sha256(unused_bytes).hexdigest(),
        "media_type": "image/jpeg",
        "size_bytes": len(unused_bytes),
        "data_base64": base64.b64encode(unused_bytes).decode("ascii"),
    })
    _rehash_payload(payload)
    with pytest.raises(ValidationError, match="unused"):
        CatalogBackupV1.model_validate(payload)


def test_inspection_is_read_only_and_blocks_a_nonempty_destination(catalog_app):
    from src.adventures.catalog_backup import (
        export_catalog_backup,
        inspect_catalog_backup,
    )

    app, static_root = catalog_app
    with app.app_context():
        _seed_catalog()
        backup = export_catalog_backup(static_root)
        counts_before = {
            "adventures": db.session.scalar(
                db.select(db.func.count()).select_from(Adventure)
            ),
            "personas": db.session.scalar(
                db.select(db.func.count()).select_from(Persona)
            ),
            "scenes": db.session.scalar(
                db.select(db.func.count()).select_from(Scene)
            ),
        }

        report = inspect_catalog_backup(backup)

        assert report.content_digest == backup.content_digest
        assert report.entity_counts == {
            "persona_families": 1,
            "adventure_families": 1,
            "personas": 1,
            "adventures": 1,
            "scenes": 1,
            "assets": 0,
        }
        assert report.asset_bytes == 0
        assert report.destination_counts["adventures"] == 1
        assert report.destination_counts["personas"] == 1
        assert report.destination_counts["scenes"] == 1
        assert report.can_restore is False
        assert report.blockers
        assert counts_before == {
            "adventures": db.session.scalar(
                db.select(db.func.count()).select_from(Adventure)
            ),
            "personas": db.session.scalar(
                db.select(db.func.count()).select_from(Persona)
            ),
            "scenes": db.session.scalar(
                db.select(db.func.count()).select_from(Scene)
            ),
        }


def test_catalog_empty_gate_counts_authoring_history(catalog_app):
    from datetime import UTC, datetime

    from src.adventures.catalog_backup import catalog_destination_counts
    from src.models import AuthoringRevision

    app, _static_root = catalog_app
    with app.app_context():
        db.session.add(AuthoringRevision(
            adventure_id=999,
            revision_number=1,
            workflow="creator",
            stage="saved",
            operation="legacy_save",
            snapshot_json={"project": {}, "draft": {}},
            change_json=["project", "draft"],
            summary="Legacy revision",
            created_at=datetime.now(UTC),
            content_fingerprint="a" * 64,
            provenance_available=False,
        ))
        db.session.commit()

        assert catalog_destination_counts()["authoring_revisions"] == 1


def test_catalog_empty_gate_counts_readiness_evidence(catalog_app):
    from src.adventures.catalog_backup import catalog_destination_counts
    from src.models import AdventureReadinessReview

    app, _static_root = catalog_app
    with app.app_context():
        db.session.add(AdventureReadinessReview(
            adventure_id=999,
            content_fingerprint="b" * 64,
            report_json={"ready_for_review": True},
            warning_acceptances_json={"duration_fit": "Reviewed."},
        ))
        db.session.commit()

        assert catalog_destination_counts()["readiness_reviews"] == 1

def test_restore_round_trip_preserves_catalog_assets_and_accounts(catalog_app):
    from src.adventures.catalog_backup import (
        export_catalog_backup,
        inspect_catalog_backup,
        restore_catalog_backup,
    )

    app, static_root = catalog_app
    image_buffer = BytesIO()
    Image.new("RGB", (40, 40), color=(22, 44, 66)).save(
        image_buffer,
        format="JPEG",
    )
    image_bytes = image_buffer.getvalue()
    digest = hashlib.sha256(image_bytes).hexdigest()
    persona_image = static_root / "images" / "personas" / "source.jpg"
    adventure_image = static_root / "images" / "adventures" / "source.jpg"
    persona_image.parent.mkdir(parents=True)
    adventure_image.parent.mkdir(parents=True)
    persona_image.write_bytes(image_bytes)
    adventure_image.write_bytes(image_bytes)

    with app.app_context():
        persona, adventure = _seed_catalog()
        persona.image_url = "/static/images/personas/source.jpg"
        adventure.image_url = "/static/images/adventures/source.jpg"
        account = Student(
            first_name="Ada",
            last_name="Admin",
            email="ada@example.com",
            password_hash="not-a-real-password",
            is_admin=True,
        )
        db.session.add(account)
        db.session.commit()
        backup = export_catalog_backup(static_root)

        _delete_catalog_content()
        report = inspect_catalog_backup(backup)
        assert report.can_restore is True

        result = restore_catalog_backup(
            backup,
            static_root,
            static_url_path="/static",
        )

        restored_persona = db.session.execute(
            db.select(Persona)
        ).scalar_one()
        restored_adventure = db.session.execute(
            db.select(Adventure)
        ).scalar_one()
        restored_scene = db.session.execute(db.select(Scene)).scalar_one()
        assert result.restored_counts == report.entity_counts
        assert restored_persona.content_id == persona.content_id
        assert restored_adventure.content_id == adventure.content_id
        assert restored_scene.persona_id == restored_persona.persona_id
        assert restored_scene.adventure_id == restored_adventure.adventure_id
        assert restored_persona.image_url == (
            f"/static/images/personas/{digest}.jpg"
        )
        assert restored_adventure.image_url == (
            f"/static/images/adventures/{digest}.jpg"
        )
        assert (static_root / "images" / "personas" / f"{digest}.jpg").read_bytes() == image_bytes
        assert (static_root / "images" / "adventures" / f"{digest}.jpg").read_bytes() == image_bytes
        assert db.session.scalar(
            db.select(db.func.count()).select_from(Student)
        ) == 1
        assert db.session.execute(
            db.select(Student).where(Student.email == "ada@example.com")
        ).scalar_one().is_admin is True

        round_trip = export_catalog_backup(static_root)
        assert round_trip.content_digest == backup.content_digest
        assert [asset.sha256 for asset in round_trip.assets] == [digest]


def test_restore_blocks_digest_filename_conflicts_without_writing_rows(
    catalog_app,
):
    from src.adventures.catalog_backup import (
        CatalogRestoreBlockedError,
        export_catalog_backup,
        restore_catalog_backup,
    )

    app, static_root = catalog_app
    image_buffer = BytesIO()
    Image.new("RGB", (8, 8), color=(8, 9, 10)).save(
        image_buffer,
        format="JPEG",
    )
    image_bytes = image_buffer.getvalue()
    with app.app_context():
        persona, _adventure = _seed_catalog()
        source = static_root / "images" / "personas" / "source.jpg"
        source.parent.mkdir(parents=True)
        source.write_bytes(image_bytes)
        persona.image_url = "/static/images/personas/source.jpg"
        db.session.commit()
        backup = export_catalog_backup(static_root)
        digest = backup.assets[0].sha256
        _delete_catalog_content()
        conflict = source.with_name(f"{digest}.jpg")
        conflict.write_bytes(b"not the expected bytes")

        with pytest.raises(CatalogRestoreBlockedError, match="hash"):
            restore_catalog_backup(backup, static_root)

        assert conflict.read_bytes() == b"not the expected bytes"
        assert db.session.scalar(
            db.select(db.func.count()).select_from(Persona)
        ) == 0


def test_restore_filesystem_failure_leaves_database_empty(catalog_app):
    from src.adventures.catalog_backup import (
        CatalogRestoreError,
        export_catalog_backup,
        restore_catalog_backup,
    )

    app, static_root = catalog_app
    image_buffer = BytesIO()
    Image.new("RGB", (8, 8), color=(3, 5, 7)).save(
        image_buffer,
        format="JPEG",
    )
    with app.app_context():
        persona, _adventure = _seed_catalog()
        source = static_root / "images" / "personas" / "source.jpg"
        source.parent.mkdir(parents=True)
        source.write_bytes(image_buffer.getvalue())
        persona.image_url = "/static/images/personas/source.jpg"
        db.session.commit()
        backup = export_catalog_backup(static_root)
        _delete_catalog_content()
        for path in (source, source.parent):
            if path.is_file():
                path.unlink()
            elif path.is_dir():
                path.rmdir()
        source.parent.write_text("blocks directory creation")

        with pytest.raises(CatalogRestoreError):
            restore_catalog_backup(backup, static_root)

        assert db.session.scalar(
            db.select(db.func.count()).select_from(Persona)
        ) == 0
        assert db.session.scalar(
            db.select(db.func.count()).select_from(Adventure)
        ) == 0


def test_admin_inspects_and_restores_the_exact_uploaded_backup(
    catalog_app,
    caplog,
):
    from src.admin import routes as admin_routes
    from src.adventures.catalog_backup import export_catalog_backup

    app, static_root = catalog_app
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
        backup_bytes = (
            export_catalog_backup(static_root).model_dump_json().encode()
        )
        _delete_catalog_content()

    with (
        patch.object(admin_routes, "current_user", administrator),
        app.test_client() as client,
        caplog.at_level("INFO", logger="security.audit"),
    ):
        inspection = client.post(
            "/api/admin/catalog-backup/inspect",
            data={
                "backup": (BytesIO(backup_bytes), "catalog.json"),
            },
            content_type="multipart/form-data",
        )
        assert inspection.status_code == 200
        inspection_payload = inspection.get_json()
        assert inspection_payload["can_restore"] is True
        assert inspection_payload["inspection_token"]
        assert inspection_payload["destination_counts"] == {
            "adventure_families": 0,
            "adventures": 0,
            "authoring_revisions": 0,
            "learner_reservations": 0,
            "messages": 0,
            "persona_families": 0,
            "personas": 0,
                "readiness_reviews": 0,
            "scenes": 0,
            "sessions": 0,
        }

        wrong_confirmation = client.post(
            "/api/admin/catalog-backup/restore",
            data={
                "backup": (BytesIO(backup_bytes), "catalog.json"),
                "inspection_token": inspection_payload["inspection_token"],
                "confirmation": "RESTORE",
            },
            content_type="multipart/form-data",
        )
        assert wrong_confirmation.status_code == 400

        restored = client.post(
            "/api/admin/catalog-backup/restore",
            data={
                "backup": (BytesIO(backup_bytes), "catalog.json"),
                "inspection_token": inspection_payload["inspection_token"],
                "confirmation": "RESTORE EMPTY CATALOG",
            },
            content_type="multipart/form-data",
        )

    assert restored.status_code == 200
    assert restored.get_json()["restored_counts"]["adventures"] == 1
    with app.app_context():
        assert db.session.scalar(
            db.select(db.func.count()).select_from(Adventure)
        ) == 1
    audit_actions = [
        json.loads(record.message)["action"]
        for record in caplog.records
        if record.name == "security.audit"
    ]
    assert audit_actions == [
        "catalog_backup.inspect",
        "catalog_backup.restore",
        "catalog_backup.restore",
    ]


def test_restore_rejects_a_token_for_different_backup_content(catalog_app):
    from src.admin import routes as admin_routes
    from src.adventures.catalog_backup import export_catalog_backup

    app, static_root = catalog_app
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
        payload = export_catalog_backup(static_root).model_dump(mode="json")
        original_bytes = json.dumps(payload).encode()
        payload["adventures"][0]["title"] = "Different valid backup"
        _rehash_payload(payload)
        changed_bytes = json.dumps(payload).encode()
        _delete_catalog_content()

    with (
        patch.object(admin_routes, "current_user", administrator),
        app.test_client() as client,
    ):
        inspection = client.post(
            "/api/admin/catalog-backup/inspect",
            data={
                "backup": (BytesIO(original_bytes), "catalog.json"),
            },
            content_type="multipart/form-data",
        ).get_json()
        response = client.post(
            "/api/admin/catalog-backup/restore",
            data={
                "backup": (BytesIO(changed_bytes), "catalog.json"),
                "inspection_token": inspection["inspection_token"],
                "confirmation": "RESTORE EMPTY CATALOG",
            },
            content_type="multipart/form-data",
        )

    assert response.status_code == 409
    assert "does not match" in response.get_json()["message"]


def test_inspection_rejects_malformed_upload_and_non_admin(catalog_app):
    from src.admin import routes as admin_routes

    app, _static_root = catalog_app
    app.register_blueprint(admin_routes.admin)
    administrator = SimpleNamespace(
        student_id=7,
        is_authenticated=True,
        is_active=True,
        is_admin=True,
    )
    non_admin = SimpleNamespace(
        student_id=8,
        is_authenticated=True,
        is_active=True,
        is_admin=False,
    )
    with app.test_client() as client:
        with patch.object(admin_routes, "current_user", administrator):
            malformed = client.post(
                "/api/admin/catalog-backup/inspect",
                data={
                    "backup": (BytesIO(b"not json"), "catalog.json"),
                },
                content_type="multipart/form-data",
            )
        with patch.object(admin_routes, "current_user", non_admin):
            forbidden = client.post(
                "/api/admin/catalog-backup/inspect",
                data={
                    "backup": (BytesIO(b"{}"), "catalog.json"),
                },
                content_type="multipart/form-data",
            )

    assert malformed.status_code == 400
    assert malformed.get_json() == {
        "message": "The selected file is not a valid catalog backup."
    }
    assert forbidden.status_code == 403


def test_app_limits_backup_requests_to_64_mib():
    from src.app import create_app

    app = create_app(
        "sqlite://",
        config={"SECRET_KEY": "test-secret", "TESTING": True},
    )

    assert app.config["MAX_CONTENT_LENGTH"] == 64 * 1024 * 1024


def test_database_commit_failure_removes_new_final_assets(
    catalog_app,
    monkeypatch,
):
    from src.adventures.catalog_backup import (
        CatalogRestoreError,
        export_catalog_backup,
        restore_catalog_backup,
    )

    app, static_root = catalog_app
    image_buffer = BytesIO()
    Image.new("RGB", (8, 8), color=(11, 12, 13)).save(
        image_buffer,
        format="JPEG",
    )
    with app.app_context():
        persona, _adventure = _seed_catalog()
        source = static_root / "images" / "personas" / "source.jpg"
        source.parent.mkdir(parents=True)
        source.write_bytes(image_buffer.getvalue())
        persona.image_url = "/static/images/personas/source.jpg"
        db.session.commit()
        backup = export_catalog_backup(static_root)
        digest_path = source.with_name(f"{backup.assets[0].sha256}.jpg")
        _delete_catalog_content()

        def fail_commit():
            raise RuntimeError("forced commit failure")

        monkeypatch.setattr(db.session, "commit", fail_commit)
        with pytest.raises(CatalogRestoreError):
            restore_catalog_backup(backup, static_root)

        assert not digest_path.exists()
        assert db.session.scalar(
            db.select(db.func.count()).select_from(Persona)
        ) == 0


def test_oversized_restore_is_json_and_audited_before_form_parsing(
    catalog_app,
    caplog,
):
    from src.admin import routes as admin_routes

    app, _static_root = catalog_app
    app.config["MAX_CONTENT_LENGTH"] = 512
    app.register_blueprint(admin_routes.admin)
    administrator = SimpleNamespace(
        student_id=7,
        is_authenticated=True,
        is_active=True,
        is_admin=True,
    )
    with (
        patch.object(admin_routes, "current_user", administrator),
        app.test_client() as client,
        caplog.at_level("INFO", logger="security.audit"),
    ):
        response = client.post(
            "/api/admin/catalog-backup/restore",
            data={
                "backup": (BytesIO(b"x" * 1024), "catalog.json"),
                "confirmation": "RESTORE EMPTY CATALOG",
            },
            content_type="multipart/form-data",
        )

    assert response.status_code == 413
    assert response.is_json
    assert json.loads(caplog.records[-1].message) == {
        "action": "catalog_backup.restore",
        "actor_id": 7,
        "success": False,
        "target": "catalog:upload",
    }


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

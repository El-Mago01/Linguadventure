from copy import deepcopy
import json
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError


PROJECT_ROOT = Path(__file__).resolve().parents[2]
EXAMPLE_BUNDLE = (
    PROJECT_ROOT / "Adventure-schemes" / "v2" / "pt-PT" / "content.json"
)
SCHEMA_ARTIFACT = (
    PROJECT_ROOT
    / "Adventure-schemes"
    / "schemas"
    / "v2"
    / "locale-bundle.schema.json"
)


def valid_bundle() -> dict:
    persona_id = "10000000-0000-4000-8000-000000000001"
    return {
        "schema_version": 2,
        "bundle_version": 1,
        "target_locale": "pt-PT",
        "authoring_locale": "en-GB",
        "personas": [
            {
                "content_id": persona_id,
                "family_id": "20000000-0000-4000-8000-000000000001",
                "slug": "antonio-ferreira",
                "target_locale": "pt-PT",
                "version": 1,
                "status": "published",
                "first_name": "António",
                "last_name": "Ferreira",
                "nationality": "Portuguese",
                "description": "A practical and helpful street worker.",
                "gender": "male",
                "age": 57,
                "role": "Street maintenance worker",
            }
        ],
        "adventures": [
            {
                "content_id": "30000000-0000-4000-8000-000000000001",
                "family_id": "40000000-0000-4000-8000-000000000001",
                "slug": "lost-in-lisbon",
                "target_locale": "pt-PT",
                "authoring_locale": "en-GB",
                "version": 1,
                "status": "published",
                "title": "Lost in Lisbon",
                "level": "A1-A2",
                "minutes": 20,
                "scenes": [
                    {
                        "scene_key": "wrong-direction",
                        "persona_ref": persona_id,
                        "title": "The Wrong Direction",
                        "steps": "Ask António where to find help.",
                        "learning_focus": "Asking for directions",
                    }
                ],
            }
        ],
    }


def test_valid_locale_bundle_resolves_portable_persona_reference():
    """Changing persona_ref from a portable UUID must break this test."""
    from src.adventures.content_contract import LocaleBundleV2

    bundle = LocaleBundleV2.model_validate(valid_bundle())

    assert bundle.target_locale == "pt-PT"
    assert bundle.adventures[0].scenes[0].persona_ref == UUID(
        "10000000-0000-4000-8000-000000000001"
    )


def test_filipino_locale_bundle_is_portable():
    from src.adventures.content_contract import LocaleBundleV2

    data = valid_bundle()
    data["target_locale"] = "fil-PH"
    data["personas"][0]["target_locale"] = "fil-PH"
    data["adventures"][0]["target_locale"] = "fil-PH"

    bundle = LocaleBundleV2.model_validate(data)

    assert bundle.target_locale == "fil-PH"


def test_dangling_persona_reference_is_rejected():
    """Removing persona-reference resolution must break this test."""
    from src.adventures.content_contract import LocaleBundleV2

    data = valid_bundle()
    data["adventures"][0]["scenes"][0]["persona_ref"] = str(uuid4())

    with pytest.raises(ValidationError, match="persona_ref"):
        LocaleBundleV2.model_validate(data)


@pytest.mark.parametrize("collection", ["personas", "adventures"])
def test_content_locale_must_match_bundle(collection):
    """Removing locale consistency checks must break this test."""
    from src.adventures.content_contract import LocaleBundleV2

    data = valid_bundle()
    data[collection][0]["target_locale"] = "it-IT"

    with pytest.raises(ValidationError, match="target_locale"):
        LocaleBundleV2.model_validate(data)


def test_duplicate_content_identity_is_rejected_across_content_types():
    """Removing global content-ID uniqueness must break this test."""
    from src.adventures.content_contract import LocaleBundleV2

    data = valid_bundle()
    data["adventures"][0]["content_id"] = data["personas"][0]["content_id"]

    with pytest.raises(ValidationError, match="content_id"):
        LocaleBundleV2.model_validate(data)


def test_duplicate_persona_slug_is_rejected():
    """Removing per-type slug uniqueness must break this test."""
    from src.adventures.content_contract import LocaleBundleV2

    data = valid_bundle()
    duplicate = deepcopy(data["personas"][0])
    duplicate["content_id"] = str(uuid4())
    data["personas"].append(duplicate)

    with pytest.raises(ValidationError, match="slug"):
        LocaleBundleV2.model_validate(data)


def test_duplicate_scene_key_is_rejected_within_an_adventure():
    """Removing scene-key uniqueness must break this test."""
    from src.adventures.content_contract import LocaleBundleV2

    data = valid_bundle()
    data["adventures"][0]["scenes"].append(
        deepcopy(data["adventures"][0]["scenes"][0])
    )

    with pytest.raises(ValidationError, match="scene_key"):
        LocaleBundleV2.model_validate(data)


@pytest.mark.parametrize(
    "asset_ref",
    [
        "/tmp/persona.jpg",
        "../persona.jpg",
        "assets/../persona.jpg",
        r"assets\persona.jpg",
        "https://example.com/persona.jpg",
        "data:image/jpeg;base64,abc",
    ],
)
def test_nonportable_asset_reference_is_rejected(asset_ref):
    """Removing portable asset-path validation must break this test."""
    from src.adventures.content_contract import LocaleBundleV2

    data = valid_bundle()
    data["personas"][0]["asset_ref"] = asset_ref

    with pytest.raises(ValidationError, match="asset_ref"):
        LocaleBundleV2.model_validate(data)


def test_empty_locale_bundle_is_rejected():
    """Removing the content-presence requirement must break this test."""
    from src.adventures.content_contract import LocaleBundleV2

    data = valid_bundle()
    data["personas"] = []
    data["adventures"] = []

    with pytest.raises(ValidationError):
        LocaleBundleV2.model_validate(data)


@pytest.mark.parametrize("field", ["persona_id", "scene_id", "adventure_id"])
def test_legacy_database_identifier_is_rejected(field):
    """Allowing database IDs into the portable contract must break this test."""
    from src.adventures.content_contract import LocaleBundleV2

    data = valid_bundle()
    target = data["adventures"][0]["scenes"][0]
    target[field] = 123

    with pytest.raises(ValidationError, match=field):
        LocaleBundleV2.model_validate(data)


def test_ambiguous_scene_language_field_is_rejected():
    """Restoring the ambiguous scene language field must break this test."""
    from src.adventures.content_contract import LocaleBundleV2

    data = valid_bundle()
    data["adventures"][0]["scenes"][0]["language"] = "Portuguese"

    with pytest.raises(ValidationError, match="language"):
        LocaleBundleV2.model_validate(data)


def test_unknown_locale_is_rejected():
    """Broadening locale input without registering it must break this test."""
    from src.adventures.content_contract import LocaleBundleV2

    data = valid_bundle()
    data["target_locale"] = "pt-BR"

    with pytest.raises(ValidationError, match="target_locale"):
        LocaleBundleV2.model_validate(data)


def test_unknown_schema_version_and_lifecycle_status_are_rejected():
    """Accepting incompatible schema or lifecycle values must break this test."""
    from src.adventures.content_contract import LocaleBundleV2

    wrong_schema = valid_bundle()
    wrong_schema["schema_version"] = 1
    with pytest.raises(ValidationError, match="schema_version"):
        LocaleBundleV2.model_validate(wrong_schema)

    wrong_status = valid_bundle()
    wrong_status["personas"][0]["status"] = "active"
    with pytest.raises(ValidationError, match="status"):
        LocaleBundleV2.model_validate(wrong_status)


def test_committed_portuguese_bundle_validates_and_round_trips():
    """Breaking the v2 example or serialization contract must break this test."""
    from src.adventures.content_contract import LocaleBundleV2

    data = json.loads(EXAMPLE_BUNDLE.read_text(encoding="utf-8"))
    bundle = LocaleBundleV2.model_validate(data)
    serialized = bundle.model_dump(mode="json")

    assert LocaleBundleV2.model_validate(serialized) == bundle


def test_committed_json_schema_matches_executable_contract():
    """Letting the checked-in JSON Schema drift must break this test."""
    from src.adventures.content_contract import LocaleBundleV2

    committed = json.loads(SCHEMA_ARTIFACT.read_text(encoding="utf-8"))

    assert committed == LocaleBundleV2.model_json_schema()

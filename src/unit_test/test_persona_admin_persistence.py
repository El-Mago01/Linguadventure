import base64
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from flask import Flask
from PIL import Image

from src.adventures.data_manager import PersonaDataManager
from src.models import Persona, db


def jpeg_bytes(color=(24, 96, 88)):
    output = BytesIO()
    Image.new("RGB", (64, 96), color).save(output, format="JPEG")
    return output.getvalue()


def persona_payload(**overrides):
    payload = {
        "target_locale": "pt-PT",
        "first_name": "Miguel",
        "last_name": "Pereira",
        "nationality": "Portuguese",
        "description": "A friendly café owner",
        "gender": "male",
        "age": 34,
        "role": "Café owner",
        "portrait_description": (
            "Standing behind the café counter in a green apron, viewed from "
            "the customer's conversational perspective."
        ),
    }
    payload.update(overrides)
    return payload


@pytest.fixture
def persona_admin_data(tmp_path):
    static_folder = tmp_path / "static"
    app = Flask(
        __name__,
        static_folder=str(static_folder),
        static_url_path="/static",
    )
    app.config.update(
        SQLALCHEMY_DATABASE_URI="sqlite://",
        TESTING=True,
    )
    db.init_app(app)

    with app.test_request_context():
        db.create_all()
        image_path = static_folder / "images" / "personas" / "existing.jpg"
        image_path.parent.mkdir(parents=True)
        image_path.write_bytes(b"existing image")
        persona = Persona(
            **persona_payload(),
            image_url="/static/images/personas/existing.jpg",
        )
        db.session.add(persona)
        db.session.commit()

        yield persona, image_path, static_folder

        db.session.remove()
        db.drop_all()


def test_metadata_update_preserves_existing_persona_image(persona_admin_data):
    persona, image_path, _ = persona_admin_data

    updated = PersonaDataManager.update_persona(
        persona.persona_id,
        persona_payload(role="Restaurant owner"),
    )

    assert updated is not None
    assert updated.role == "Restaurant owner"
    assert "behind the café counter" in updated.portrait_description
    assert updated.image_url == "/static/images/personas/existing.jpg"
    assert image_path.exists()


def test_explicit_image_removal_clears_reference_and_deletes_file(
    persona_admin_data,
):
    persona, image_path, _ = persona_admin_data

    updated = PersonaDataManager.update_persona(
        persona.persona_id,
        persona_payload(remove_image=True),
    )

    assert updated is not None
    assert updated.image_url == ""
    assert not image_path.exists()


def test_replacing_persona_image_deletes_old_file(persona_admin_data):
    persona, old_image_path, static_folder = persona_admin_data
    encoded_image = base64.b64encode(jpeg_bytes()).decode("ascii")

    updated = PersonaDataManager.update_persona(
        persona.persona_id,
        persona_payload(
            image_url=f"data:image/jpeg;base64,{encoded_image}",
        ),
    )

    assert updated is not None
    assert updated.image_url.startswith("/static/images/personas/")
    assert updated.image_url != "/static/images/personas/existing.jpg"
    new_image_path = static_folder / updated.image_url.removeprefix("/static/")
    with Image.open(new_image_path) as saved:
        assert saved.format == "JPEG"
        assert saved.size == (64, 96)
    assert not old_image_path.exists()


def test_removing_shared_image_keeps_file_for_other_persona(persona_admin_data):
    persona, image_path, _ = persona_admin_data
    other_persona = Persona(
        **persona_payload(first_name="Sofia", last_name="Silva"),
        image_url=persona.image_url,
    )
    db.session.add(other_persona)
    db.session.commit()

    updated = PersonaDataManager.update_persona(
        persona.persona_id,
        persona_payload(remove_image=True),
    )

    assert updated is not None
    assert updated.image_url == ""
    assert other_persona.image_url == "/static/images/personas/existing.jpg"
    assert image_path.exists()


def test_deleting_persona_deletes_its_unshared_image(persona_admin_data):
    persona, image_path, _ = persona_admin_data
    persona_id = persona.persona_id

    deleted = PersonaDataManager.delete_persona(persona_id)

    assert deleted is not None
    assert db.session.get(Persona, persona_id) is None
    assert not image_path.exists()


@pytest.mark.parametrize(
    "field",
    ["first_name", "last_name", "description", "gender", "age", "role"],
)
def test_create_rejects_empty_model_required_fields(persona_admin_data, field):
    payload = persona_payload(**{field: ""})

    created, reason = PersonaDataManager.create_persona(payload)

    assert created is None
    assert field in reason


@pytest.mark.parametrize("age", ["unknown", 3, 131])
def test_create_rejects_invalid_persona_age(persona_admin_data, age):
    created, reason = PersonaDataManager.create_persona(
        persona_payload(age=age),
    )

    assert created is None
    assert "age" in reason


def test_create_saves_nationality_and_canonical_image_url(persona_admin_data):
    _, _, static_folder = persona_admin_data
    encoded_image = base64.b64encode(jpeg_bytes()).decode("ascii")

    created, reason = PersonaDataManager.create_persona(
        persona_payload(
            nationality="Brazilian",
            image_url=f"data:image/jpeg;base64,{encoded_image}",
        ),
    )

    assert created is not None, reason
    assert created.nationality == "Brazilian"
    assert created.serialize()["portrait_description"].startswith("Standing behind")
    assert created.slug == "miguel-pereira-2"
    assert created.image_url.startswith("/static/images/personas/")
    image_path = static_folder / created.image_url.removeprefix("/static/")
    with Image.open(image_path) as saved:
        assert saved.format == "JPEG"
        assert saved.size == (64, 96)


def test_create_accepts_managed_image_url_from_export(persona_admin_data):
    created, reason = PersonaDataManager.create_persona(
        persona_payload(
            first_name="Sofia",
            last_name="Silva",
            image_url="/static/images/personas/existing.jpg",
        ),
    )

    assert created is not None, reason
    assert created.image_url == "/static/images/personas/existing.jpg"


def test_create_rejects_a_mime_spoofed_jpeg_upload(persona_admin_data):
    encoded_image = base64.b64encode(b"this is not a jpeg").decode("ascii")

    created, reason = PersonaDataManager.create_persona(
        persona_payload(
            first_name="Invalid",
            last_name="Image",
            image_url=f"data:image/jpeg;base64,{encoded_image}",
        ),
    )

    assert created is None
    assert "valid JPEG" in reason


def test_create_persona_route_returns_validation_message():
    from src.admin import routes

    app = Flask(__name__)
    app.config.update(
        LOGIN_DISABLED=True,
        SECRET_KEY="test-secret",
        TESTING=True,
    )
    app.register_blueprint(routes.admin)

    with (
        patch.object(
            routes,
            "current_user",
            SimpleNamespace(
                is_admin=True,
                is_active=True,
                student_id=1,
            ),
        ),
        patch.object(
            routes.dm,
            "create_persona",
            return_value=(None, "role is required"),
        ),
    ):
        with app.test_client() as client:
            response = client.post("/admin/personas/new", json=persona_payload(role=""))

    assert response.status_code == 400
    assert response.get_json() == {"message": "role is required"}


def test_update_persona_route_explains_that_portrait_references_are_live():
    from src.admin import routes

    app = Flask(__name__)
    app.config.update(
        LOGIN_DISABLED=True,
        SECRET_KEY="test-secret",
        TESTING=True,
    )
    app.register_blueprint(routes.admin)
    persona = SimpleNamespace(
        persona_id=7,
        version=1,
        status="draft",
    )

    with (
        patch.object(
            routes,
            "current_user",
            SimpleNamespace(
                is_admin=True,
                is_active=True,
                student_id=1,
            ),
        ),
        patch.object(routes.dm, "update_persona", return_value=persona),
    ):
        with app.test_client() as client:
            response = client.put(
                "/api/personas/7",
                json={"image_url": "data:image/jpeg;base64,dGVzdA=="},
            )

    assert response.status_code == 200
    assert response.get_json() == {
        "id": 7,
        "message": (
            "Persona updated. Adventures using this persona already use the "
            "new portrait; no adventure update is required."
        ),
        "status": "draft",
        "update_kind": "updated",
        "version": 1,
        "version_created": False,
    }

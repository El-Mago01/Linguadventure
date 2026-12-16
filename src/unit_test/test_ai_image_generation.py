import base64
from io import BytesIO
from types import SimpleNamespace

import pytest
from flask import Flask
from PIL import Image
from unittest.mock import patch


def jpeg_base64(size=(1024, 1536), color=(34, 96, 88)):
    output = BytesIO()
    Image.new("RGB", size, color).save(output, format="JPEG")
    return base64.b64encode(output.getvalue()).decode("ascii")


class RecordingImageGateway:
    def __init__(self, image_base64):
        self.image_base64 = image_base64
        self.calls = []

    def generate(self, **request):
        self.calls.append(("generate", request))
        return self.image_base64

    def edit(self, **request):
        self.calls.append(("edit", request))
        return self.image_base64


def test_openai_edit_omits_generate_only_moderation_parameter():
    from src.adventures.image_generation import OpenAIImageGateway

    class Images:
        def __init__(self):
            self.request = None

        def edit(self, *, image, prompt, model, size, quality, output_format,
                 output_compression, n, safety_identifier):
            self.request = {
                "image": image,
                "prompt": prompt,
                "model": model,
                "size": size,
                "quality": quality,
                "output_format": output_format,
                "output_compression": output_compression,
                "n": n,
                "safety_identifier": safety_identifier,
            }
            return SimpleNamespace(
                data=[SimpleNamespace(b64_json=jpeg_base64((1536, 1024)))]
            )

    images = Images()
    gateway = OpenAIImageGateway(SimpleNamespace(images=images))

    gateway.edit(
        images=[BytesIO(b"reference")],
        prompt="Poster",
        model="gpt-image-2.5-flare",
        size="1536x1024",
        quality="medium",
        output_format="jpeg",
        output_compression=85,
        moderation="auto",
        n=1,
        safety_identifier="admin-123",
    )

    assert images.request["prompt"] == "Poster"


def persona_fixture(**overrides):
    data = {
        "first_name": "Miguel",
        "last_name": "Pereira",
        "nationality": "Portuguese",
        "description": "A warm, observant café owner who speaks directly.",
        "gender": "male",
        "age": 44,
        "role": "Café owner",
        "target_locale": "pt-PT",
        "portrait_description": (
            "Salt-and-pepper hair and a green apron, standing behind the "
            "café counter near the espresso machine."
        ),
        "image_url": "",
    }
    data.update(overrides)
    return SimpleNamespace(**data)


def test_persona_generation_uses_the_canonical_character_and_context():
    from src.adventures.image_generation import ImageGenerationService

    gateway = RecordingImageGateway(jpeg_base64())
    service = ImageGenerationService(
        gateway,
        model="gpt-image-2.5-flare",
        quality="medium",
    )

    result = service.generate_persona(
        persona_fixture(),
        feedback="Make the café feel brighter.",
        safety_identifier="admin-123",
    )

    operation, request = gateway.calls[0]
    assert operation == "generate"
    assert request["size"] == "1024x1536"
    assert request["output_format"] == "jpeg"
    assert request["safety_identifier"] == "admin-123"
    assert "Miguel Pereira" in request["prompt"]
    assert "Café owner" in request["prompt"]
    assert "behind the café counter" in request["prompt"]
    assert "learner" in request["prompt"].lower()
    assert "Make the café feel brighter." in request["prompt"]
    assert result["candidate"].startswith("data:image/jpeg;base64,")
    assert result["model"] == "gpt-image-2.5-flare"


def test_generated_candidate_is_rejected_when_it_is_not_an_image():
    from src.adventures.image_generation import (
        ImageGenerationError,
        ImageGenerationService,
    )

    gateway = RecordingImageGateway(base64.b64encode(b"not an image").decode())
    service = ImageGenerationService(gateway)

    with pytest.raises(ImageGenerationError) as error:
        service.generate_persona(persona_fixture())

    assert error.value.code == "invalid_image_output"
    assert error.value.retryable is True


def test_poster_generation_uses_only_four_portrait_references():
    from src.adventures.image_generation import ImageGenerationService

    gateway = RecordingImageGateway(jpeg_base64((1536, 1024)))
    service = ImageGenerationService(gateway)
    personas = [
        persona_fixture(
            first_name=f"Person{number}",
            last_name="Example",
            role=f"Role {number}",
            portrait_description=f"Visual identity {number}",
        )
        for number in range(1, 6)
    ]
    references = [
        (f"person-{number}.jpg", base64.b64decode(jpeg_base64((64, 96))))
        for number in range(1, 6)
    ]

    result = service.generate_adventure_poster(
        {
            "title": "The Missing Transfer",
            "setting": "Several banks in Porto",
            "description": "Trace a delayed international transfer.",
            "story_outline": "Visit the banks and compare their answers.",
            "poster_visual_direction": "Realistic, welcoming travel mystery",
        },
        personas,
        reference_images=references,
    )

    operation, request = gateway.calls[0]
    assert operation == "edit"
    assert request["size"] == "1536x1024"
    assert len(request["images"]) == 4
    assert "Person5 Example" in request["prompt"]
    assert result["warnings"] == [
        "Only the first four persona portraits were used as visual references."
    ]


def test_poster_without_portraits_generates_with_a_missing_portrait_warning():
    from src.adventures.image_generation import ImageGenerationService

    gateway = RecordingImageGateway(jpeg_base64((1536, 1024)))
    service = ImageGenerationService(gateway)

    result = service.generate_adventure_poster(
        {
            "title": "A Day at the Bank",
            "setting": "A bank in Lisbon",
            "description": "Resolve an account problem.",
            "story_outline": "Explain the issue and agree on a solution.",
            "poster_visual_direction": "Natural documentary photography",
        },
        [persona_fixture(image_url="")],
        reference_images=[],
    )

    operation, request = gateway.calls[0]
    assert operation == "generate"
    assert "Miguel Pereira" in request["prompt"]
    assert result["warnings"] == [
        "One or more personas have no accepted portrait; their descriptions were used instead."
    ]


class RouteImageService:
    def __init__(self, *, error=None):
        self.error = error
        self.calls = []

    def generate_persona(self, persona, **options):
        if self.error:
            raise self.error
        self.calls.append(("persona", persona, options))
        return {
            "candidate": "data:image/jpeg;base64,Y2FuZGlkYXRl",
            "model": "test-image-model",
            "warnings": [],
        }

    def generate_adventure_poster(self, adventure, personas, **options):
        if self.error:
            raise self.error
        self.calls.append(("adventure", adventure, personas, options))
        return {
            "candidate": "data:image/jpeg;base64,cG9zdGVy",
            "model": "test-image-model",
            "warnings": ["One persona has no portrait."],
        }


def image_route_app(service):
    from src.admin import routes

    app = Flask(__name__)
    app.config.update(
        LOGIN_DISABLED=True,
        SECRET_KEY="test-secret",
        TESTING=True,
    )
    app.extensions["ai_image_service"] = service
    app.register_blueprint(routes.admin)
    return app


def admin_user():
    return SimpleNamespace(
        is_admin=True,
        is_active=True,
        student_id=17,
        email="admin@example.com",
    )


def test_persona_portrait_route_generates_an_unpersisted_candidate():
    from src.admin import routes

    service = RouteImageService()
    app = image_route_app(service)
    persona = persona_fixture(persona_id=7)

    with (
        patch.object(routes, "current_user", admin_user()),
        patch.object(routes.dm, "get_persona", return_value=persona, create=True),
        patch.object(routes, "record_admin_action"),
        app.test_client() as client,
    ):
        response = client.post(
            "/api/personas/7/portrait/generate",
            json={"feedback": "Show more of the counter."},
        )

    assert response.status_code == 200
    assert response.get_json()["candidate"].startswith("data:image/jpeg;base64,")
    operation, selected, options = service.calls[0]
    assert operation == "persona"
    assert selected is persona
    assert options["feedback"] == "Show more of the counter."
    assert options["safety_identifier"] != "admin@example.com"


def test_image_route_returns_actionable_provider_error():
    from src.admin import routes
    from src.adventures.image_generation import ImageGenerationError

    service = RouteImageService(error=ImageGenerationError(
        "The image request was blocked. Adjust the visual description.",
        code="moderation_blocked",
        retryable=False,
        status_code=422,
    ))
    app = image_route_app(service)

    with (
        patch.object(routes, "current_user", admin_user()),
        patch.object(
            routes.dm,
            "get_persona",
            return_value=persona_fixture(persona_id=7),
            create=True,
        ),
        patch.object(routes, "record_admin_action"),
        app.test_client() as client,
    ):
        response = client.post("/api/personas/7/portrait/generate", json={})

    assert response.status_code == 422
    assert response.get_json() == {
        "message": "The image request was blocked. Adjust the visual description.",
        "code": "moderation_blocked",
        "retryable": False,
    }


def test_adventure_poster_route_preserves_first_scene_persona_order():
    from src.admin import routes

    service = RouteImageService()
    app = image_route_app(service)
    adventure = {
        "adventure_id": 9,
        "title": "Four Banks",
        "scenes": [
            {"scene_order_nr": 1, "persona_id": 12},
            {"scene_order_nr": 2, "persona_id": 11},
            {"scene_order_nr": 3, "persona_id": 12},
        ],
    }
    personas = {
        11: persona_fixture(persona_id=11, first_name="Sofia"),
        12: persona_fixture(persona_id=12, first_name="Rui"),
    }

    with (
        patch.object(routes, "current_user", admin_user()),
        patch.object(routes.dm, "get_adventure", return_value=adventure),
        patch.object(
            routes.dm,
            "get_persona",
            side_effect=lambda persona_id: personas[persona_id],
            create=True,
        ),
        patch.object(routes, "record_admin_action"),
        app.test_client() as client,
    ):
        response = client.post(
            "/api/adventures/9/poster/generate",
            json={"feedback": "Use warmer light."},
        )

    assert response.status_code == 200
    _, selected_adventure, selected_personas, options = service.calls[0]
    assert selected_adventure is adventure
    assert [persona.persona_id for persona in selected_personas] == [12, 11]
    assert options["feedback"] == "Use warmer light."

from types import SimpleNamespace
from copy import deepcopy
from pathlib import Path

import pytest
from flask import Flask
from pydantic import ValidationError
from werkzeug.security import generate_password_hash


def minimal_brief(**overrides):
    payload = {
        "target_locale": "pt-PT",
        "authoring_locale": "en-GB",
        "complexity": "moderate",
        "premise": "A bakery has misplaced a birthday-cake order.",
    }
    payload.update(overrides)
    return payload


def outline_payload(**overrides):
    payload = {
        "status": "outline_ready",
        "outline": {
            "title": "The Missing Cake Order",
            "summary": "Trace a missing order through Porto.",
            "objectives": ["Ask about dates", "Negotiate an alternative"],
            "setting": "A bakery in Porto",
            "tone": "Friendly and realistic",
            "complexity": "moderate",
            "complexity_rationale": "The learner follows two connected clues.",
            "estimated_minutes": 20,
            "personas": [
                {
                    "proposal_key": "bakery-owner",
                    "name_or_role": "Bakery owner",
                    "narrative_role": "Helps trace the missing order",
                    "description": "Friendly but under pressure",
                    "reuse_candidate_ids": [7],
                }
            ],
            "scenes": [
                {
                    "scene_key": "bakery-counter",
                    "title": "At the counter",
                    "story_purpose": "Discover that the order is missing",
                    "learning_purpose": "Ask about dates and descriptions",
                    "goal": "Establish when the cake was ordered",
                    "persona_keys": ["bakery-owner"],
                    "transition": "A receipt points to the next clue",
                }
            ],
            "ending": "The bakery offers a workable replacement.",
            "assumptions": ["The administrator allows a realistic resolution"],
        },
    }
    payload.update(overrides)
    return payload


def test_authoring_brief_requires_creative_direction():
    from src.adventures.ai_creator import AuthoringBrief

    with pytest.raises(ValidationError, match="premise or learning objective"):
        AuthoringBrief.model_validate(
            minimal_brief(premise="", learning_objectives="")
        )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("target_locale", "pt-BR"),
        ("authoring_locale", "fr-FR"),
        ("complexity", "Moderate"),
        ("preferred_scene_count", 11),
        ("approximate_minutes", 121),
    ],
)
def test_authoring_brief_rejects_noncanonical_values(field, value):
    from src.adventures.ai_creator import AuthoringBrief

    with pytest.raises(ValidationError):
        AuthoringBrief.model_validate(minimal_brief(**{field: value}))


def test_authoring_result_rejects_more_than_three_clarification_questions():
    from src.adventures.ai_creator import AuthoringResult

    with pytest.raises(ValidationError):
        AuthoringResult.validate_python(
            {
                "status": "needs_clarification",
                "questions": [
                    {
                        "question_id": f"question-{number}",
                        "question": "Please clarify this part.",
                        "reason": "It changes the story structure.",
                    }
                    for number in range(4)
                ],
            }
        )


def test_outline_rejects_scene_persona_keys_that_do_not_resolve():
    from src.adventures.ai_creator import AuthoringResult

    payload = outline_payload()
    payload["outline"]["scenes"][0]["persona_keys"] = ["unknown-persona"]

    with pytest.raises(ValidationError, match="persona_keys"):
        AuthoringResult.validate_python(payload)


class StubGateway:
    def __init__(self, result):
        self.result = result
        self.system_prompt = ""
        self.payload = {}

    def generate(self, *, system_prompt, payload, output_schema):
        self.system_prompt = system_prompt
        self.payload = payload
        return self.result


def persona(persona_id=7, target_locale="pt-PT", status="published"):
    return SimpleNamespace(
        persona_id=persona_id,
        first_name="Sofia",
        last_name="Silva",
        role="Bakery owner",
        description="Helpful and practical",
        nationality="Portuguese",
        target_locale=target_locale,
        status=status,
    )


def test_outline_service_returns_validated_outline_with_scoped_catalog():
    from src.adventures.ai_creator import AdventureOutlineService, AuthoringBrief

    gateway = StubGateway(outline_payload())
    service = AdventureOutlineService(gateway)

    result = service.generate(
        AuthoringBrief.model_validate(minimal_brief()),
        [persona(), persona(8, target_locale="it-IT"), persona(9, status="retired")],
    )

    assert result.status == "outline_ready"
    assert result.outline.title == "The Missing Cake Order"
    assert gateway.payload["persona_catalog"] == [
        {
            "persona_id": 7,
            "display_name": "Sofia Silva",
            "role": "Bakery owner",
            "description": "Helpful and practical",
            "nationality": "Portuguese",
            "status": "published",
        }
    ]
    combined_input = f"{gateway.system_prompt}\n{gateway.payload}"
    assert "current_level" not in combined_input
    assert "CEFR" not in combined_input


def test_outline_service_rejects_invented_persona_candidate_ids():
    from src.adventures.ai_creator import (
        AdventureOutlineService,
        AuthoringBrief,
        AuthoringGenerationError,
    )

    payload = outline_payload()
    payload["outline"]["personas"][0]["reuse_candidate_ids"] = [999]
    service = AdventureOutlineService(StubGateway(payload))

    with pytest.raises(AuthoringGenerationError, match="persona reference"):
        service.generate(
            AuthoringBrief.model_validate(minimal_brief()),
            [persona()],
        )


@pytest.mark.parametrize(
    "brief_overrides",
    [
        {"clarification_round": 1},
        {"use_sensible_defaults": True},
    ],
)
def test_outline_service_requires_outline_after_clarification_or_defaults(
    brief_overrides,
):
    from src.adventures.ai_creator import (
        AdventureOutlineService,
        AuthoringBrief,
        AuthoringGenerationError,
    )

    result = {
        "status": "needs_clarification",
        "questions": [
            {
                "question_id": "desired-tone",
                "question": "Should the story be humorous or realistic?",
                "reason": "Tone changes the scene design.",
            }
        ],
    }
    service = AdventureOutlineService(StubGateway(result))

    with pytest.raises(AuthoringGenerationError, match="outline"):
        service.generate(
            AuthoringBrief.model_validate(minimal_brief(**brief_overrides)),
            [],
        )


def test_outline_service_rejects_output_that_changes_requested_complexity():
    from src.adventures.ai_creator import (
        AdventureOutlineService,
        AuthoringBrief,
        AuthoringGenerationError,
    )

    payload = outline_payload()
    payload["outline"]["complexity"] = "complex"

    with pytest.raises(AuthoringGenerationError, match="complexity"):
        AdventureOutlineService(StubGateway(payload)).generate(
            AuthoringBrief.model_validate(minimal_brief()),
            [persona()],
        )


def test_langchain_gateway_result_round_trips_through_outline_service():
    from src.adventures.ai_creator import (
        AdventureOutlineService,
        AuthoringBrief,
        AuthoringModelResponse,
        LangChainAuthoringGateway,
    )

    class StructuredModel:
        def invoke(self, _messages):
            return AuthoringModelResponse.model_validate(outline_payload())

    class Model:
        def with_structured_output(self, _schema, **_kwargs):
            return StructuredModel()

    result = AdventureOutlineService(
        LangChainAuthoringGateway(Model())
    ).generate(
        AuthoringBrief.model_validate(minimal_brief()),
        [persona()],
    )

    assert result.status == "outline_ready"
    assert result.outline.personas[0].reuse_candidate_ids == [7]


@pytest.fixture
def creator_api():
    from src.admin import routes as admin_routes
    from src.models import Persona, Student, db, login_manager

    project_root = Path(__file__).resolve().parents[2]
    app = Flask(
        __name__,
        template_folder=str(project_root / "templates"),
    )
    app.config.update(
        SECRET_KEY="test-secret",
        SQLALCHEMY_DATABASE_URI="sqlite://",
        TESTING=True,
        SESSION_PROTECTION=None,
    )
    db.init_app(app)
    login_manager.init_app(app)
    app.add_url_rule(
        "/student-home",
        endpoint="site_landing.student_home",
        view_func=lambda: "student home",
    )
    app.register_blueprint(admin_routes.admin)

    with app.app_context():
        db.create_all()
        administrator = Student(
            first_name="App",
            last_name="Admin",
            email="admin@example.com",
            password_hash=generate_password_hash("admin-password"),
            is_admin=True,
            is_active=True,
        )
        learner = Student(
            first_name="Regular",
            last_name="Learner",
            email="learner@example.com",
            password_hash=generate_password_hash("learner-password"),
            is_admin=False,
            is_active=True,
        )
        reusable_persona = Persona(
            first_name="Sofia",
            last_name="Silva",
            nationality="Portuguese",
            description="Helpful and practical",
            gender="female",
            age=35,
            role="Bakery owner",
            target_locale="pt-PT",
            status="published",
        )
        db.session.add_all([administrator, learner, reusable_persona])
        db.session.commit()
        ids = {
            "admin": administrator.student_id,
            "learner": learner.student_id,
            "persona": reusable_persona.persona_id,
        }

    yield app, ids

    with app.app_context():
        db.session.remove()
        db.drop_all()


def log_in(client, student_id):
    with client.session_transaction() as flask_session:
        flask_session["_user_id"] = str(student_id)
        flask_session["_fresh"] = True


def test_outline_api_is_admin_only(creator_api):
    app, ids = creator_api

    with app.test_client() as client:
        anonymous = client.post("/api/adventures/ai/outline", json=minimal_brief())
    with app.test_client() as client:
        log_in(client, ids["learner"])
        learner = client.post("/api/adventures/ai/outline", json=minimal_brief())

    assert anonymous.status_code == 401
    assert learner.status_code == 403


def test_ai_creator_page_is_admin_only_and_linked_from_library(creator_api):
    app, ids = creator_api

    with app.test_client() as client:
        log_in(client, ids["learner"])
        learner = client.get("/admin/adventures/ai/new")
    with app.test_client() as client:
        log_in(client, ids["admin"])
        creator = client.get("/admin/adventures/ai/new")
        library = client.get("/admin/adventure_admin/")

    assert learner.status_code == 403
    assert creator.status_code == 200
    assert "Create an adventure outline" in creator.get_data(as_text=True)
    assert '/admin/adventures/ai/new' in library.get_data(as_text=True)


def test_outline_api_returns_validated_outline_without_writing_content(
    creator_api,
):
    from src.models import Adventure, Persona, db

    app, ids = creator_api
    generated = deepcopy(outline_payload())
    generated["outline"]["personas"][0]["reuse_candidate_ids"] = [ids["persona"]]
    gateway = StubGateway(generated)
    app.extensions["ai_authoring_gateway"] = gateway

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            "/api/adventures/ai/outline",
            json=minimal_brief(),
        )

    assert response.status_code == 200
    response_data = response.get_json()
    assert response_data["outline"]["title"] == "The Missing Cake Order"
    assert response_data["outline"]["personas"][0]["reuse_candidates"] == [
        {
            "persona_id": ids["persona"],
            "display_name": "Sofia Silva",
            "role": "Bakery owner",
            "status": "published",
        }
    ]
    with app.app_context():
        assert db.session.query(Adventure).count() == 0
        assert db.session.query(Persona).count() == 1


def test_outline_api_reports_invalid_brief_without_calling_model(creator_api):
    app, ids = creator_api
    gateway = StubGateway(outline_payload())
    app.extensions["ai_authoring_gateway"] = gateway

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            "/api/adventures/ai/outline",
            json=minimal_brief(premise="", learning_objectives=""),
        )

    assert response.status_code == 400
    assert "premise or learning objective" in response.get_json()["message"]
    assert gateway.payload == {}


def test_outline_api_hides_generation_failure_details(creator_api):
    class FailingGateway:
        def generate(self, **_kwargs):
            raise RuntimeError("provider-secret-detail")

    app, ids = creator_api
    app.extensions["ai_authoring_gateway"] = FailingGateway()

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            "/api/adventures/ai/outline",
            json=minimal_brief(),
        )

    assert response.status_code == 502
    assert response.get_json() == {
        "message": "The AI could not generate a valid outline. Please try again."
    }
    assert "provider-secret-detail" not in response.get_data(as_text=True)


def test_outline_api_handles_model_initialization_failure(
    creator_api,
    monkeypatch,
):
    from src.admin import routes as admin_routes

    app, ids = creator_api
    monkeypatch.setattr(
        admin_routes.LangChainAuthoringGateway,
        "create",
        lambda **_kwargs: (_ for _ in ()).throw(
            RuntimeError("initialization-secret-detail")
        ),
    )

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            "/api/adventures/ai/outline",
            json=minimal_brief(),
        )

    assert response.status_code == 502
    assert response.get_json() == {
        "message": "The AI could not generate a valid outline. Please try again."
    }
    assert "initialization-secret-detail" not in response.get_data(as_text=True)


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


def test_authoring_brief_accepts_filipino_for_the_philippines():
    from src.adventures.ai_creator import AuthoringBrief

    brief = AuthoringBrief.model_validate(
        minimal_brief(target_locale="fil-PH")
    )

    assert brief.target_locale == "fil-PH"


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


def test_outline_rejects_unused_or_unassignable_persona_proposals():
    from src.adventures.ai_creator import AuthoringResult

    payload = outline_payload()
    payload["outline"]["personas"].append({
        "proposal_key": "unused-driver",
        "name_or_role": "Driver",
        "narrative_role": "Waits outside",
        "description": "A driver who is not assigned to a scene",
        "reuse_candidate_ids": [],
    })

    with pytest.raises(ValidationError, match="persona proposal"):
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
    assert "Create an adventure with AI" in creator.get_data(as_text=True)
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
    provenance = response_data["authoring_provenance"]
    assert provenance["actor_id"] == ids["admin"]
    assert provenance["workflow"] == "creator"
    assert provenance["operation"] == "generate_outline"
    assert provenance["prompt_identifier"] == "creator.outline.v1"
    assert len(provenance["prompt_fingerprint"]) == 64
    assert provenance["receipt"]
    assert "reuse_candidates" not in response_data["outline"]["personas"][0]
    assert response_data["persona_reuse_suggestions"]["bakery-owner"] == [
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


def test_outline_response_round_trips_into_full_draft_generation(creator_api):
    app, ids = creator_api
    generated_outline = {
        "status": "outline_ready",
        "outline": full_project_payload(ids["persona"])["outline"],
    }
    generated_outline["outline"]["personas"][0]["reuse_candidate_ids"] = [
        ids["persona"]
    ]
    app.extensions["ai_authoring_gateway"] = StubGateway(generated_outline)

    with app.test_client() as client:
        log_in(client, ids["admin"])
        outline_response = client.post(
            "/api/adventures/ai/outline",
            json=minimal_brief(),
        )
        outline_body = outline_response.get_json()
        app.extensions["ai_authoring_gateway"] = StubGateway(
            generated_full_draft()
        )
        draft_response = client.post(
            "/api/adventures/ai/draft",
            json={
                "brief": minimal_brief(),
                "outline": outline_body["outline"],
                "persona_resolutions": full_project_payload(
                    ids["persona"]
                )["persona_resolutions"],
            },
        )

    assert outline_response.status_code == 200
    assert draft_response.status_code == 200
    assert draft_response.get_json()["adventure"]["title"] == (
        "The Missing Cake Order"
    )


def test_draft_validation_reports_and_logs_safe_field_paths(
    creator_api,
    caplog,
):
    import logging

    app, ids = creator_api
    payload = full_project_payload(ids["persona"])
    payload["brief"]["premise"] = "PRIVATE PREMISE MUST NOT BE LOGGED"
    payload["outline"]["personas"][0]["unexpected_display_data"] = {
        "private": "PRIVATE PERSONA DATA MUST NOT BE LOGGED"
    }
    caplog.set_level(logging.WARNING, logger="src.admin.routes")

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post("/api/adventures/ai/draft", json=payload)

    assert response.status_code == 400
    assert response.get_json() == {
        "message": (
            "Please correct the approved project: "
            "outline.personas[0].unexpected_display_data: "
            "Extra inputs are not permitted."
        ),
        "errors": [{
            "path": "outline.personas[0].unexpected_display_data",
            "message": "Extra inputs are not permitted",
            "type": "extra_forbidden",
        }],
    }
    assert "outline.personas[0].unexpected_display_data" in caplog.text
    assert "extra_forbidden" in caplog.text
    assert "PRIVATE PREMISE" not in caplog.text
    assert "PRIVATE PERSONA" not in caplog.text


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


def full_project_payload(persona_id):
    outline = deepcopy(outline_payload()["outline"])
    outline["personas"].append({
        "proposal_key": "delivery-driver",
        "name_or_role": "Delivery driver",
        "narrative_role": "Provides the final clue",
        "description": "Busy but helpful",
        "reuse_candidate_ids": [],
    })
    outline["scenes"].append({
        "scene_key": "delivery-van",
        "title": "At the delivery van",
        "story_purpose": "Locate the cake",
        "learning_purpose": "Ask for clarification",
        "goal": "Confirm the delivery address",
        "persona_keys": ["delivery-driver"],
        "transition": "The correct address is found",
    })
    return {
        "brief": minimal_brief(),
        "outline": outline,
        "persona_resolutions": [
            {
                "proposal_key": "bakery-owner",
                "mode": "reuse",
                "persona_id": persona_id,
            },
            {"proposal_key": "delivery-driver", "mode": "create"},
        ],
    }


def generated_full_draft():
    return {
        "adventure": {
            "title": "The Missing Cake Order",
            "complexity": "moderate",
            "minutes": 20,
            "setting": "A bakery and delivery van in Porto",
            "description": "Trace a misplaced cake order.",
            "intro": "Your cake order cannot be found.",
            "objectives": "Ask about dates\nAsk for clarification",
            "story_outline": "Check the receipt\nFind the driver",
            "cliff_hanger": "The celebration can continue.",
        },
        "new_personas": [{
            "proposal_key": "delivery-driver",
            "first_name": "Rui",
            "last_name": "Costa",
            "nationality": "Portuguese",
            "description": "A busy but helpful delivery driver",
            "gender": "male",
            "age": 31,
            "role": "Delivery driver",
            "portrait_description": (
                "Wearing a delivery jacket beside the van's open side door, "
                "viewed from the customer's conversational perspective."
            ),
        }],
        "scenes": [
            {
                "scene_key": "bakery-counter",
                "persona_key": "bakery-owner",
                "title": "At the counter",
                "situation": "The order is missing.",
                "goal": "Find the receipt.",
                "steps": "Greet the learner.\nAsk for the collection date.",
                "location": "Porto bakery",
                "intro": "You approach the counter.",
                "learning_focus": "Dates and descriptions",
                "vocabulary": "bolo, encomenda, data",
                "grammar": "Polite questions",
                "must": "The receipt identifies a driver.",
                "must_not": "Do not find the cake yet.",
                "exit": "The driver is identified.",
                "ending": "The learner goes outside.",
            },
            {
                "scene_key": "delivery-van",
                "persona_key": "delivery-driver",
                "title": "At the delivery van",
                "situation": "The address was copied incorrectly.",
                "goal": "Confirm the correct address.",
                "steps": "Ask which address was used.\nAgree on a solution.",
                "location": "Outside the bakery",
                "intro": "The driver checks the paperwork.",
                "learning_focus": "Clarification and addresses",
                "vocabulary": "morada, rua, entrega",
                "grammar": "Question forms",
                "must": "Reveal the wrong address.",
                "must_not": "Do not blame the learner.",
                "exit": "A replacement is agreed.",
                "ending": "The celebration can continue.",
            },
        ],
        "assumptions": [],
    }


def refinement_api_payload(persona_id, *, scope=None):
    return {
        "project": full_project_payload(persona_id),
        "draft": generated_full_draft(),
        "scope": scope or {"type": "adventure"},
        "feedback": "Make the overview clearer and less rushed.",
    }


def outline_revision_api_payload(persona_id):
    project = full_project_payload(persona_id)
    project["outline"]["personas"][0]["reuse_candidate_ids"] = [persona_id]
    return {
        "project": project,
        "draft": generated_full_draft(),
        "feedback": "Use a separate employee for every bank visit.",
    }


def structurally_revised_outline(persona_id):
    outline = deepcopy(outline_revision_api_payload(persona_id)["project"]["outline"])
    outline["personas"].append({
        "proposal_key": "second-bank-employee",
        "name_or_role": "Second bank employee",
        "narrative_role": "Handles the enquiry at the second bank",
        "description": "A distinct employee who works only at the second bank",
        "reuse_candidate_ids": [],
    })
    outline["scenes"].append({
        "scene_key": "second-bank-visit",
        "title": "At the second bank",
        "story_purpose": "Compare a second account record",
        "learning_purpose": "Explain the problem to a new employee",
        "goal": "Obtain the second bank's account information",
        "persona_keys": ["second-bank-employee"],
        "transition": "The two records can now be compared",
    })
    return outline


def test_refinement_api_returns_proposal_without_writing(creator_api):
    from src.models import Adventure, Persona, db

    app, ids = creator_api
    proposed = deepcopy(generated_full_draft())
    proposed["adventure"]["description"] = (
        "Trace a missing order through two clear, connected clues."
    )
    gateway = StubGateway({
        "summary": "The overview now explains the investigation more clearly.",
        "adventure": proposed["adventure"],
    })
    app.extensions["ai_authoring_gateway"] = gateway

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            "/api/adventures/ai/draft/refine",
            json=refinement_api_payload(ids["persona"]),
        )

    assert response.status_code == 200
    assert response.get_json()["authoring_provenance"]["operation"] == (
        "apply_section_refinement"
    )
    assert response.get_json()["changes"] == [{
        "path": "adventure.description",
        "before": "Trace a misplaced cake order.",
        "after": "Trace a missing order through two clear, connected clues.",
    }]
    assert response.get_json()["proposed_draft"]["adventure"]["description"] == (
        "Trace a missing order through two clear, connected clues."
    )
    with app.app_context():
        assert db.session.query(Adventure).count() == 0
        assert db.session.query(Persona).count() == 1


def test_refinement_api_reports_invalid_scope(creator_api):
    app, ids = creator_api

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            "/api/adventures/ai/draft/refine",
            json=refinement_api_payload(
                ids["persona"],
                scope={"type": "scene", "key": "unknown-scene"},
            ),
        )

    assert response.status_code == 400
    assert "selected scene does not exist" in response.get_json()["message"]
    assert response.get_json()["errors"][0]["path"] == "request"


def test_refinement_api_rejects_invalid_current_draft_before_model_call(
    creator_api,
):
    app, ids = creator_api
    gateway = StubGateway({})
    app.extensions["ai_authoring_gateway"] = gateway
    payload = refinement_api_payload(ids["persona"])
    payload["draft"]["adventure"]["complexity"] = "complex"

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post("/api/adventures/ai/draft/refine", json=payload)

    assert response.status_code == 400
    assert "current draft is invalid" in response.get_json()["message"]
    assert gateway.payload == {}


def test_refinement_api_hides_invalid_model_proposal(creator_api):
    app, ids = creator_api
    app.extensions["ai_authoring_gateway"] = StubGateway({
        "summary": "Returned the wrong section.",
        "scene": generated_full_draft()["scenes"][0],
    })

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            "/api/adventures/ai/draft/refine",
            json=refinement_api_payload(ids["persona"]),
        )

    assert response.status_code == 502
    assert response.get_json() == {
        "message": "The AI could not produce a valid refinement.",
        "reason": "The AI response did not contain a valid revised adventure section",
    }


def test_outline_revision_api_returns_proposal_without_writing(creator_api):
    from src.models import Adventure, Persona, db

    app, ids = creator_api
    app.extensions["ai_authoring_gateway"] = StubGateway({
        "summary": "A second bank now has its own employee.",
        "outline": structurally_revised_outline(ids["persona"]),
    })

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            "/api/adventures/ai/outline/refine",
            json=outline_revision_api_payload(ids["persona"]),
        )

    assert response.status_code == 200
    result = response.get_json()
    assert result["authoring_provenance"]["operation"] == (
        "apply_structural_refinement"
    )
    assert result["proposed_outline"]["scenes"][-1]["scene_key"] == (
        "second-bank-visit"
    )
    assert any(
        change["path"] == "personas.second-bank-employee"
        for change in result["changes"]
    )
    assert result["persona_reuse_suggestions"]["bakery-owner"] == [{
        "persona_id": ids["persona"],
        "display_name": "Sofia Silva",
        "role": "Bakery owner",
        "status": "published",
    }]
    with app.app_context():
        assert db.session.query(Adventure).count() == 0
        assert db.session.query(Persona).count() == 1


def test_outline_revision_api_returns_safe_invalid_proposal_reason(creator_api):
    app, ids = creator_api
    app.extensions["ai_authoring_gateway"] = StubGateway({
        "summary": "Nothing changed.",
        "outline": outline_revision_api_payload(ids["persona"])["project"]["outline"],
    })

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            "/api/adventures/ai/outline/refine",
            json=outline_revision_api_payload(ids["persona"]),
        )

    assert response.status_code == 502
    assert response.get_json() == {
        "message": "The AI could not produce a valid structural revision.",
        "reason": "The structural refinement did not change the outline",
    }


def test_full_draft_api_generates_preview_without_writing(creator_api):
    from src.models import Adventure, Persona, db

    app, ids = creator_api
    gateway = StubGateway(generated_full_draft())
    app.extensions["ai_authoring_gateway"] = gateway

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            "/api/adventures/ai/draft",
            json=full_project_payload(ids["persona"]),
        )

    assert response.status_code == 200
    assert response.get_json()["adventure"]["minutes"] == 20
    assert response.get_json()["authoring_provenance"]["operation"] == (
        "generate_draft"
    )
    assert gateway.payload["reused_personas"][0]["persona_id"] == ids["persona"]
    with app.app_context():
        assert db.session.query(Adventure).count() == 0
        assert db.session.query(Persona).count() == 1


def test_full_draft_save_is_atomic_and_redirects_to_editor(creator_api):
    from src.models import Adventure, AuthoringRevision, Persona, Scene, db

    app, ids = creator_api
    request_payload = {
        "project": full_project_payload(ids["persona"]),
        "draft": generated_full_draft(),
    }

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            "/api/adventures/ai/draft/save", json=request_payload
        )

    assert response.status_code == 201, response.get_json()
    result = response.get_json()
    assert result["redirect_url"] == f'/admin/adventures/{result["adventure_id"]}/edit'
    assert result["reused_personas"] == {"bakery-owner": ids["persona"]}
    with app.app_context():
        adventure = db.session.get(Adventure, result["adventure_id"])
        created = db.session.get(
            Persona, result["created_personas"]["delivery-driver"]
        )
        scenes = db.session.execute(
            db.select(Scene).order_by(Scene.scene_order_nr)
        ).scalars().all()
        assert adventure.status == "draft"
        assert adventure.minutes == 20
        assert created.status == "draft"
        assert created.target_locale == "pt-PT"
        assert created.portrait_description.startswith("Wearing a delivery jacket")
        assert [scene.persona_id for scene in scenes] == [
            ids["persona"], created.persona_id
        ]
        revisions = db.session.execute(
            db.select(AuthoringRevision).order_by(
                AuthoringRevision.revision_number
            )
        ).scalars().all()
        assert len(revisions) == 1
        assert revisions[0].adventure_id == adventure.adventure_id
        assert revisions[0].operation == "legacy_save"
        assert revisions[0].administrator_id == ids["admin"]
        assert revisions[0].provenance_available is False


def test_full_draft_save_validates_and_persists_signed_revision_history(
    creator_api,
):
    from src.adventures.ai_creator import FullDraftProject
    from src.adventures.authoring_history import canonical_fingerprint
    from src.models import AuthoringRevision, db

    app, ids = creator_api
    project = FullDraftProject.model_validate(
        full_project_payload(ids["persona"])
    ).model_dump(mode="json")
    app.extensions["ai_authoring_gateway"] = StubGateway(
        generated_full_draft()
    )
    with app.test_client() as client:
        log_in(client, ids["admin"])
        generated = client.post("/api/adventures/ai/draft", json=project)
        generated_payload = generated.get_json()
        provenance = generated_payload.pop("authoring_provenance")
        snapshot = {
            "project": project,
            "draft": generated_payload,
            "accepted_result": generated_payload,
        }
        revision_history = {
            "version": 1,
            "workflow": "creator",
            "current_revision": 1,
            "revisions": [{
                "revision_number": 1,
                "workflow": "creator",
                "stage": "draft",
                "operation": "generate_draft",
                "snapshot": snapshot,
                "summary": "Generated the complete draft.",
                "changed_fields": ["draft"],
                "administrator_feedback": None,
                "created_at": provenance["issued_at"],
                "parent_revision": None,
                "restored_revision": None,
                "content_fingerprint": canonical_fingerprint(snapshot),
                "provenance": provenance,
            }],
        }
        response = client.post("/api/adventures/ai/draft/save", json={
            "project": project,
            "draft": generated_payload,
            "revision_history": revision_history,
        })

    assert response.status_code == 201, response.get_json()
    with app.app_context():
        revision = db.session.execute(
            db.select(AuthoringRevision)
        ).scalar_one()
        assert revision.model_name == "gpt-4.1-mini"
        assert revision.prompt_identifier == "creator.full-draft.v1"
        assert revision.provenance_available is True
        assert revision.result_fingerprint == provenance["result_fingerprint"]


def test_full_draft_save_rejects_draft_changed_after_selected_revision(
    creator_api,
):
    from src.adventures.authoring_history import canonical_fingerprint
    from src.models import Adventure, AuthoringRevision, db

    app, ids = creator_api
    project = full_project_payload(ids["persona"])
    draft = generated_full_draft()
    snapshot = {"project": project, "draft": draft}
    history = {
        "version": 1,
        "workflow": "creator",
        "current_revision": 1,
        "revisions": [{
            "revision_number": 1,
            "workflow": "creator",
            "stage": "saved",
            "operation": "legacy_save",
            "snapshot": snapshot,
            "summary": "Legacy revision",
            "changed_fields": ["draft"],
            "created_at": "2026-12-27T12:00:00Z",
            "parent_revision": None,
            "restored_revision": None,
            "content_fingerprint": canonical_fingerprint(snapshot),
            "provenance": None,
        }],
    }
    changed = deepcopy(draft)
    changed["adventure"]["title"] = "Changed after revision"

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post("/api/adventures/ai/draft/save", json={
            "project": project,
            "draft": changed,
            "revision_history": history,
        })

    assert response.status_code == 400
    assert "selected revision" in response.get_json()["message"]
    with app.app_context():
        assert db.session.query(Adventure).count() == 0
        assert db.session.query(AuthoringRevision).count() == 0


def test_authoring_revision_read_api_is_admin_only_and_separates_summary_detail(
    creator_api,
):
    from src.models import Adventure, db

    app, ids = creator_api
    with app.app_context():
        without_history = Adventure(
            title="Manually authored draft",
            complexity="simple",
            minutes=10,
        )
        db.session.add(without_history)
        db.session.commit()
        without_history_id = without_history.adventure_id
    with app.test_client() as client:
        log_in(client, ids["admin"])
        saved = client.post("/api/adventures/ai/draft/save", json={
            "project": full_project_payload(ids["persona"]),
            "draft": generated_full_draft(),
        }).get_json()
        summaries = client.get(
            f"/api/adventures/{saved['adventure_id']}/authoring-revisions"
        )
        detail = client.get(
            f"/api/adventures/{saved['adventure_id']}/authoring-revisions/1"
        )
        empty_history = client.get(
            f"/api/adventures/{without_history_id}/authoring-revisions"
        )
    with app.test_client() as client:
        log_in(client, ids["learner"])
        forbidden = client.get(
            f"/api/adventures/{saved['adventure_id']}/authoring-revisions"
        )

    assert summaries.status_code == 200
    assert summaries.get_json() == [{
        "revision_number": 1,
        "workflow": "creator",
        "stage": "saved",
        "operation": "legacy_save",
        "summary": "Saved by a client without revision provenance.",
        "changed_fields": ["project", "draft"],
        "administrator_feedback": None,
        "created_at": summaries.get_json()[0]["created_at"],
        "parent_revision": None,
        "restored_revision": None,
        "content_fingerprint": summaries.get_json()[0]["content_fingerprint"],
        "provenance_available": False,
        "administrator_id": ids["admin"],
    }]
    assert "snapshot" not in summaries.get_json()[0]
    assert summaries.get_json()[0]["created_at"].endswith("Z")
    assert detail.status_code == 200
    assert detail.get_json()["snapshot"]["draft"]["adventure"]["title"] == (
        "The Missing Cake Order"
    )
    assert detail.get_json()["comparison"] == {
        "previous_revision": None,
        "changed_fields": ["project", "draft"],
    }
    assert "provenance_receipt" not in detail.get_json()
    assert empty_history.status_code == 200
    assert empty_history.get_json() == []
    assert forbidden.status_code == 403


def test_deleting_unpublished_adventure_deletes_authoring_revisions(creator_api):
    from src.data_manager import DataManager as dm
    from src.models import AuthoringRevision, db

    app, ids = creator_api
    with app.test_client() as client:
        log_in(client, ids["admin"])
        saved = client.post("/api/adventures/ai/draft/save", json={
            "project": full_project_payload(ids["persona"]),
            "draft": generated_full_draft(),
        }).get_json()
    with app.app_context():
        assert db.session.query(AuthoringRevision).count() == 1
        assert dm.delete_adventure(saved["adventure_id"]) is not None
        assert db.session.query(AuthoringRevision).count() == 0


def test_deleting_administrator_keeps_history_and_nulls_actor(creator_api):
    from src.data_manager import DataManager as dm
    from src.models import AuthoringRevision, db

    app, ids = creator_api
    with app.test_client() as client:
        log_in(client, ids["admin"])
        client.post("/api/adventures/ai/draft/save", json={
            "project": full_project_payload(ids["persona"]),
            "draft": generated_full_draft(),
        })
    with app.app_context():
        deleted, _message = dm.delete_student(ids["admin"])
        assert deleted is not None
        revision = db.session.execute(db.select(AuthoringRevision)).scalar_one()
        assert revision.administrator_id is None


def test_full_draft_save_rejects_new_persona_name_collision(creator_api):
    from src.models import Adventure, Persona, db

    app, ids = creator_api
    draft = generated_full_draft()
    draft["new_personas"][0].update(
        first_name="Sofia",
        last_name="Silva",
    )

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            "/api/adventures/ai/draft/save",
            json={
                "project": full_project_payload(ids["persona"]),
                "draft": draft,
            },
        )

    assert response.status_code == 400
    assert "persona name already exists" in response.get_json()["message"]
    with app.app_context():
        assert db.session.query(Adventure).count() == 0
        assert db.session.query(Persona).count() == 1


def test_full_draft_save_rolls_back_persona_when_scene_storage_fails(
    creator_api, monkeypatch
):
    from src.adventures.data_manager import AdventureDataManager
    from src.models import Adventure, AuthoringRevision, Persona, db

    app, ids = creator_api
    monkeypatch.setattr(
        AdventureDataManager,
        "_apply_scene_data",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("failure")),
    )
    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            "/api/adventures/ai/draft/save",
            json={
                "project": full_project_payload(ids["persona"]),
                "draft": generated_full_draft(),
            },
        )

    assert response.status_code == 500
    with app.app_context():
        assert db.session.query(Adventure).count() == 0
        assert db.session.query(Persona).count() == 1
        assert db.session.query(AuthoringRevision).count() == 0


def test_full_draft_save_rechecks_reused_persona_before_writing(creator_api):
    from src.models import Adventure, Persona, db

    app, ids = creator_api
    with app.app_context():
        reused = db.session.get(Persona, ids["persona"])
        reused.status = "retired"
        db.session.commit()

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            "/api/adventures/ai/draft/save",
            json={
                "project": full_project_payload(ids["persona"]),
                "draft": generated_full_draft(),
            },
        )

    assert response.status_code == 409
    with app.app_context():
        assert db.session.query(Adventure).count() == 0
        assert db.session.query(Persona).count() == 1


@pytest.mark.parametrize(
    "endpoint",
    ["draft", "draft/save", "draft/refine", "outline/refine"],
)
def test_full_draft_apis_are_admin_only(creator_api, endpoint):
    app, ids = creator_api
    with app.test_client() as client:
        log_in(client, ids["learner"])
        response = client.post(f"/api/adventures/ai/{endpoint}", json={})
    assert response.status_code == 403


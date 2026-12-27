from __future__ import annotations

import json
from copy import deepcopy
from uuid import UUID, uuid4

import pytest
from flask import Flask, g
from pydantic import ValidationError
from werkzeug.security import generate_password_hash

from src.adventures import ai_localizer
from src.adventures.ai_localizer import LocalizationBrief
from src.data_manager import DataManager as dm
from src.models import (
    Adventure,
    AuthoringRevision,
    Persona,
    Scene,
    Student,
    db,
    login_manager,
)


SOURCE_PERSONA_ONE = "10000000-0000-4000-8000-000000000001"
SOURCE_PERSONA_TWO = "10000000-0000-4000-8000-000000000002"


@pytest.fixture
def localization_database():
    from src.admin import routes as admin_routes

    app = Flask(__name__, template_folder="../../templates")
    app.config.update(
        SECRET_KEY="test-secret",
        SQLALCHEMY_DATABASE_URI="sqlite://",
        TESTING=True,
        SESSION_PROTECTION=None,
    )
    db.init_app(app)
    login_manager.init_app(app)
    app.register_blueprint(admin_routes.admin)

    with app.app_context():
        db.create_all()
        administrator = Student(
            first_name="Localization",
            last_name="Admin",
            email="localizer-admin@example.com",
            password_hash=generate_password_hash("admin-password"),
            is_admin=True,
            is_active=True,
        )
        learner = Student(
            first_name="Localization",
            last_name="Learner",
            email="localizer-learner@example.com",
            password_hash=generate_password_hash("learner-password"),
            is_admin=False,
            is_active=True,
        )
        owner = Persona(
            content_id=UUID(SOURCE_PERSONA_ONE),
            slug="padaria-owner",
            target_locale="pt-PT",
            status="published",
            first_name="Sofia",
            last_name="Silva",
            nationality="Portuguese",
            description="Runs the neighborhood bakery.",
            gender="female",
            age=46,
            role="Bakery owner",
            portrait_description="Flour-dusted apron.",
            image_url="/static/images/personas/source-owner.jpg",
        )
        driver = Persona(
            content_id=UUID(SOURCE_PERSONA_TWO),
            slug="delivery-driver",
            target_locale="pt-PT",
            status="retired",
            first_name="Tiago",
            last_name="Costa",
            nationality="Portuguese",
            description="Delivered the order to the wrong address.",
            gender="male",
            age=31,
            role="Delivery driver",
            portrait_description="Reflective cycling jacket.",
            image_url="/static/images/personas/source-driver.jpg",
        )
        reusable = Persona(
            slug="italian-shopkeeper",
            target_locale="it-IT",
            status="published",
            first_name="Giulia",
            last_name="Rossi",
            nationality="Italian",
            description="Runs a family food shop.",
            gender="female",
            age=44,
            role="Shopkeeper",
            portrait_description="A green work apron.",
            image_url="/static/images/personas/reusable.jpg",
        )
        retired_target = Persona(
            slug="retired-italian-courier",
            target_locale="it-IT",
            status="retired",
            first_name="Luca",
            last_name="Bianchi",
            nationality="Italian",
            description="A former courier.",
            gender="male",
            age=40,
            role="Courier",
            portrait_description="",
            image_url="/static/images/personas/retired.jpg",
        )
        db.session.add_all([
            administrator,
            learner,
            owner,
            driver,
            reusable,
            retired_target,
        ])
        db.session.flush()

        source = Adventure(
            slug="missing-cake-order",
            target_locale="pt-PT",
            authoring_locale="en-GB",
            status="published",
            title="The Missing Cake Order",
            creator="admin@example.com",
            complexity="moderate",
            minutes=20,
            setting="Porto",
            description="Find a celebration order.",
            intro="A family is waiting for its cake.",
            objectives="Ask for information and confirm details.",
            story_outline="Follow two clues to recover the order.",
            cliff_hanger="The driver remembers a different address.",
            image_url="/static/images/adventures/source-poster.jpg",
        )
        db.session.add(source)
        db.session.flush()
        db.session.add_all([
            Scene(
                adventure_id=source.adventure_id,
                persona_id=owner.persona_id,
                scene_order_nr=1,
                scene_key="ask-at-bakery",
                title="Ask at the bakery",
                situation="The order has left the bakery.",
                goal="Learn who collected it.",
                steps="Greet the owner; explain; ask for the dispatch details.",
                location="Bakery",
                intro="The owner is checking receipts.",
                learning_focus="Polite information questions",
                vocabulary="order; receipt; address",
                grammar="Past simple questions",
                must="The owner names the driver and route.",
                must_not="Do not reveal the final address.",
                exit="The learner can identify the driver.",
                ending="The learner heads toward the route.",
            ),
            Scene(
                adventure_id=source.adventure_id,
                persona_id=driver.persona_id,
                scene_order_nr=2,
                scene_key="find-driver",
                title="Find the driver",
                situation="The driver is unloading nearby.",
                goal="Correct the delivery.",
                steps="Confirm the order; compare addresses; agree on a solution.",
                location="Market street",
                intro="The driver pauses beside the delivery bicycle.",
                learning_focus="Confirming and correcting details",
                vocabulary="delivery; mistake; correct",
                grammar="Contrast and confirmation questions",
                must="The mistaken house number is explained.",
                must_not="Do not blame the driver aggressively.",
                exit="The driver agrees to redirect the order.",
                ending="The cake reaches the waiting family.",
            ),
        ])
        db.session.commit()
        ids = {
            "admin": administrator.student_id,
            "learner": learner.student_id,
            "source": source.adventure_id,
            "source_content_id": str(source.content_id),
            "source_family_id": source.family_id,
            "reusable": reusable.persona_id,
            "retired_target": retired_target.persona_id,
        }

        yield app, ids

        db.session.remove()
        db.drop_all()


def log_in(client, student_id):
    with client.session_transaction() as flask_session:
        flask_session["_user_id"] = str(student_id)
        flask_session["_fresh"] = True


def test_localization_brief_is_strict_and_defaults_authoring_locale():
    brief = LocalizationBrief.model_validate({
        "target_locale": "it-IT",
        "destination": "Bologna",
        "must_preserve": "Keep the mistaken delivery central to the mystery.",
        "adaptation_direction": "Use a neighborhood food market.",
        "prohibited_content": "No alcohol.",
    })

    assert brief.authoring_locale == "en-GB"
    assert brief.target_locale == "it-IT"
    assert brief.destination == "Bologna"

    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        LocalizationBrief.model_validate({
            "target_locale": "it-IT",
            "learner_level": "B1",
        })


def localization_plan_payload():
    return {
        "preserved_elements": [
            "The learner must recover a misdirected celebration order."
        ],
        "cultural_adaptations": [{
            "source_element": "A neighborhood bakery",
            "localized_element": "A family-run pasticceria near a market",
            "rationale": "This keeps the service encounter credible in Bologna.",
        }],
        "persona_mappings": [
            {
                "target_persona_key": "pasticceria-owner",
                "source_persona_content_id": SOURCE_PERSONA_ONE,
                "adaptation_rationale": "Preserve the shopkeeper's clue-giving role.",
            },
            {
                "target_persona_key": "courier",
                "source_persona_content_id": SOURCE_PERSONA_TWO,
                "adaptation_rationale": "Preserve responsibility for the delivery mix-up.",
            },
        ],
        "scene_mappings": [
            {
                "target_scene_key": "ask-at-pasticceria",
                "source_scene_keys": ["ask-at-bakery"],
                "adaptation_rationale": "Localize the first information-gathering scene.",
            },
            {
                "target_scene_key": "find-courier",
                "source_scene_keys": ["find-driver"],
                "adaptation_rationale": "Preserve the causal resolution.",
            },
        ],
        "assumptions": ["The market is open during the scene."],
        "proposed_outline": {
            "title": "The Missing Torta Order",
            "summary": "Trace a celebration order through a Bologna market.",
            "objectives": ["Ask for information and confirm an address."],
            "setting": "Bologna",
            "tone": "Warm mystery",
            "complexity": "moderate",
            "complexity_rationale": "Two causally linked conversations remain necessary.",
            "estimated_minutes": 20,
            "personas": [
                {
                    "proposal_key": "pasticceria-owner",
                    "name_or_role": "Pasticceria owner",
                    "narrative_role": "Provides the dispatch clue.",
                    "description": "A practical neighborhood shopkeeper.",
                    "reuse_candidate_ids": [7],
                },
                {
                    "proposal_key": "courier",
                    "name_or_role": "Courier",
                    "narrative_role": "Explains and resolves the delivery mix-up.",
                    "description": "A busy local bicycle courier.",
                    "reuse_candidate_ids": [],
                },
            ],
            "scenes": [
                {
                    "scene_key": "ask-at-pasticceria",
                    "title": "Ask at the pasticceria",
                    "story_purpose": "Discover where the order went.",
                    "learning_purpose": "Ask polite questions.",
                    "goal": "Obtain the courier's route.",
                    "persona_keys": ["pasticceria-owner"],
                    "transition": "The owner points toward the market.",
                },
                {
                    "scene_key": "find-courier",
                    "title": "Find the courier",
                    "story_purpose": "Resolve the mistaken delivery.",
                    "learning_purpose": "Confirm details and negotiate a solution.",
                    "goal": "Arrange delivery to the correct address.",
                    "persona_keys": ["courier"],
                    "transition": "",
                },
            ],
            "ending": "The celebration order reaches the correct family.",
            "assumptions": [],
        },
    }


@pytest.mark.parametrize(
    "mutation,expected_message",
    [
        (
            lambda payload: payload["persona_mappings"].pop(),
            "exactly one mapping per proposed persona",
        ),
        (
            lambda payload: payload["scene_mappings"].pop(),
            "exactly one mapping per proposed scene",
        ),
        (
            lambda payload: payload["persona_mappings"][1].update(
                source_persona_content_id=SOURCE_PERSONA_ONE
            ),
            "source persona can be mapped only once",
        ),
    ],
)
def test_localization_plan_rejects_incomplete_or_duplicate_target_mappings(
    mutation,
    expected_message,
):
    payload = localization_plan_payload()
    mutation(payload)

    with pytest.raises(ValidationError, match=expected_message):
        ai_localizer.LocalizationPlan.model_validate(payload)


def test_localization_project_accepts_no_decisions_or_a_complete_decision_set():
    payload = {
        "brief": {"target_locale": "it-IT"},
        "plan": localization_plan_payload(),
        "persona_resolutions": [],
    }
    undecided = ai_localizer.LocalizationProject.model_validate(payload)
    assert undecided.persona_resolutions == []

    payload["persona_resolutions"] = [{
        "proposal_key": "pasticceria-owner",
        "mode": "reuse",
        "persona_id": 7,
    }]
    with pytest.raises(ValidationError, match="empty or contain exactly one"):
        ai_localizer.LocalizationProject.model_validate(payload)

    payload["persona_resolutions"].append({
        "proposal_key": "courier",
        "mode": "create",
        "persona_id": None,
    })
    decided = ai_localizer.LocalizationProject.model_validate(payload)
    assert {item.proposal_key for item in decided.persona_resolutions} == {
        "pasticceria-owner",
        "courier",
    }


def test_preparation_builds_ordered_sanitized_snapshot_and_safe_candidates(
    localization_database,
):
    _app, ids = localization_database
    before = (
        db.session.query(Adventure).count(),
        db.session.query(Persona).count(),
        db.session.query(Scene).count(),
        db.session.query(AuthoringRevision).count(),
    )

    context = ai_localizer.LocalizationPreparationService.prepare(
        source_id=ids["source"],
        expected_content_id=ids["source_content_id"],
        brief=LocalizationBrief(target_locale="it-IT"),
    )

    assert context.source.title == "The Missing Cake Order"
    assert context.source.complexity == "moderate"
    assert [scene.scene_key for scene in context.source.scenes] == [
        "ask-at-bakery",
        "find-driver",
    ]
    assert [persona.first_name for persona in context.source.personas] == [
        "Sofia",
        "Tiago",
    ]
    assert [candidate.persona_id for candidate in context.reuse_candidates] == [
        ids["reusable"]
    ]
    assert context.reuse_candidates[0].description == (
        "Runs a family food shop."
    )
    assert context.reuse_candidates[0].nationality == "Italian"

    serialized = json.dumps(context.model_dump(mode="json"))
    for forbidden in (
        "image_url",
        "poster",
        "student_id",
        "CEFR",
        "progress",
        "evaluation",
    ):
        assert forbidden not in serialized
    assert "persona_id" not in json.dumps(
        context.source.model_dump(mode="json")
    )
    assert "Do not reveal the final address." in serialized
    assert before == (
        db.session.query(Adventure).count(),
        db.session.query(Persona).count(),
        db.session.query(Scene).count(),
        db.session.query(AuthoringRevision).count(),
    )


@pytest.mark.parametrize(
    "source_status,content_id,target_locale,expected_code",
    [
        ("published", str(uuid4()), "it-IT", "source_content_mismatch"),
        ("draft", "exact", "it-IT", "source_not_published"),
        ("published", "exact", "pt-PT", "same_target_locale"),
    ],
)
def test_preparation_rejects_stale_unpublished_or_same_locale_sources(
    localization_database,
    source_status,
    content_id,
    target_locale,
    expected_code,
):
    _app, ids = localization_database
    source = db.session.get(Adventure, ids["source"])
    source.status = source_status
    db.session.commit()

    expected_content_id = (
        ids["source_content_id"] if content_id == "exact" else content_id
    )
    with pytest.raises(ai_localizer.LocalizationPreparationError) as caught:
        ai_localizer.LocalizationPreparationService.prepare(
            source_id=ids["source"],
            expected_content_id=expected_content_id,
            brief=LocalizationBrief(target_locale=target_locale),
        )

    assert caught.value.code == expected_code


def test_preparation_rejects_missing_or_incomplete_sources(
    localization_database,
):
    _app, ids = localization_database
    with pytest.raises(ai_localizer.LocalizationPreparationError) as missing:
        ai_localizer.LocalizationPreparationService.prepare(
            source_id=999,
            expected_content_id=ids["source_content_id"],
            brief=LocalizationBrief(target_locale="it-IT"),
        )
    assert missing.value.code == "source_not_found"
    assert missing.value.status_code == 404

    db.session.query(Scene).filter_by(adventure_id=ids["source"]).delete()
    db.session.commit()
    with pytest.raises(ai_localizer.LocalizationPreparationError) as incomplete:
        ai_localizer.LocalizationPreparationService.prepare(
            source_id=ids["source"],
            expected_content_id=ids["source_content_id"],
            brief=LocalizationBrief(target_locale="it-IT"),
        )
    assert incomplete.value.code == "source_incomplete"
    assert incomplete.value.status_code == 409


def test_preparation_rejects_non_contiguous_source_scene_order(
    localization_database,
):
    _app, ids = localization_database
    second_scene = db.session.execute(
        db.select(Scene).where(
            Scene.adventure_id == ids["source"],
            Scene.scene_order_nr == 2,
        )
    ).scalar_one()
    second_scene.scene_order_nr = 3
    db.session.commit()

    with pytest.raises(ai_localizer.LocalizationPreparationError) as caught:
        ai_localizer.LocalizationPreparationService.prepare(
            source_id=ids["source"],
            expected_content_id=ids["source_content_id"],
            brief=LocalizationBrief(target_locale="it-IT"),
        )

    assert caught.value.code == "source_incomplete"


@pytest.mark.parametrize("status", ["draft", "review", "published", "retired"])
def test_every_target_variant_lifecycle_blocks_preparation(
    localization_database,
    status,
):
    _app, ids = localization_database
    existing = Adventure(
        family_id=ids["source_family_id"],
        slug="missing-torta-order",
        target_locale="it-IT",
        authoring_locale="en-GB",
        status=status,
        title="The Missing Torta Order",
        creator="admin@example.com",
        complexity="moderate",
        minutes=20,
    )
    db.session.add(existing)
    db.session.commit()

    with pytest.raises(ai_localizer.LocalizationPreparationError) as caught:
        ai_localizer.LocalizationPreparationService.prepare(
            source_id=ids["source"],
            expected_content_id=ids["source_content_id"],
            brief=LocalizationBrief(target_locale="it-IT"),
        )

    assert caught.value.status_code == 409
    assert caught.value.payload() == {
        "code": "target_variant_exists",
        "message": (
            "This adventure already has an Italian edition. "
            "Modify or remove that edition instead."
        ),
        "existing_adventure_id": existing.adventure_id,
        "redirect_url": f"/admin/adventures/{existing.adventure_id}/edit",
    }


def test_conflict_response_selects_newest_target_version(localization_database):
    _app, ids = localization_database
    old = Adventure(
        family_id=ids["source_family_id"],
        slug="missing-torta-order",
        target_locale="it-IT",
        authoring_locale="en-GB",
        version=1,
        status="retired",
        title="Old Missing Torta Order",
        complexity="moderate",
        minutes=20,
    )
    newest = Adventure(
        family_id=ids["source_family_id"],
        slug="missing-torta-order",
        target_locale="it-IT",
        authoring_locale="en-GB",
        version=2,
        status="draft",
        title="Current Missing Torta Order",
        complexity="moderate",
        minutes=20,
    )
    db.session.add_all([old, newest])
    db.session.commit()

    with pytest.raises(ai_localizer.LocalizationPreparationError) as caught:
        ai_localizer.LocalizationPreparationService.prepare(
            source_id=ids["source"],
            expected_content_id=ids["source_content_id"],
            brief=LocalizationBrief(target_locale="it-IT"),
        )

    assert caught.value.existing_adventure_id == newest.adventure_id


def test_conflict_message_uses_the_language_appropriate_indefinite_article(
    localization_database,
):
    _app, ids = localization_database
    existing = Adventure(
        family_id=ids["source_family_id"],
        slug="missing-kuchen-order",
        target_locale="de-DE",
        authoring_locale="en-GB",
        status="draft",
        title="The Missing Kuchen Order",
        complexity="moderate",
        minutes=20,
    )
    db.session.add(existing)
    db.session.commit()

    with pytest.raises(ai_localizer.LocalizationPreparationError) as caught:
        ai_localizer.LocalizationPreparationService.prepare(
            source_id=ids["source"],
            expected_content_id=ids["source_content_id"],
            brief=LocalizationBrief(target_locale="de-DE"),
        )

    assert str(caught.value).startswith(
        "This adventure already has a German edition."
    )


def test_plan_validation_accepts_complete_source_mapping_and_trusted_reuse(
    localization_database,
):
    _app, ids = localization_database
    context = ai_localizer.LocalizationPreparationService.prepare(
        source_id=ids["source"],
        expected_content_id=ids["source_content_id"],
        brief=LocalizationBrief(target_locale="it-IT"),
    )
    payload = localization_plan_payload()
    payload["proposed_outline"]["personas"][0]["reuse_candidate_ids"] = [
        ids["reusable"]
    ]
    plan = ai_localizer.LocalizationPlan.model_validate(payload)

    ai_localizer.LocalizationPreparationService.validate_plan(plan, context)


@pytest.mark.parametrize(
    "mutation,expected_message",
    [
        (
            lambda payload: payload["proposed_outline"].update(
                complexity="complex"
            ),
            "complexity",
        ),
        (
            lambda payload: payload["persona_mappings"][1].update(
                source_persona_content_id=None
            ),
            "every source persona",
        ),
        (
            lambda payload: payload["scene_mappings"][1].update(
                source_scene_keys=["invented-scene"]
            ),
            "unknown source scene",
        ),
        (
            lambda payload: payload["scene_mappings"][1].update(
                source_scene_keys=["ask-at-bakery"]
            ),
            "every source scene",
        ),
        (
            lambda payload: payload["proposed_outline"]["personas"][0].update(
                reuse_candidate_ids=[999]
            ),
            "untrusted persona reuse candidate",
        ),
    ],
)
def test_plan_validation_rejects_source_or_catalog_invariant_changes(
    localization_database,
    mutation,
    expected_message,
):
    _app, ids = localization_database
    context = ai_localizer.LocalizationPreparationService.prepare(
        source_id=ids["source"],
        expected_content_id=ids["source_content_id"],
        brief=LocalizationBrief(target_locale="it-IT"),
    )
    payload = localization_plan_payload()
    payload["proposed_outline"]["personas"][0]["reuse_candidate_ids"] = [
        ids["reusable"]
    ]
    mutation(payload)
    plan = ai_localizer.LocalizationPlan.model_validate(payload)

    with pytest.raises(ai_localizer.LocalizationPlanError, match=expected_message):
        ai_localizer.LocalizationPreparationService.validate_plan(plan, context)


class LocalizationStubGateway:
    def __init__(self, result):
        self.result = result
        self.payload = None
        self.payloads = []
        self.output_schema = None
        self.system_prompt = None
        self.calls = 0

    def generate(self, *, system_prompt, payload, output_schema):
        self.calls += 1
        self.system_prompt = system_prompt
        self.payload = payload
        self.payloads.append(payload)
        self.output_schema = output_schema
        if isinstance(self.result, list):
            return deepcopy(self.result[self.calls - 1])
        return deepcopy(self.result)


def assert_localization_language_contract(system_prompt):
    normalized_prompt = " ".join(system_prompt.split())
    required_instructions = (
        "LANGUAGE CONTRACT (mandatory)",
        "brief.authoring_locale",
        "adventure title, setting, description, introduction, objectives",
        "persona nationality, description, gender, role, and portrait description",
        "scene title, situation, goal, steps, location, introduction",
        "every textual proposed_outline field",
        "brief.target_locale",
        "vocabulary entries",
        "exact dialogue or example utterances",
        "Do not copy the language used by the source or approved plan",
        "Before returning, check every output field",
    )
    for instruction in required_instructions:
        assert instruction in normalized_prompt


def localization_project_payload(*, plan=None, persona_resolutions=None):
    return {
        "brief": {
            "target_locale": "it-IT",
            "authoring_locale": "en-GB",
            "destination": "Bologna",
            "must_preserve": "Keep the mistaken delivery central.",
            "adaptation_direction": "Use a neighborhood food market.",
            "prohibited_content": "No alcohol.",
        },
        "plan": plan,
        "persona_resolutions": persona_resolutions or [],
    }


def test_localization_generation_request_rejects_plan_decisions_and_extra_data():
    base = {
        "source_content_id": str(uuid4()),
        "project": localization_project_payload(),
    }
    request_model = ai_localizer.LocalizationOutlineRequest.model_validate(base)
    assert request_model.project.plan is None

    with pytest.raises(ValidationError, match="plan must be empty"):
        ai_localizer.LocalizationOutlineRequest.model_validate({
            **base,
            "project": localization_project_payload(
                plan=localization_plan_payload()
            ),
        })

    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        ai_localizer.LocalizationOutlineRequest.model_validate({
            **base,
            "source_snapshot": {"title": "Browser supplied"},
        })


def localization_persona_resolutions(reused_persona_id=7):
    return [
        {
            "proposal_key": "pasticceria-owner",
            "mode": "reuse",
            "persona_id": reused_persona_id,
        },
        {
            "proposal_key": "courier",
            "mode": "create",
        },
    ]


def test_localization_draft_request_requires_plan_and_complete_persona_decisions():
    payload = {
        "source_content_id": str(uuid4()),
        "project": localization_project_payload(
            plan=localization_plan_payload(),
            persona_resolutions=localization_persona_resolutions(),
        ),
    }

    request_model = ai_localizer.LocalizationDraftRequest.model_validate(
        payload
    )
    assert request_model.project.plan is not None
    assert len(request_model.project.persona_resolutions) == 2

    payload["project"] = localization_project_payload()
    with pytest.raises(ValidationError, match="plan is required"):
        ai_localizer.LocalizationDraftRequest.model_validate(payload)

    payload["project"] = localization_project_payload(
        plan=localization_plan_payload(),
        persona_resolutions=localization_persona_resolutions()[:1],
    )
    with pytest.raises(ValidationError, match="exactly one decision"):
        ai_localizer.LocalizationDraftRequest.model_validate(payload)


def localization_draft_refinement_request_payload(
    ids,
    *,
    scope=None,
    feedback="Make the selected section more vivid.",
    reused_persona_id=None,
):
    payload = localization_draft_request_payload(
        ids,
        reused_persona_id=reused_persona_id,
    )
    return {
        **payload,
        "draft": localization_full_draft_payload(),
        "scope": scope or {
            "type": "scene",
            "key": "find-courier",
        },
        "feedback": feedback,
    }


def test_localization_draft_refinement_request_accepts_existing_scene(
    localization_database,
):
    _app, ids = localization_database

    request_model = (
        ai_localizer.LocalizationDraftRefinementRequest.model_validate(
            localization_draft_refinement_request_payload(ids)
        )
    )

    assert request_model.scope.type == "scene"
    assert request_model.scope.key == "find-courier"


def test_localization_draft_refinement_request_rejects_missing_scene(
    localization_database,
):
    _app, ids = localization_database
    payload = localization_draft_refinement_request_payload(
        ids,
        scope={"type": "scene", "key": "missing-scene"},
    )

    with pytest.raises(ValidationError, match="selected scene does not exist"):
        ai_localizer.LocalizationDraftRefinementRequest.model_validate(payload)


def test_localization_draft_refinement_request_rejects_reused_persona(
    localization_database,
):
    _app, ids = localization_database
    payload = localization_draft_refinement_request_payload(
        ids,
        scope={"type": "persona", "key": "pasticceria-owner"},
    )

    with pytest.raises(ValidationError, match="newly generated persona"):
        ai_localizer.LocalizationDraftRefinementRequest.model_validate(payload)


def test_localization_save_request_requires_approved_complete_draft(
    localization_database,
):
    _app, ids = localization_database
    payload = {
        **localization_draft_request_payload(ids),
        "draft": localization_full_draft_payload(),
    }

    request_model = ai_localizer.LocalizationSaveRequest.model_validate(payload)

    assert request_model.source_content_id == UUID(ids["source_content_id"])
    assert request_model.project.plan is not None
    assert len(request_model.project.persona_resolutions) == 2
    assert len(request_model.draft.scenes) == 2

    payload["project"]["persona_resolutions"] = []
    with pytest.raises(ValidationError, match="exactly one decision"):
        ai_localizer.LocalizationSaveRequest.model_validate(payload)


def test_localization_save_preserves_adventure_and_persona_lineage_atomically(
    localization_database,
):
    _app, ids = localization_database
    save_request = ai_localizer.LocalizationSaveRequest.model_validate({
        **localization_draft_request_payload(ids),
        "draft": localization_full_draft_payload(),
    })
    source = db.session.get(Adventure, ids["source"])
    source_driver = db.session.execute(
        db.select(Persona).where(
            Persona.content_id == UUID(SOURCE_PERSONA_TWO)
        )
    ).scalar_one()
    reused_before = db.session.get(Persona, ids["reusable"]).serialize()

    adventure, created, reused, message, error_kind = (
        dm.save_localized_adventure_draft(
            ids["source"],
            save_request,
            "localizer-admin@example.com",
        )
    )

    assert error_kind is None
    assert message == "Localized adventure draft saved successfully"
    assert adventure is not None
    assert adventure.family_id == source.family_id
    assert adventure.source_content_id == source.content_id
    assert adventure.target_locale == "it-IT"
    assert adventure.authoring_locale == "en-GB"
    assert adventure.version == 1
    assert adventure.status == "draft"
    assert adventure.image_url == ""
    assert adventure.poster_visual_direction == ""
    assert reused == {"pasticceria-owner": ids["reusable"]}
    assert db.session.get(Persona, ids["reusable"]).serialize() == reused_before

    courier = db.session.get(Persona, created["courier"])
    assert courier.family_id == source_driver.family_id
    assert courier.source_content_id == source_driver.content_id
    assert courier.target_locale == "it-IT"
    assert courier.version == 1
    assert courier.status == "draft"
    assert courier.image_url == ""

    scenes = db.session.execute(
        db.select(Scene)
        .where(Scene.adventure_id == adventure.adventure_id)
        .order_by(Scene.scene_order_nr)
    ).scalars().all()
    assert [scene.scene_key for scene in scenes] == [
        "ask-at-pasticceria",
        "find-courier",
    ]
    assert [scene.persona_id for scene in scenes] == [
        ids["reusable"],
        courier.persona_id,
    ]


def test_localization_save_rechecks_target_variant_without_partial_writes(
    localization_database,
):
    _app, ids = localization_database
    save_request = ai_localizer.LocalizationSaveRequest.model_validate({
        **localization_draft_request_payload(ids),
        "draft": localization_full_draft_payload(),
    })
    existing = Adventure(
        family_id=ids["source_family_id"],
        slug="existing-italian-edition",
        target_locale="it-IT",
        authoring_locale="en-GB",
        status="review",
        title="Existing Italian Edition",
        complexity="moderate",
        minutes=20,
    )
    db.session.add(existing)
    db.session.commit()
    before = (
        db.session.query(Adventure).count(),
        db.session.query(Persona).count(),
        db.session.query(Scene).count(),
    )

    adventure, created, reused, message, error_kind = (
        dm.save_localized_adventure_draft(
            ids["source"],
            save_request,
            "localizer-admin@example.com",
        )
    )

    assert adventure is None
    assert created == {}
    assert reused == {}
    assert error_kind == "target_variant_exists"
    assert message == "This adventure already has an Italian edition."
    assert before == (
        db.session.query(Adventure).count(),
        db.session.query(Persona).count(),
        db.session.query(Scene).count(),
    )


def test_localization_save_requires_existing_persona_family_variant_reuse(
    localization_database,
):
    _app, ids = localization_database
    source_driver = db.session.execute(
        db.select(Persona).where(
            Persona.content_id == UUID(SOURCE_PERSONA_TWO)
        )
    ).scalar_one()
    existing_variant = Persona(
        family_id=source_driver.family_id,
        source_content_id=source_driver.content_id,
        slug="corriere-esistente",
        target_locale="it-IT",
        status="published",
        first_name="Elena",
        last_name="Ferri",
        nationality="Italian",
        description="An existing localized courier.",
        gender="female",
        age=34,
        role="Courier",
        portrait_description="A navy cycling jacket.",
        image_url="/static/images/personas/existing-courier.jpg",
    )
    db.session.add(existing_variant)
    db.session.commit()
    save_request = ai_localizer.LocalizationSaveRequest.model_validate({
        **localization_draft_request_payload(ids),
        "draft": localization_full_draft_payload(),
    })
    before = (
        db.session.query(Adventure).count(),
        db.session.query(Persona).count(),
        db.session.query(Scene).count(),
    )

    adventure, created, reused, message, error_kind = (
        dm.save_localized_adventure_draft(
            ids["source"],
            save_request,
            "localizer-admin@example.com",
        )
    )

    assert adventure is None
    assert created == {}
    assert reused == {}
    assert error_kind == "persona_reuse_conflict"
    assert message == (
        "A mapped persona already has an Italian variant. Reuse that persona "
        "instead of creating another."
    )
    assert before == (
        db.session.query(Adventure).count(),
        db.session.query(Persona).count(),
        db.session.query(Scene).count(),
    )


def test_localization_save_reuses_matching_persona_family_variant_unchanged(
    localization_database,
):
    _app, ids = localization_database
    source_driver = db.session.execute(
        db.select(Persona).where(
            Persona.content_id == UUID(SOURCE_PERSONA_TWO)
        )
    ).scalar_one()
    existing_variant = Persona(
        family_id=source_driver.family_id,
        source_content_id=source_driver.content_id,
        slug="corriere-esistente",
        target_locale="it-IT",
        status="published",
        first_name="Elena",
        last_name="Ferri",
        nationality="Italian",
        description="An existing localized courier.",
        gender="female",
        age=34,
        role="Courier",
        portrait_description="A navy cycling jacket.",
        image_url="/static/images/personas/existing-courier.jpg",
    )
    db.session.add(existing_variant)
    db.session.commit()
    payload = localization_save_request_payload(ids)
    payload["project"]["persona_resolutions"][1] = {
        "proposal_key": "courier",
        "mode": "reuse",
        "persona_id": existing_variant.persona_id,
    }
    payload["draft"]["new_personas"] = []
    save_request = ai_localizer.LocalizationSaveRequest.model_validate(payload)
    before = existing_variant.serialize()

    adventure, created, reused, _message, error_kind = (
        dm.save_localized_adventure_draft(
            ids["source"],
            save_request,
            "localizer-admin@example.com",
        )
    )

    assert error_kind is None
    assert adventure is not None
    assert created == {}
    assert reused == {
        "pasticceria-owner": ids["reusable"],
        "courier": existing_variant.persona_id,
    }
    assert db.session.get(Persona, existing_variant.persona_id).serialize() == before


def test_localization_save_reports_retired_only_family_variant_actionably(
    localization_database,
):
    _app, ids = localization_database
    source_driver = db.session.execute(
        db.select(Persona).where(
            Persona.content_id == UUID(SOURCE_PERSONA_TWO)
        )
    ).scalar_one()
    retired_variant = Persona(
        family_id=source_driver.family_id,
        source_content_id=source_driver.content_id,
        slug="corriere-ritirato",
        target_locale="it-IT",
        status="retired",
        first_name="Elena",
        last_name="Ferri",
        nationality="Italian",
        description="A retired localized courier.",
        gender="female",
        age=34,
        role="Courier",
        portrait_description="A navy cycling jacket.",
        image_url="",
    )
    db.session.add(retired_variant)
    db.session.commit()
    save_request = ai_localizer.LocalizationSaveRequest.model_validate({
        **localization_draft_request_payload(ids),
        "draft": localization_full_draft_payload(),
    })

    adventure, _created, _reused, message, error_kind = (
        dm.save_localized_adventure_draft(
            ids["source"],
            save_request,
            "localizer-admin@example.com",
        )
    )

    assert adventure is None
    assert error_kind == "persona_reuse_conflict"
    assert message == (
        "A mapped persona has only retired Italian variants. Restore one "
        "before continuing."
    )


def test_localization_save_rolls_back_every_record_after_scene_failure(
    localization_database,
    monkeypatch,
):
    from src.adventures.data_manager import AdventureDataManager

    _app, ids = localization_database
    save_request = ai_localizer.LocalizationSaveRequest.model_validate({
        **localization_draft_request_payload(ids),
        "draft": localization_full_draft_payload(),
    })
    before = (
        db.session.query(Adventure).count(),
        db.session.query(Persona).count(),
        db.session.query(Scene).count(),
    )

    def fail_scene_write(*_args, **_kwargs):
        raise RuntimeError("simulated scene storage failure")

    monkeypatch.setattr(
        AdventureDataManager,
        "_apply_scene_data",
        fail_scene_write,
    )

    adventure, created, reused, _message, error_kind = (
        dm.save_localized_adventure_draft(
            ids["source"],
            save_request,
            "localizer-admin@example.com",
        )
    )

    assert adventure is None
    assert created == {}
    assert reused == {}
    assert error_kind == "storage"
    assert before == (
        db.session.query(Adventure).count(),
        db.session.query(Persona).count(),
        db.session.query(Scene).count(),
    )


def test_localization_save_gives_additional_persona_a_new_family(
    localization_database,
):
    _app, ids = localization_database
    payload = localization_save_request_payload(ids)
    plan = payload["project"]["plan"]
    plan["persona_mappings"].append({
        "target_persona_key": "market-vendor",
        "source_persona_content_id": None,
        "adaptation_rationale": "Add a culturally useful market encounter.",
    })
    plan["proposed_outline"]["personas"].append({
        "proposal_key": "market-vendor",
        "name_or_role": "Market vendor",
        "narrative_role": "Confirms the corrected address.",
        "description": "A helpful produce seller.",
        "reuse_candidate_ids": [],
    })
    plan["scene_mappings"].append({
        "target_scene_key": "confirm-at-market",
        "source_scene_keys": ["find-driver"],
        "adaptation_rationale": "Add a culturally useful confirmation step.",
    })
    plan["proposed_outline"]["scenes"].append({
        "scene_key": "confirm-at-market",
        "title": "Confirm at the market",
        "story_purpose": "Confirm the corrected destination.",
        "learning_purpose": "Confirm an address politely.",
        "goal": "Verify the final house number.",
        "persona_keys": ["market-vendor"],
        "transition": "The route is confirmed.",
    })
    payload["project"]["persona_resolutions"].append({
        "proposal_key": "market-vendor",
        "mode": "create",
    })
    payload["draft"]["new_personas"].append({
        "proposal_key": "market-vendor",
        "first_name": "Paola",
        "last_name": "Greco",
        "nationality": "Italian",
        "description": "A helpful produce seller.",
        "gender": "female",
        "age": 39,
        "role": "Market vendor",
        "portrait_description": "A market seller in a blue apron.",
    })
    payload["draft"]["scenes"].append({
        "scene_key": "confirm-at-market",
        "persona_key": "market-vendor",
        "title": "Conferma al mercato",
        "situation": "Il venditore conosce la strada.",
        "goal": "Conferma il numero civico.",
        "steps": "Ask for and repeat the corrected address.",
        "location": "Mercato",
        "intro": "Il venditore saluta dal banco.",
        "learning_focus": "Polite confirmation",
        "vocabulary": "indirizzo; numero",
        "grammar": "Domande di conferma",
        "must": "Confirm the house number.",
        "must_not": "Do not add another destination.",
        "exit": "The learner confirms the address.",
        "ending": "Il percorso è confermato.",
    })
    save_request = ai_localizer.LocalizationSaveRequest.model_validate(payload)
    source_families = set(
        db.session.execute(
            db.select(Persona.family_id).where(
                Persona.content_id.in_([
                    UUID(SOURCE_PERSONA_ONE),
                    UUID(SOURCE_PERSONA_TWO),
                ])
            )
        ).scalars()
    )

    adventure, created, _reused, _message, error_kind = (
        dm.save_localized_adventure_draft(
            ids["source"],
            save_request,
            "localizer-admin@example.com",
        )
    )

    assert error_kind is None
    assert adventure is not None
    vendor = db.session.get(Persona, created["market-vendor"])
    assert vendor.source_content_id is None
    assert vendor.family_id not in source_families


def test_localization_outline_service_uses_only_trusted_context_and_validated_brief(
    localization_database,
):
    _app, ids = localization_database
    context = ai_localizer.LocalizationPreparationService.prepare(
        source_id=ids["source"],
        expected_content_id=ids["source_content_id"],
        brief=LocalizationBrief(target_locale="it-IT"),
    )
    plan_payload = localization_plan_payload()
    plan_payload["proposed_outline"]["personas"][0][
        "reuse_candidate_ids"
    ] = [ids["reusable"]]
    gateway = LocalizationStubGateway(plan_payload)
    request_model = ai_localizer.LocalizationOutlineRequest.model_validate({
        "source_content_id": ids["source_content_id"],
        "project": localization_project_payload(),
    })

    plan = ai_localizer.LocalizationOutlineService(gateway).generate(
        request_model,
        context,
    )

    assert plan.proposed_outline.title == "The Missing Torta Order"
    assert_localization_language_contract(gateway.system_prompt)
    assert gateway.payload == {
        "source": context.source.model_dump(mode="json"),
        "brief": request_model.project.brief.model_dump(mode="json"),
        "persona_catalog": [
            candidate.model_dump(mode="json")
            for candidate in context.reuse_candidates
        ],
    }
    serialized_input = json.dumps(gateway.payload)
    for forbidden in (
        "image_url",
        "student_id",
        "learner_id",
        "CEFR",
        "progress",
        "evaluation",
        "session",
    ):
        assert forbidden not in serialized_input
    assert "description" in serialized_input
    assert "nationality" in serialized_input
    assert "literal translation" in gateway.system_prompt.lower()


@pytest.mark.parametrize(
    "mutation",
    [
        lambda payload: payload["proposed_outline"].update(
            complexity="complex"
        ),
        lambda payload: payload["scene_mappings"][1].update(
            source_scene_keys=["invented-scene"]
        ),
        lambda payload: payload["proposed_outline"]["personas"][0].update(
            reuse_candidate_ids=[999]
        ),
    ],
)
def test_localization_outline_service_rejects_untrusted_model_output(
    localization_database,
    mutation,
):
    _app, ids = localization_database
    context = ai_localizer.LocalizationPreparationService.prepare(
        source_id=ids["source"],
        expected_content_id=ids["source_content_id"],
        brief=LocalizationBrief(target_locale="it-IT"),
    )
    result = localization_plan_payload()
    mutation(result)
    request_model = ai_localizer.LocalizationOutlineRequest.model_validate({
        "source_content_id": ids["source_content_id"],
        "project": localization_project_payload(),
    })

    with pytest.raises(ai_localizer.LocalizationGenerationError):
        ai_localizer.LocalizationOutlineService(
            LocalizationStubGateway(result)
        ).generate(request_model, context)


def localization_full_draft_payload():
    return {
        "adventure": {
            "title": "L'ordine della torta scomparsa",
            "complexity": "moderate",
            "minutes": 20,
            "setting": "Il Quadrilatero di Bologna",
            "description": "Segui gli indizi per ritrovare una torta.",
            "intro": "Una famiglia aspetta il suo ordine per la festa.",
            "objectives": "Chiedere informazioni e confermare un indirizzo.",
            "story_outline": "Visit the pasticceria, then find the courier.",
            "cliff_hanger": "La torta arriva alla famiglia giusta.",
        },
        "new_personas": [{
            "proposal_key": "courier",
            "first_name": "Marco",
            "last_name": "Conti",
            "nationality": "Italian",
            "description": "A busy but considerate bicycle courier.",
            "gender": "male",
            "age": 31,
            "role": "Courier",
            "portrait_description": (
                "A bicycle courier in a practical jacket, seen from the "
                "learner's conversational viewpoint."
            ),
        }],
        "scenes": [
            {
                "scene_key": "ask-at-pasticceria",
                "persona_key": "pasticceria-owner",
                "title": "Chiedi in pasticceria",
                "situation": "L'ordine ha già lasciato la pasticceria.",
                "goal": "Scopri chi ha ritirato l'ordine.",
                "steps": "Greet the learner in Italian and explain the dispatch clue.",
                "location": "Pasticceria del Quadrilatero",
                "intro": "La proprietaria controlla le ricevute.",
                "learning_focus": "Polite information questions in Italian",
                "vocabulary": "ordine; ricevuta; indirizzo",
                "grammar": "Domande al passato prossimo",
                "must": "Name the courier and route.",
                "must_not": "Do not reveal the final address.",
                "exit": "The learner can identify the courier.",
                "ending": "Il percorso conduce verso il mercato.",
            },
            {
                "scene_key": "find-courier",
                "persona_key": "courier",
                "title": "Trova il corriere",
                "situation": "Il corriere sta scaricando vicino al mercato.",
                "goal": "Correggi la consegna.",
                "steps": "Confirm the order and compare the two addresses.",
                "location": "Strada del mercato",
                "intro": "Il corriere controlla i documenti della consegna.",
                "learning_focus": "Confirming and correcting details in Italian",
                "vocabulary": "consegna; errore; corretto",
                "grammar": "Domande di conferma",
                "must": "Explain the mistaken house number.",
                "must_not": "Do not blame the learner.",
                "exit": "The courier agrees to redirect the order.",
                "ending": "La torta arriva in tempo per la festa.",
            },
        ],
        "assumptions": [],
    }


def localization_draft_request(ids, *, reused_persona_id=None):
    plan = localization_plan_payload()
    plan["proposed_outline"]["personas"][0]["reuse_candidate_ids"] = [
        ids["reusable"]
    ]
    return ai_localizer.LocalizationDraftRequest.model_validate({
        "source_content_id": ids["source_content_id"],
        "project": localization_project_payload(
            plan=plan,
            persona_resolutions=localization_persona_resolutions(
                reused_persona_id or ids["reusable"]
            ),
        ),
    })


def test_localization_full_draft_service_uses_trusted_localization_context(
    localization_database,
):
    _app, ids = localization_database
    request_model = localization_draft_request(ids)
    context = ai_localizer.LocalizationPreparationService.prepare(
        source_id=ids["source"],
        expected_content_id=ids["source_content_id"],
        brief=request_model.project.brief,
    )
    target_personas = db.session.execute(
        db.select(Persona).where(Persona.target_locale == "it-IT")
    ).scalars().all()
    prepared = ai_localizer.LocalizationFullDraftService.prepare(
        request_model,
        context,
        target_personas,
    )
    gateway = LocalizationStubGateway(localization_full_draft_payload())

    draft = ai_localizer.LocalizationFullDraftService(gateway).generate(
        request_model,
        context,
        prepared,
    )

    assert draft.adventure.title == "L'ordine della torta scomparsa"
    assert_localization_language_contract(gateway.system_prompt)
    assert [scene.scene_key for scene in draft.scenes] == [
        "ask-at-pasticceria",
        "find-courier",
    ]
    assert gateway.payload == {
        "source": context.source.model_dump(mode="json"),
        "brief": request_model.project.brief.model_dump(mode="json"),
        "plan": request_model.project.plan.model_dump(mode="json"),
        "persona_resolutions": [
            resolution.model_dump(mode="json", exclude_none=True)
            for resolution in request_model.project.persona_resolutions
        ],
        "reused_personas": prepared.reused_personas,
        "persona_catalog": prepared.persona_catalog,
    }
    serialized = json.dumps(gateway.payload)
    for forbidden in (
        "image_url",
        "family_id",
        "student_id",
        "learner_id",
        "current_level",
        "CEFR",
        "progress",
        "evaluation",
        "session",
    ):
        assert forbidden not in serialized


def prepare_localization_draft_refinement(localization_database, *, scope=None):
    _app, ids = localization_database
    request_model = (
        ai_localizer.LocalizationDraftRefinementRequest.model_validate(
            localization_draft_refinement_request_payload(ids, scope=scope)
        )
    )
    context = ai_localizer.LocalizationPreparationService.prepare(
        source_id=ids["source"],
        expected_content_id=ids["source_content_id"],
        brief=request_model.project.brief,
    )
    target_personas = db.session.execute(
        db.select(Persona).where(Persona.target_locale == "it-IT")
    ).scalars().all()
    prepared = ai_localizer.LocalizationDraftRefinementService.prepare(
        request_model,
        context,
        target_personas,
    )
    return ids, request_model, context, prepared


def test_localization_draft_refinement_returns_scoped_proposal_from_trusted_data(
    localization_database,
):
    ids, request_model, context, prepared = prepare_localization_draft_refinement(
        localization_database
    )
    original_draft = request_model.draft.model_dump(mode="json")
    revised_scene = deepcopy(original_draft["scenes"][1])
    revised_scene["goal"] = "Conferma con precisione il nuovo indirizzo."
    gateway = LocalizationStubGateway({
        "summary": "The scene goal is now more precise.",
        "scene": revised_scene,
    })

    proposal = ai_localizer.LocalizationDraftRefinementService(
        gateway
    ).refine(request_model, context, prepared)

    assert [change.path for change in proposal.changes] == [
        "scenes.find-courier.goal"
    ]
    assert proposal.proposed_draft.scenes[1].goal == revised_scene["goal"]
    assert request_model.draft.model_dump(mode="json") == original_draft
    assert gateway.payload == {
        "source": context.source.model_dump(mode="json"),
        "brief": request_model.project.brief.model_dump(mode="json"),
        "plan": request_model.project.plan.model_dump(mode="json"),
        "persona_resolutions": [
            resolution.model_dump(mode="json", exclude_none=True)
            for resolution in request_model.project.persona_resolutions
        ],
        "current_draft": original_draft,
        "selected_section": original_draft["scenes"][1],
        "reused_personas": prepared.reused_personas,
        "persona_catalog": prepared.persona_catalog,
        "scope": {"type": "scene", "key": "find-courier"},
        "feedback": "Make the selected section more vivid.",
    }
    assert_localization_language_contract(gateway.system_prompt)
    assert "learner-visible" in gateway.system_prompt
    assert "target locale" in gateway.system_prompt
    assert "authoring locale" in gateway.system_prompt
    serialized = json.dumps(gateway.payload)
    for forbidden in (
        "image_url",
        "family_id",
        "student_id",
        "learner_id",
        "current_level",
        "CEFR",
        "progress",
        "evaluation",
        "session",
    ):
        assert forbidden not in serialized


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (lambda scene: scene.update(scene_key="other-scene"), "scene key"),
        (
            lambda scene: scene.update(persona_key="pasticceria-owner"),
            "primary persona",
        ),
    ],
)
def test_localization_draft_refinement_rejects_scene_identity_changes(
    localization_database,
    mutation,
    message,
):
    _ids, request_model, context, prepared = (
        prepare_localization_draft_refinement(localization_database)
    )
    revised_scene = request_model.draft.scenes[1].model_dump(mode="json")
    mutation(revised_scene)

    with pytest.raises(ai_localizer.LocalizationGenerationError, match=message):
        ai_localizer.LocalizationDraftRefinementService(
            LocalizationStubGateway({
                "summary": "Changed the selected scene.",
                "scene": revised_scene,
            })
        ).refine(request_model, context, prepared)


@pytest.mark.parametrize(
    ("scope", "result_field", "mutation", "message"),
    [
        (
            {"type": "adventure"},
            "adventure",
            lambda section: section.update(complexity="complex"),
            "complexity",
        ),
        (
            {"type": "persona", "key": "courier"},
            "persona",
            lambda section: section.update(proposal_key="other-persona"),
            "proposal key",
        ),
    ],
)
def test_localization_draft_refinement_preserves_other_stable_identity(
    localization_database,
    scope,
    result_field,
    mutation,
    message,
):
    _ids, request_model, context, prepared = (
        prepare_localization_draft_refinement(
            localization_database,
            scope=scope,
        )
    )
    if scope["type"] == "adventure":
        revised_section = request_model.draft.adventure.model_dump(mode="json")
    else:
        revised_section = request_model.draft.new_personas[0].model_dump(
            mode="json"
        )
    mutation(revised_section)

    with pytest.raises(ai_localizer.LocalizationGenerationError, match=message):
        ai_localizer.LocalizationDraftRefinementService(
            LocalizationStubGateway({
                "summary": "Changed the selected section.",
                result_field: revised_section,
            })
        ).refine(request_model, context, prepared)


def test_localization_persona_refinement_retries_name_collision(
    localization_database,
):
    scope = {"type": "persona", "key": "courier"}
    _ids, request_model, context, prepared = (
        prepare_localization_draft_refinement(
            localization_database,
            scope=scope,
        )
    )
    colliding = request_model.draft.new_personas[0].model_dump(mode="json")
    colliding.update(first_name="Giulia", last_name="Rossi")
    corrected = deepcopy(colliding)
    corrected.update(first_name="Elena", last_name="Ferri")
    gateway = LocalizationStubGateway([
        {
            "summary": "Refined the courier.",
            "persona": colliding,
        },
        {
            "summary": "Refined the courier with a unique identity.",
            "persona": corrected,
        },
    ])

    proposal = ai_localizer.LocalizationDraftRefinementService(
        gateway
    ).refine(request_model, context, prepared)

    assert proposal.proposed_draft.new_personas[0].first_name == "Elena"
    assert gateway.calls == 2
    assert gateway.payloads[1]["validation_feedback"] == {
        "code": "persona_name_collision",
        "rejected_name": "Giulia Rossi",
        "instruction": (
            "Generate a different full name that is not used by an existing "
            "or newly generated persona."
        ),
    }


def test_localization_draft_refinement_rejects_no_change(
    localization_database,
):
    _ids, request_model, context, prepared = (
        prepare_localization_draft_refinement(localization_database)
    )

    with pytest.raises(
        ai_localizer.LocalizationGenerationError,
        match="did not change",
    ):
        ai_localizer.LocalizationDraftRefinementService(
            LocalizationStubGateway({
                "summary": "No material change was needed.",
                "scene": request_model.draft.scenes[1].model_dump(mode="json"),
            })
        ).refine(request_model, context, prepared)


@pytest.mark.parametrize("persona_key", ["retired_target", "source"])
def test_localization_full_draft_preparation_rejects_stale_reuse(
    localization_database,
    persona_key,
):
    _app, ids = localization_database
    request_model = localization_draft_request(
        ids,
        reused_persona_id=ids[persona_key],
    )
    context = ai_localizer.LocalizationPreparationService.prepare(
        source_id=ids["source"],
        expected_content_id=ids["source_content_id"],
        brief=request_model.project.brief,
    )
    personas = db.session.execute(db.select(Persona)).scalars().all()

    with pytest.raises(ai_localizer.AuthoringConflictError):
        ai_localizer.LocalizationFullDraftService.prepare(
            request_model,
            context,
            personas,
        )


@pytest.mark.parametrize(
    "mutation",
    [
        lambda draft: draft["adventure"].update(complexity="complex"),
        lambda draft: draft["scenes"].reverse(),
        lambda draft: draft["new_personas"][0].update(
            proposal_key="pasticceria-owner"
        ),
        lambda draft: draft["scenes"][0].update(persona_key="courier"),
        lambda draft: draft["new_personas"][0].update(
            first_name="Giulia", last_name="Rossi"
        ),
    ],
)
def test_localization_full_draft_service_rejects_output_drift(
    localization_database,
    mutation,
):
    _app, ids = localization_database
    request_model = localization_draft_request(ids)
    context = ai_localizer.LocalizationPreparationService.prepare(
        source_id=ids["source"],
        expected_content_id=ids["source_content_id"],
        brief=request_model.project.brief,
    )
    personas = db.session.execute(
        db.select(Persona).where(Persona.target_locale == "it-IT")
    ).scalars().all()
    prepared = ai_localizer.LocalizationFullDraftService.prepare(
        request_model,
        context,
        personas,
    )
    result = localization_full_draft_payload()
    mutation(result)

    with pytest.raises(ai_localizer.LocalizationGenerationError):
        ai_localizer.LocalizationFullDraftService(
            LocalizationStubGateway(result)
        ).generate(request_model, context, prepared)


def test_localization_refinement_returns_complete_diff_without_mutating_current_plan(
    localization_database,
):
    _app, ids = localization_database
    current_plan = localization_plan_payload()
    current_plan["proposed_outline"]["personas"][0][
        "reuse_candidate_ids"
    ] = [ids["reusable"]]
    proposed_plan = deepcopy(current_plan)
    proposed_plan["cultural_adaptations"][0]["rationale"] = (
        "This market tradition makes the clue more locally credible."
    )
    proposed_plan["proposed_outline"]["setting"] = (
        "Bologna's Quadrilatero market"
    )
    gateway = LocalizationStubGateway({
        "summary": "Strengthened the Bologna market adaptation.",
        "proposed_plan": proposed_plan,
    })
    request_model = ai_localizer.LocalizationPlanRefinementRequest.model_validate({
        "source_content_id": ids["source_content_id"],
        "project": localization_project_payload(plan=current_plan),
        "feedback": "Make the setting more recognizably Bolognese.",
    })
    context = ai_localizer.LocalizationPreparationService.prepare(
        source_id=ids["source"],
        expected_content_id=ids["source_content_id"],
        brief=request_model.project.brief,
    )
    original = request_model.project.plan.model_dump(mode="json")

    proposal = ai_localizer.LocalizationPlanRefinementService(
        gateway
    ).refine(request_model, context)

    assert_localization_language_contract(gateway.system_prompt)
    assert proposal.summary == (
        "Strengthened the Bologna market adaptation."
    )
    assert {change.path for change in proposal.changes} == {
        "plan.cultural_adaptations",
        "plan.proposed_outline",
    }
    assert proposal.proposed_plan.proposed_outline.setting == (
        "Bologna's Quadrilatero market"
    )
    assert request_model.project.plan.model_dump(mode="json") == original
    assert gateway.payload["current_plan"] == original
    assert gateway.payload["feedback"] == (
        "Make the setting more recognizably Bolognese."
    )


def test_localization_refinement_rejects_no_change_and_persona_decisions(
    localization_database,
):
    _app, ids = localization_database
    current_plan = localization_plan_payload()
    current_plan["proposed_outline"]["personas"][0][
        "reuse_candidate_ids"
    ] = [ids["reusable"]]
    request_payload = {
        "source_content_id": ids["source_content_id"],
        "project": localization_project_payload(plan=current_plan),
        "feedback": "Improve the adaptation.",
    }
    request_model = ai_localizer.LocalizationPlanRefinementRequest.model_validate(
        request_payload
    )
    context = ai_localizer.LocalizationPreparationService.prepare(
        source_id=ids["source"],
        expected_content_id=ids["source_content_id"],
        brief=request_model.project.brief,
    )

    with pytest.raises(ai_localizer.LocalizationGenerationError, match="change"):
        ai_localizer.LocalizationPlanRefinementService(
            LocalizationStubGateway({
                "summary": "No changes needed.",
                "proposed_plan": current_plan,
            })
        ).refine(request_model, context)

    request_payload["project"]["persona_resolutions"] = [
        {
            "proposal_key": "pasticceria-owner",
            "mode": "create",
        },
        {
            "proposal_key": "courier",
            "mode": "create",
        },
    ]
    with pytest.raises(ValidationError, match="persona decisions must be empty"):
        ai_localizer.LocalizationPlanRefinementRequest.model_validate(
            request_payload
        )


def localization_outline_request_payload(ids, *, plan=None):
    return {
        "source_content_id": ids["source_content_id"],
        "project": localization_project_payload(plan=plan),
    }


def test_localization_apis_are_admin_only(localization_database):
    app, ids = localization_database
    payload = localization_outline_request_payload(ids)

    with app.test_client() as client:
        anonymous = client.post(
            f"/api/adventures/{ids['source']}/localization/outline",
            json=payload,
        )
    g.pop("_login_user", None)
    with app.test_client() as client:
        log_in(client, ids["learner"])
        learner = client.post(
            f"/api/adventures/{ids['source']}/localization/outline",
            json=payload,
        )

    assert anonymous.status_code == 401
    assert learner.status_code == 403


def test_localization_outline_api_returns_plan_without_content_writes(
    localization_database,
    caplog,
):
    app, ids = localization_database
    result = localization_plan_payload()
    result["proposed_outline"]["personas"][0][
        "reuse_candidate_ids"
    ] = [ids["reusable"]]
    gateway = LocalizationStubGateway(result)
    app.extensions["ai_authoring_gateway"] = gateway
    with app.app_context():
        before = (
            db.session.query(Adventure).count(),
            db.session.query(Scene).count(),
            db.session.query(Persona).count(),
        )

    caplog.set_level("INFO", logger="security.audit")
    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            f"/api/adventures/{ids['source']}/localization/outline",
            json=localization_outline_request_payload(ids),
        )

    assert response.status_code == 200
    data = response.get_json()
    assert data["status"] == "plan_ready"
    assert data["authoring_provenance"]["workflow"] == "localizer"
    assert data["authoring_provenance"]["operation"] == "generate_outline"
    assert data["authoring_provenance"]["source_content_id"] == (
        ids["source_content_id"]
    )
    assert data["plan"]["proposed_outline"]["title"] == (
        "The Missing Torta Order"
    )
    assert data["persona_reuse_suggestions"]["pasticceria-owner"] == [{
        "persona_id": ids["reusable"],
        "display_name": "Giulia Rossi",
        "role": "Shopkeeper",
        "description": "Runs a family food shop.",
        "nationality": "Italian",
        "status": "published",
    }]
    assert f'"target": "adventure:{ids["source"]}"' in caplog.text
    assert '"success": true' in caplog.text
    with app.app_context():
        assert before == (
            db.session.query(Adventure).count(),
            db.session.query(Scene).count(),
            db.session.query(Persona).count(),
        )


def test_localization_outline_api_rejects_browser_source_data_before_gateway(
    localization_database,
):
    app, ids = localization_database
    gateway = LocalizationStubGateway(localization_plan_payload())
    app.extensions["ai_authoring_gateway"] = gateway
    payload = localization_outline_request_payload(ids)
    payload["source_snapshot"] = {"title": "Browser supplied source"}

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            f"/api/adventures/{ids['source']}/localization/outline",
            json=payload,
        )

    assert response.status_code == 400
    assert response.get_json()["errors"][0]["path"] == "source_snapshot"
    assert gateway.calls == 0


@pytest.mark.parametrize(
    "source_status,content_id,expected_status,expected_code",
    [
        ("published", "stale", 409, "source_content_mismatch"),
        ("draft", "exact", 409, "source_not_published"),
        ("published", "exact", 400, "same_target_locale"),
    ],
)
def test_localization_outline_api_preserves_preparation_failures_without_model_call(
    localization_database,
    source_status,
    content_id,
    expected_status,
    expected_code,
):
    app, ids = localization_database
    source = db.session.get(Adventure, ids["source"])
    source.status = source_status
    db.session.commit()
    gateway = LocalizationStubGateway(localization_plan_payload())
    app.extensions["ai_authoring_gateway"] = gateway
    payload = localization_outline_request_payload(ids)
    if content_id == "stale":
        payload["source_content_id"] = str(uuid4())
    if expected_code == "same_target_locale":
        payload["project"]["brief"]["target_locale"] = "pt-PT"

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            f"/api/adventures/{ids['source']}/localization/outline",
            json=payload,
        )

    assert response.status_code == expected_status
    assert response.get_json()["code"] == expected_code
    assert gateway.calls == 0


@pytest.mark.parametrize("status", ["draft", "review", "published", "retired"])
def test_localization_outline_api_returns_exact_target_variant_conflict(
    localization_database,
    status,
):
    app, ids = localization_database
    existing = Adventure(
        family_id=ids["source_family_id"],
        slug=f"missing-torta-order-{status}",
        target_locale="it-IT",
        authoring_locale="en-GB",
        status=status,
        title="The Missing Torta Order",
        creator="admin@example.com",
        complexity="moderate",
        minutes=20,
    )
    db.session.add(existing)
    db.session.commit()
    gateway = LocalizationStubGateway(localization_plan_payload())
    app.extensions["ai_authoring_gateway"] = gateway

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            f"/api/adventures/{ids['source']}/localization/outline",
            json=localization_outline_request_payload(ids),
        )

    assert response.status_code == 409
    assert response.get_json() == {
        "code": "target_variant_exists",
        "message": (
            "This adventure already has an Italian edition. "
            "Modify or remove that edition instead."
        ),
        "existing_adventure_id": existing.adventure_id,
        "redirect_url": f"/admin/adventures/{existing.adventure_id}/edit",
    }
    assert gateway.calls == 0


def test_localization_outline_api_hides_gateway_failures(
    localization_database,
):
    class FailingGateway:
        def generate(self, **_kwargs):
            raise RuntimeError("PRIVATE provider account detail")

    app, ids = localization_database
    app.extensions["ai_authoring_gateway"] = FailingGateway()

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            f"/api/adventures/{ids['source']}/localization/outline",
            json=localization_outline_request_payload(ids),
        )

    assert response.status_code == 502
    assert response.get_json()["code"] == "localization_generation_failed"
    assert "PRIVATE" not in response.get_data(as_text=True)


def localization_draft_request_payload(ids, *, reused_persona_id=None):
    return localization_draft_request(
        ids,
        reused_persona_id=reused_persona_id,
    ).model_dump(mode="json")


def localization_save_request_payload(ids, *, reused_persona_id=None):
    return {
        **localization_draft_request_payload(
            ids,
            reused_persona_id=reused_persona_id,
        ),
        "draft": localization_full_draft_payload(),
    }


def test_localization_save_api_persists_draft_and_returns_editor_redirect(
    localization_database,
    caplog,
):
    app, ids = localization_database
    caplog.set_level("INFO", logger="security.audit")

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            f"/api/adventures/{ids['source']}/localization/save",
            json=localization_save_request_payload(ids),
        )

    assert response.status_code == 201
    body = response.get_json()
    saved = db.session.get(Adventure, body["adventure_id"])
    assert saved is not None
    assert saved.family_id == ids["source_family_id"]
    assert saved.source_content_id == UUID(ids["source_content_id"])
    assert saved.target_locale == "it-IT"
    assert body["created_personas"].keys() == {"courier"}
    assert body["reused_personas"] == {
        "pasticceria-owner": ids["reusable"]
    }
    assert body["redirect_url"] == (
        f"/admin/adventures/{saved.adventure_id}/edit"
    )
    revision = db.session.execute(
        db.select(AuthoringRevision).where(
            AuthoringRevision.adventure_id == saved.adventure_id
        )
    ).scalar_one()
    assert revision.workflow == "localizer"
    assert revision.operation == "legacy_save"
    assert revision.administrator_id == ids["admin"]
    assert f'"target": "adventure:{saved.adventure_id}"' in caplog.text
    assert '"success": true' in caplog.text


def test_localization_save_api_persists_source_bound_signed_history(
    localization_database,
):
    from src.adventures.authoring_history import canonical_fingerprint

    app, ids = localization_database
    request_payload = localization_draft_request_payload(ids)
    app.extensions["ai_authoring_gateway"] = LocalizationStubGateway(
        localization_full_draft_payload()
    )
    with app.test_client() as client:
        log_in(client, ids["admin"])
        generated = client.post(
            f"/api/adventures/{ids['source']}/localization/draft",
            json=request_payload,
        ).get_json()
        provenance = generated.pop("authoring_provenance")
        snapshot = {
            "project": request_payload["project"],
            "draft": generated,
            "accepted_result": generated,
        }
        history = {
            "version": 1,
            "workflow": "localizer",
            "current_revision": 1,
            "revisions": [{
                "revision_number": 1,
                "workflow": "localizer",
                "stage": "draft",
                "operation": "generate_draft",
                "snapshot": snapshot,
                "summary": "Generated localized draft.",
                "changed_fields": ["draft"],
                "created_at": provenance["issued_at"],
                "parent_revision": None,
                "restored_revision": None,
                "content_fingerprint": canonical_fingerprint(snapshot),
                "provenance": provenance,
            }],
        }
        response = client.post(
            f"/api/adventures/{ids['source']}/localization/save",
            json={
                **request_payload,
                "draft": generated,
                "revision_history": history,
            },
        )

    assert response.status_code == 201, response.get_json()
    revision = db.session.execute(
        db.select(AuthoringRevision).where(
            AuthoringRevision.workflow == "localizer"
        )
    ).scalar_one()
    assert str(revision.source_content_id) == ids["source_content_id"]
    assert revision.provenance_available is True
    assert revision.prompt_identifier == "localizer.full-draft.v1"


def test_localization_save_api_is_admin_only(localization_database):
    app, ids = localization_database
    payload = localization_save_request_payload(ids)

    with app.test_client() as client:
        anonymous = client.post(
            f"/api/adventures/{ids['source']}/localization/save",
            json=payload,
        )
    g.pop("_login_user", None)
    with app.test_client() as client:
        log_in(client, ids["learner"])
        learner = client.post(
            f"/api/adventures/{ids['source']}/localization/save",
            json=payload,
        )

    assert anonymous.status_code == 401
    assert learner.status_code == 403


def test_localization_save_api_returns_existing_target_link_without_writes(
    localization_database,
):
    app, ids = localization_database
    existing = Adventure(
        family_id=ids["source_family_id"],
        slug="existing-italian-edition",
        target_locale="it-IT",
        authoring_locale="en-GB",
        status="retired",
        title="Existing Italian Edition",
        complexity="moderate",
        minutes=20,
    )
    db.session.add(existing)
    db.session.commit()
    before = (
        db.session.query(Adventure).count(),
        db.session.query(Persona).count(),
        db.session.query(Scene).count(),
    )

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            f"/api/adventures/{ids['source']}/localization/save",
            json=localization_save_request_payload(ids),
        )

    assert response.status_code == 409
    assert response.get_json() == {
        "code": "target_variant_exists",
        "message": (
            "This adventure already has an Italian edition. "
            "Modify or remove that edition instead."
        ),
        "existing_adventure_id": existing.adventure_id,
        "redirect_url": f"/admin/adventures/{existing.adventure_id}/edit",
    }
    assert before == (
        db.session.query(Adventure).count(),
        db.session.query(Persona).count(),
        db.session.query(Scene).count(),
    )


def test_localization_page_renders_trusted_published_source(
    localization_database,
):
    app, ids = localization_database

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.get(
            f"/admin/adventures/{ids['source']}/localize"
        )

    assert response.status_code == 200
    page = response.get_data(as_text=True)
    assert "Localize an adventure with AI" in page
    assert "The Missing Cake Order" in page
    assert "Ask at the bakery" in page
    assert "Sofia Silva" in page
    assert ids["source_content_id"] in page
    assert "source-poster.jpg" not in page


def test_localization_page_preserves_a_long_legacy_source_description(
    localization_database,
):
    app, ids = localization_database
    source = db.session.get(Adventure, ids["source"])
    source.description = (
        "A detailed source description with essential story context. " * 10
    ).strip()
    assert len(source.description) > 200
    db.session.commit()

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.get(
            f"/admin/adventures/{ids['source']}/localize"
        )

    assert response.status_code == 200
    assert source.description in response.get_data(as_text=True)


def test_localization_page_rejects_non_admin_and_unpublished_sources(
    localization_database,
):
    app, ids = localization_database

    with app.test_client() as client:
        log_in(client, ids["learner"])
        learner = client.get(
            f"/admin/adventures/{ids['source']}/localize"
        )
    g.pop("_login_user", None)
    source = db.session.get(Adventure, ids["source"])
    source.status = "draft"
    db.session.commit()
    with app.test_client() as client:
        log_in(client, ids["admin"])
        unpublished = client.get(
            f"/admin/adventures/{ids['source']}/localize"
        )

    assert learner.status_code == 403
    assert unpublished.status_code == 409
    assert "Only a published adventure can be localized" in (
        unpublished.get_data(as_text=True)
    )


def test_localization_draft_api_is_admin_only(localization_database):
    app, ids = localization_database
    payload = localization_draft_request_payload(ids)

    with app.test_client() as client:
        anonymous = client.post(
            f"/api/adventures/{ids['source']}/localization/draft",
            json=payload,
        )
    g.pop("_login_user", None)
    with app.test_client() as client:
        log_in(client, ids["learner"])
        learner = client.post(
            f"/api/adventures/{ids['source']}/localization/draft",
            json=payload,
        )

    assert anonymous.status_code == 401
    assert learner.status_code == 403


def test_localization_draft_api_returns_draft_without_content_writes(
    localization_database,
    caplog,
):
    app, ids = localization_database
    gateway = LocalizationStubGateway(localization_full_draft_payload())
    app.extensions["ai_authoring_gateway"] = gateway
    before = (
        db.session.query(Adventure).count(),
        db.session.query(Scene).count(),
        db.session.query(Persona).count(),
    )

    caplog.set_level("INFO", logger="security.audit")
    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            f"/api/adventures/{ids['source']}/localization/draft",
            json=localization_draft_request_payload(ids),
        )

    assert response.status_code == 200
    body = response.get_json()
    assert body["authoring_provenance"]["operation"] == "generate_draft"
    body.pop("authoring_provenance")
    assert body == localization_full_draft_payload()
    assert gateway.calls == 1
    assert f'"target": "adventure:{ids["source"]}"' in caplog.text
    assert '"success": true' in caplog.text
    assert before == (
        db.session.query(Adventure).count(),
        db.session.query(Scene).count(),
        db.session.query(Persona).count(),
    )


def test_localization_draft_api_rejects_invalid_plan_before_gateway(
    localization_database,
):
    app, ids = localization_database
    gateway = LocalizationStubGateway(localization_full_draft_payload())
    app.extensions["ai_authoring_gateway"] = gateway
    payload = localization_draft_request_payload(ids)
    payload["project"]["plan"]["proposed_outline"]["complexity"] = (
        "complex"
    )

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            f"/api/adventures/{ids['source']}/localization/draft",
            json=payload,
        )

    assert response.status_code == 400
    assert response.get_json()["errors"] == [{
        "path": "project.plan",
        "message": (
            "The current localization plan is inconsistent with the source."
        ),
        "type": "value_error",
    }]
    assert gateway.calls == 0


def test_localization_draft_api_rejects_stale_reuse_before_gateway(
    localization_database,
):
    app, ids = localization_database
    gateway = LocalizationStubGateway(localization_full_draft_payload())
    app.extensions["ai_authoring_gateway"] = gateway

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            f"/api/adventures/{ids['source']}/localization/draft",
            json=localization_draft_request_payload(
                ids,
                reused_persona_id=ids["retired_target"],
            ),
        )

    assert response.status_code == 409
    assert response.get_json() == {
        "code": "persona_reuse_conflict",
        "message": (
            "A selected persona is no longer available. Review the persona "
            "choices and try again."
        ),
    }
    assert gateway.calls == 0


def test_localization_draft_api_preserves_preparation_failure_before_gateway(
    localization_database,
):
    app, ids = localization_database
    gateway = LocalizationStubGateway(localization_full_draft_payload())
    app.extensions["ai_authoring_gateway"] = gateway
    payload = localization_draft_request_payload(ids)
    payload["source_content_id"] = str(uuid4())

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            f"/api/adventures/{ids['source']}/localization/draft",
            json=payload,
        )

    assert response.status_code == 409
    assert response.get_json()["code"] == "source_content_mismatch"
    assert gateway.calls == 0


def test_localization_draft_api_hides_gateway_failures(
    localization_database,
):
    class FailingGateway:
        def generate(self, **_kwargs):
            raise RuntimeError("PRIVATE provider account detail")

    app, ids = localization_database
    app.extensions["ai_authoring_gateway"] = FailingGateway()

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            f"/api/adventures/{ids['source']}/localization/draft",
            json=localization_draft_request_payload(ids),
        )

    assert response.status_code == 502
    assert response.get_json() == {
        "code": "localization_generation_failed",
        "message": (
            "The AI could not produce a valid localized draft. "
            "Please try again."
        ),
    }
    assert "PRIVATE" not in response.get_data(as_text=True)


def localization_scene_refinement_result():
    scene = deepcopy(localization_full_draft_payload()["scenes"][1])
    scene["goal"] = "Conferma con precisione il nuovo indirizzo."
    return {
        "summary": "The scene goal is now more precise.",
        "scene": scene,
    }


def test_localization_draft_refinement_api_is_admin_only(
    localization_database,
):
    app, ids = localization_database
    payload = localization_draft_refinement_request_payload(ids)

    with app.test_client() as client:
        anonymous = client.post(
            f"/api/adventures/{ids['source']}/localization/draft/refine",
            json=payload,
        )
    g.pop("_login_user", None)
    with app.test_client() as client:
        log_in(client, ids["learner"])
        learner = client.post(
            f"/api/adventures/{ids['source']}/localization/draft/refine",
            json=payload,
        )

    assert anonymous.status_code == 401
    assert learner.status_code == 403


def test_localization_draft_refinement_api_returns_read_only_proposal(
    localization_database,
    caplog,
):
    app, ids = localization_database
    gateway = LocalizationStubGateway(localization_scene_refinement_result())
    app.extensions["ai_authoring_gateway"] = gateway
    before = (
        db.session.query(Adventure).count(),
        db.session.query(Scene).count(),
        db.session.query(Persona).count(),
    )

    caplog.set_level("INFO", logger="security.audit")
    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            f"/api/adventures/{ids['source']}/localization/draft/refine",
            json=localization_draft_refinement_request_payload(ids),
        )

    assert response.status_code == 200
    body = response.get_json()
    assert body["authoring_provenance"]["operation"] == (
        "apply_section_refinement"
    )
    assert body["summary"] == "The scene goal is now more precise."
    assert [change["path"] for change in body["changes"]] == [
        "scenes.find-courier.goal"
    ]
    assert body["proposed_draft"]["scenes"][1]["goal"] == (
        "Conferma con precisione il nuovo indirizzo."
    )
    assert gateway.calls == 1
    assert f'"target": "adventure:{ids["source"]}"' in caplog.text
    assert '"success": true' in caplog.text
    assert before == (
        db.session.query(Adventure).count(),
        db.session.query(Scene).count(),
        db.session.query(Persona).count(),
    )


def test_localization_draft_refinement_api_rejects_invalid_current_draft_before_gateway(
    localization_database,
):
    app, ids = localization_database
    gateway = LocalizationStubGateway(localization_scene_refinement_result())
    app.extensions["ai_authoring_gateway"] = gateway
    payload = localization_draft_refinement_request_payload(ids)
    payload["draft"]["adventure"]["complexity"] = "complex"

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            f"/api/adventures/{ids['source']}/localization/draft/refine",
            json=payload,
        )

    assert response.status_code == 400
    assert response.get_json()["errors"] == [{
        "path": "draft",
        "message": (
            "The current localized draft is inconsistent with the approved "
            "plan."
        ),
        "type": "value_error",
    }]
    assert gateway.calls == 0


def test_localization_draft_refinement_api_rejects_stale_reuse_before_gateway(
    localization_database,
):
    app, ids = localization_database
    gateway = LocalizationStubGateway(localization_scene_refinement_result())
    app.extensions["ai_authoring_gateway"] = gateway

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            f"/api/adventures/{ids['source']}/localization/draft/refine",
            json=localization_draft_refinement_request_payload(
                ids,
                reused_persona_id=ids["retired_target"],
            ),
        )

    assert response.status_code == 409
    assert response.get_json()["code"] == "persona_reuse_conflict"
    assert gateway.calls == 0


def test_localization_draft_refinement_api_rejects_invalid_plan_before_gateway(
    localization_database,
):
    app, ids = localization_database
    gateway = LocalizationStubGateway(localization_scene_refinement_result())
    app.extensions["ai_authoring_gateway"] = gateway
    payload = localization_draft_refinement_request_payload(ids)
    payload["project"]["plan"]["proposed_outline"]["complexity"] = "complex"

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            f"/api/adventures/{ids['source']}/localization/draft/refine",
            json=payload,
        )

    assert response.status_code == 400
    assert response.get_json()["errors"][0]["path"] == "project.plan"
    assert gateway.calls == 0


def test_localization_draft_refinement_api_preserves_preparation_failure(
    localization_database,
):
    app, ids = localization_database
    gateway = LocalizationStubGateway(localization_scene_refinement_result())
    app.extensions["ai_authoring_gateway"] = gateway
    payload = localization_draft_refinement_request_payload(ids)
    payload["source_content_id"] = str(uuid4())

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            f"/api/adventures/{ids['source']}/localization/draft/refine",
            json=payload,
        )

    assert response.status_code == 409
    assert response.get_json()["code"] == "source_content_mismatch"
    assert gateway.calls == 0


def test_localization_draft_refinement_api_reports_no_change_safely(
    localization_database,
):
    app, ids = localization_database
    current_scene = localization_full_draft_payload()["scenes"][1]
    gateway = LocalizationStubGateway({
        "summary": "No material change was needed.",
        "scene": current_scene,
    })
    app.extensions["ai_authoring_gateway"] = gateway

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            f"/api/adventures/{ids['source']}/localization/draft/refine",
            json=localization_draft_refinement_request_payload(ids),
        )

    assert response.status_code == 502
    assert response.get_json()["reason"] == (
        "The refinement did not change the selected section"
    )
    assert gateway.calls == 1


def test_localization_draft_refinement_api_hides_gateway_failures(
    localization_database,
):
    class FailingGateway:
        def generate(self, **_kwargs):
            raise RuntimeError("PRIVATE provider account detail")

    app, ids = localization_database
    app.extensions["ai_authoring_gateway"] = FailingGateway()

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            f"/api/adventures/{ids['source']}/localization/draft/refine",
            json=localization_draft_refinement_request_payload(ids),
        )

    assert response.status_code == 502
    assert response.get_json() == {
        "code": "localization_generation_failed",
        "message": (
            "The AI could not produce a valid localization refinement."
        ),
        "reason": "The localization model could not refine the draft",
    }
    assert "PRIVATE" not in response.get_data(as_text=True)


def test_localization_draft_refinement_api_hides_gateway_localization_error(
    localization_database,
):
    class FailingGateway:
        def generate(self, **_kwargs):
            raise ai_localizer.LocalizationGenerationError(
                "PRIVATE provider account detail"
            )

    app, ids = localization_database
    app.extensions["ai_authoring_gateway"] = FailingGateway()

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            f"/api/adventures/{ids['source']}/localization/draft/refine",
            json=localization_draft_refinement_request_payload(ids),
        )

    assert response.status_code == 502
    assert response.get_json()["reason"] == (
        "The localization model could not refine the draft"
    )
    assert "PRIVATE" not in response.get_data(as_text=True)


def test_localization_refinement_api_rejects_invalid_current_plan_before_gateway(
    localization_database,
):
    app, ids = localization_database
    current_plan = localization_plan_payload()
    current_plan["proposed_outline"]["complexity"] = "complex"
    proposed_plan = deepcopy(current_plan)
    proposed_plan["preserved_elements"].append("A proposed change.")
    gateway = LocalizationStubGateway({
        "summary": "Changed the plan.",
        "proposed_plan": proposed_plan,
    })
    app.extensions["ai_authoring_gateway"] = gateway
    payload = localization_outline_request_payload(ids, plan=current_plan)
    payload["feedback"] = "Improve the adaptation."

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            f"/api/adventures/{ids['source']}/localization/outline/refine",
            json=payload,
        )

    assert response.status_code == 400
    assert response.get_json()["errors"] == [{
        "path": "project.plan",
        "message": (
            "The current localization plan is inconsistent with the source."
        ),
        "type": "value_error",
    }]
    assert gateway.calls == 0


def test_localization_refinement_api_returns_proposal_and_keeps_project_unchanged(
    localization_database,
):
    app, ids = localization_database
    current_plan = localization_plan_payload()
    current_plan["proposed_outline"]["personas"][0][
        "reuse_candidate_ids"
    ] = [ids["reusable"]]
    proposed_plan = deepcopy(current_plan)
    proposed_plan["preserved_elements"].append(
        "The final correction remains collaborative."
    )
    gateway = LocalizationStubGateway({
        "summary": "Made the collaborative resolution explicit.",
        "proposed_plan": proposed_plan,
    })
    app.extensions["ai_authoring_gateway"] = gateway
    payload = localization_outline_request_payload(ids, plan=current_plan)
    payload["feedback"] = "Make the collaborative ending explicit."
    submitted_project = deepcopy(payload["project"])

    with app.test_client() as client:
        log_in(client, ids["admin"])
        response = client.post(
            f"/api/adventures/{ids['source']}/localization/outline/refine",
            json=payload,
        )

    assert response.status_code == 200
    data = response.get_json()
    assert data["authoring_provenance"]["operation"] == (
        "apply_plan_refinement"
    )
    assert data["summary"] == "Made the collaborative resolution explicit."
    assert data["changes"][0]["path"] == "plan.preserved_elements"
    assert data["proposed_plan"] == proposed_plan
    assert payload["project"] == submitted_project
    assert data["persona_reuse_suggestions"]["pasticceria-owner"][0][
        "persona_id"
    ] == ids["reusable"]

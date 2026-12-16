from __future__ import annotations

import json
from uuid import UUID, uuid4

import pytest
from flask import Flask
from pydantic import ValidationError

from src.adventures import ai_localizer
from src.adventures.ai_localizer import LocalizationBrief
from src.models import Adventure, Persona, Scene, db


SOURCE_PERSONA_ONE = "10000000-0000-4000-8000-000000000001"
SOURCE_PERSONA_TWO = "10000000-0000-4000-8000-000000000002"


@pytest.fixture
def localization_database():
    app = Flask(__name__)
    app.config.update(
        SQLALCHEMY_DATABASE_URI="sqlite://",
        TESTING=True,
    )
    db.init_app(app)

    with app.app_context():
        db.create_all()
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
        db.session.add_all([owner, driver, reusable, retired_target])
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
            "source": source.adventure_id,
            "source_content_id": str(source.content_id),
            "source_family_id": source.family_id,
            "reusable": reusable.persona_id,
            "retired_target": retired_target.persona_id,
        }

        yield app, ids

        db.session.remove()
        db.drop_all()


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

    serialized = json.dumps(context.source.model_dump(mode="json"))
    for forbidden in (
        "image_url",
        "poster",
        "persona_id",
        "student_id",
        "CEFR",
        "progress",
        "evaluation",
    ):
        assert forbidden not in serialized
    assert "Do not reveal the final address." in serialized
    assert before == (
        db.session.query(Adventure).count(),
        db.session.query(Persona).count(),
        db.session.query(Scene).count(),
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

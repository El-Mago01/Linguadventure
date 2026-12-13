from copy import deepcopy
from types import SimpleNamespace

import pytest
from pydantic import ValidationError


def brief_payload():
    return {
        "target_locale": "pt-PT",
        "authoring_locale": "en-GB",
        "complexity": "moderate",
        "premise": "A bakery has misplaced a birthday-cake order.",
    }


def outline_payload():
    return {
        "title": "The Missing Cake Order",
        "summary": "Trace a missing order through Porto.",
        "objectives": ["Ask about dates"],
        "setting": "A bakery in Porto",
        "tone": "Friendly and realistic",
        "complexity": "moderate",
        "complexity_rationale": "Two connected clues must be followed.",
        "estimated_minutes": 20,
        "personas": [
            {
                "proposal_key": "bakery-owner",
                "name_or_role": "Bakery owner",
                "narrative_role": "Helps trace the order",
                "description": "Friendly and practical",
                "reuse_candidate_ids": [7],
            },
            {
                "proposal_key": "delivery-driver",
                "name_or_role": "Delivery driver",
                "narrative_role": "Provides the final clue",
                "description": "Busy but helpful",
                "reuse_candidate_ids": [],
            },
        ],
        "scenes": [
            {
                "scene_key": "bakery-counter",
                "title": "At the counter",
                "story_purpose": "Discover the missing order",
                "learning_purpose": "Ask about dates",
                "goal": "Find the receipt",
                "persona_keys": ["bakery-owner"],
                "transition": "The receipt names a driver",
            },
            {
                "scene_key": "delivery-van",
                "title": "At the delivery van",
                "story_purpose": "Locate the cake",
                "learning_purpose": "Ask for clarification",
                "goal": "Confirm the delivery address",
                "persona_keys": ["delivery-driver"],
                "transition": "The correct address is found",
            },
        ],
        "ending": "A replacement cake is arranged.",
        "assumptions": [],
    }


def project_payload():
    return {
        "brief": brief_payload(),
        "outline": outline_payload(),
        "persona_resolutions": [
            {
                "proposal_key": "bakery-owner",
                "mode": "reuse",
                "persona_id": 7,
            },
            {
                "proposal_key": "delivery-driver",
                "mode": "create",
            },
        ],
    }


def full_draft_payload():
    return {
        "adventure": {
            "title": "The Missing Cake Order",
            "complexity": "moderate",
            "minutes": 20,
            "setting": "A bakery and nearby delivery van in Porto",
            "description": "Trace a misplaced cake order.",
            "intro": "Your cake order cannot be found.",
            "objectives": "Ask about dates\nAsk for clarification",
            "story_outline": "Check the receipt\nFind the delivery driver",
            "cliff_hanger": "The celebration can continue.",
        },
        "new_personas": [
            {
                "proposal_key": "delivery-driver",
                "first_name": "Rui",
                "last_name": "Costa",
                "nationality": "Portuguese",
                "description": "A busy but helpful delivery driver",
                "gender": "male",
                "age": 31,
                "role": "Delivery driver",
            }
        ],
        "scenes": [
            {
                "scene_key": "bakery-counter",
                "persona_key": "bakery-owner",
                "title": "At the counter",
                "situation": "The order is missing.",
                "goal": "Find the receipt.",
                "steps": "Greet the learner.\nAsk for the collection date.",
                "location": "Porto bakery",
                "intro": "You approach the bakery counter.",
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
                "intro": "The delivery driver checks the paperwork.",
                "learning_focus": "Clarification and addresses",
                "vocabulary": "morada, rua, entrega",
                "grammar": "Question forms",
                "must": "The wrong address is revealed.",
                "must_not": "Do not blame the learner.",
                "exit": "A replacement is agreed.",
                "ending": "The celebration can continue.",
            },
        ],
        "assumptions": [],
    }


class StubGateway:
    def __init__(self, result):
        self.result = result
        self.payload = None

    def generate(self, *, payload, **_kwargs):
        self.payload = payload
        return self.result


def reusable_persona(status="published", target_locale="pt-PT"):
    return SimpleNamespace(
        persona_id=7,
        first_name="Sofia",
        last_name="Silva",
        nationality="Portuguese",
        description="Helpful bakery owner",
        gender="female",
        age=35,
        role="Bakery owner",
        target_locale=target_locale,
        status=status,
    )


def test_full_draft_project_requires_one_resolution_per_persona():
    from src.adventures.ai_creator import FullDraftProject

    payload = project_payload()
    payload["persona_resolutions"].pop()

    with pytest.raises(ValidationError, match="persona resolutions"):
        FullDraftProject.model_validate(payload)


def test_full_draft_generation_preserves_outline_and_resolution_boundaries():
    from src.adventures.ai_creator import FullDraftProject, FullDraftService

    gateway = StubGateway(full_draft_payload())
    result = FullDraftService(gateway).generate(
        FullDraftProject.model_validate(project_payload()),
        [reusable_persona()],
    )

    assert result.adventure.complexity == "moderate"
    assert [scene.scene_key for scene in result.scenes] == [
        "bakery-counter",
        "delivery-van",
    ]
    assert [persona.proposal_key for persona in result.new_personas] == [
        "delivery-driver"
    ]
    assert gateway.payload["reused_personas"][0]["persona_id"] == 7
    assert "current_level" not in str(gateway.payload)
    assert "CEFR" not in str(gateway.payload)


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (lambda draft: draft["adventure"].update(complexity="complex"), "complexity"),
        (lambda draft: draft["scenes"].reverse(), "scene"),
        (
            lambda draft: draft["new_personas"][0].update(
                proposal_key="bakery-owner"
            ),
            "persona",
        ),
        (
            lambda draft: draft["scenes"][0].update(
                persona_key="delivery-driver"
            ),
            "persona",
        ),
    ],
)
def test_full_draft_generation_rejects_output_drift(mutation, message):
    from src.adventures.ai_creator import (
        AuthoringGenerationError,
        FullDraftProject,
        FullDraftService,
    )

    draft = deepcopy(full_draft_payload())
    mutation(draft)

    with pytest.raises(AuthoringGenerationError, match=message):
        FullDraftService(StubGateway(draft)).generate(
            FullDraftProject.model_validate(project_payload()),
            [reusable_persona()],
        )


@pytest.mark.parametrize("status,target_locale", [("retired", "pt-PT"), ("published", "it-IT")])
def test_full_draft_generation_rejects_stale_reused_persona(status, target_locale):
    from src.adventures.ai_creator import (
        AuthoringConflictError,
        FullDraftProject,
        FullDraftService,
    )

    with pytest.raises(AuthoringConflictError):
        FullDraftService(StubGateway(full_draft_payload())).generate(
            FullDraftProject.model_validate(project_payload()),
            [reusable_persona(status=status, target_locale=target_locale)],
        )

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
                "portrait_description": (
                    "Wearing a delivery jacket beside the van's open side "
                    "door, viewed from the customer's conversational perspective."
                ),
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


def four_bank_outline_payload():
    outline = outline_payload()
    outline.update(
        summary="Visit four banks to trace a delayed transfer.",
        setting="Four different banks in Porto",
        complexity_rationale=(
            "Four related enquiries must be compared before choosing a solution."
        ),
        personas=[
            {
                "proposal_key": f"bank-{number}-employee",
                "name_or_role": f"Bank {number} employee",
                "narrative_role": f"Handles the enquiry at bank {number}",
                "description": f"A distinct employee working only at bank {number}",
                "reuse_candidate_ids": [],
            }
            for number in range(1, 5)
        ],
        scenes=[
            {
                "scene_key": f"bank-{number}-visit",
                "title": f"Visit bank {number}",
                "story_purpose": f"Collect clue {number} about the transfer",
                "learning_purpose": "Explain a banking problem and ask follow-up questions",
                "goal": f"Obtain the relevant information from bank {number}",
                "persona_keys": [f"bank-{number}-employee"],
                "transition": (
                    f"The answer points to bank {number + 1}"
                    if number < 4
                    else "Compare the four answers"
                ),
            }
            for number in range(1, 5)
        ],
        ending="The learner identifies where the transfer was delayed.",
    )
    return outline


class StubGateway:
    def __init__(self, result):
        self.results = result if isinstance(result, list) else [result]
        self.payload = None
        self.payloads = []
        self.output_schema = None
        self.system_prompt = None

    def generate(self, *, payload, output_schema=None, system_prompt=None, **_kwargs):
        self.payload = payload
        self.payloads.append(payload)
        self.output_schema = output_schema
        self.system_prompt = system_prompt
        return self.results.pop(0)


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
    assert gateway.payload["persona_catalog"] == [{
        "persona_id": 7,
        "display_name": "Sofia Silva",
        "role": "Bakery owner",
        "description": "Helpful bakery owner",
        "nationality": "Portuguese",
        "status": "published",
    }]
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


def test_full_draft_generation_rejects_new_persona_name_in_catalog():
    from src.adventures.ai_creator import (
        AuthoringGenerationError,
        FullDraftProject,
        FullDraftService,
    )

    draft = deepcopy(full_draft_payload())
    draft["new_personas"][0].update(
        first_name="  SOFIA ",
        last_name="silva",
    )

    with pytest.raises(AuthoringGenerationError, match="persona name already exists"):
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


def refinement_request_payload(scope=None, draft=None):
    return {
        "project": project_payload(),
        "draft": draft or full_draft_payload(),
        "scope": scope or {"type": "adventure"},
        "feedback": "Make this section clearer and less rushed.",
    }


def refinement_result(field, section):
    return {
        "summary": "The selected section is clearer and better paced.",
        field: section,
    }


@pytest.mark.parametrize(
    "scope",
    [
        {"type": "scene"},
        {"type": "adventure", "key": "not-allowed"},
        {"type": "scene", "key": "unknown-scene"},
        {"type": "persona", "key": "bakery-owner"},
    ],
)
def test_refinement_request_rejects_invalid_scope_target(scope):
    from src.adventures.ai_creator import DraftRefinementRequest

    with pytest.raises(ValidationError):
        DraftRefinementRequest.model_validate(refinement_request_payload(scope))


@pytest.mark.parametrize(
    ("scope", "result_field", "section_key", "mutation", "expected_path"),
    [
        (
            {"type": "adventure"},
            "adventure",
            "adventure",
            lambda section: section.update(
                description="A clearer search for the cake order."
            ),
            "adventure.description",
        ),
        (
            {"type": "scene", "key": "delivery-van"},
            "scene",
            "scene",
            lambda section: section.update(
                goal="Confirm the address and agree on a careful recovery plan."
            ),
            "scenes.delivery-van.goal",
        ),
        (
            {"type": "persona", "key": "delivery-driver"},
            "persona",
            "persona",
            lambda section: section.update(
                description="A calm, methodical, and helpful delivery driver"
            ),
            "new_personas.delivery-driver.description",
        ),
    ],
)
def test_refinement_service_returns_server_computed_scoped_change(
    scope,
    result_field,
    section_key,
    mutation,
    expected_path,
):
    from src.adventures.ai_creator import (
        DraftRefinementRequest,
        DraftRefinementService,
    )

    draft = full_draft_payload()
    if section_key == "adventure":
        proposed_section = deepcopy(draft["adventure"])
    elif section_key == "scene":
        proposed_section = deepcopy(draft["scenes"][1])
    else:
        proposed_section = deepcopy(draft["new_personas"][0])
    mutation(proposed_section)
    gateway = StubGateway(refinement_result(result_field, proposed_section))

    result = DraftRefinementService(gateway).refine(
        DraftRefinementRequest.model_validate(refinement_request_payload(scope)),
        [reusable_persona()],
    )

    assert result.summary == "The selected section is clearer and better paced."
    assert len(result.changes) == 1
    assert result.changes[0].path == expected_path
    assert result.changes[0].before != result.changes[0].after
    assert gateway.payload["scope"] == scope
    assert gateway.payload["feedback"] == (
        "Make this section clearer and less rushed."
    )
    assert set(gateway.payload["selected_section"]) == set(proposed_section)
    assert "current_level" not in str(gateway.payload)
    assert "CEFR" not in str(gateway.payload)


@pytest.mark.parametrize(
    ("scope", "field", "section", "mutation", "message"),
    [
        (
            {"type": "adventure"},
            "adventure",
            lambda: deepcopy(full_draft_payload()["adventure"]),
            lambda section: section.update(complexity="complex"),
            "complexity",
        ),
        (
            {"type": "scene", "key": "delivery-van"},
            "scene",
            lambda: deepcopy(full_draft_payload()["scenes"][1]),
            lambda section: section.update(scene_key="different-scene"),
            "scene key",
        ),
        (
            {"type": "scene", "key": "delivery-van"},
            "scene",
            lambda: deepcopy(full_draft_payload()["scenes"][1]),
            lambda section: section.update(persona_key="bakery-owner"),
            "persona",
        ),
        (
            {"type": "persona", "key": "delivery-driver"},
            "persona",
            lambda: deepcopy(full_draft_payload()["new_personas"][0]),
            lambda section: section.update(proposal_key="different-persona"),
            "proposal key",
        ),
    ],
)
def test_refinement_service_rejects_changed_section_identity(
    scope,
    field,
    section,
    mutation,
    message,
):
    from src.adventures.ai_creator import (
        AuthoringGenerationError,
        DraftRefinementRequest,
        DraftRefinementService,
    )

    proposed_section = section()
    mutation(proposed_section)

    with pytest.raises(AuthoringGenerationError, match=message):
        DraftRefinementService(
            StubGateway(refinement_result(field, proposed_section))
        ).refine(
            DraftRefinementRequest.model_validate(
                refinement_request_payload(scope)
            ),
            [reusable_persona()],
        )


def test_refinement_service_rejects_proposal_without_changes():
    from src.adventures.ai_creator import (
        AuthoringGenerationError,
        DraftRefinementRequest,
        DraftRefinementService,
    )

    with pytest.raises(AuthoringGenerationError, match="did not change"):
        DraftRefinementService(
            StubGateway(refinement_result(
                "adventure", full_draft_payload()["adventure"]
            ))
        ).refine(
            DraftRefinementRequest.model_validate(refinement_request_payload()),
            [reusable_persona()],
        )


def test_persona_refinement_retries_name_collision_and_returns_unique_name():
    from src.adventures.ai_creator import (
        DraftRefinementRequest,
        DraftRefinementService,
    )

    colliding = deepcopy(full_draft_payload()["new_personas"][0])
    colliding.update(first_name="Sofia", last_name="Silva")
    corrected = deepcopy(colliding)
    corrected.update(first_name="Ines", last_name="Matos")
    gateway = StubGateway([
        refinement_result("persona", colliding),
        refinement_result("persona", corrected),
    ])

    result = DraftRefinementService(gateway).refine(
        DraftRefinementRequest.model_validate(refinement_request_payload({
            "type": "persona",
            "key": "delivery-driver",
        })),
        [reusable_persona()],
    )

    assert result.proposed_draft.new_personas[0].first_name == "Ines"
    assert result.proposed_draft.new_personas[0].last_name == "Matos"
    assert len(gateway.payloads) == 2
    assert gateway.payloads[1]["validation_feedback"] == {
        "code": "persona_name_collision",
        "rejected_name": "Sofia Silva",
        "instruction": (
            "Generate a different full name that is not used by an existing "
            "or newly generated persona."
        ),
    }


def test_persona_refinement_reports_ai_failure_after_two_name_collisions():
    from src.adventures.ai_creator import (
        AuthoringGenerationError,
        DraftRefinementRequest,
        DraftRefinementService,
    )

    colliding = deepcopy(full_draft_payload()["new_personas"][0])
    colliding.update(first_name="Sofia", last_name="Silva")

    with pytest.raises(
        AuthoringGenerationError,
        match="AI proposed an existing persona name twice",
    ):
        DraftRefinementService(StubGateway([
            refinement_result("persona", colliding),
            refinement_result("persona", colliding),
        ])).refine(
            DraftRefinementRequest.model_validate(refinement_request_payload({
                "type": "persona",
                "key": "delivery-driver",
            })),
            [reusable_persona()],
        )


def test_persona_refinement_allows_incremental_repair_of_legacy_collisions():
    from src.adventures.ai_creator import (
        DraftRefinementRequest,
        DraftRefinementService,
    )

    project = project_payload()
    project["persona_resolutions"][0] = {
        "proposal_key": "bakery-owner",
        "mode": "create",
    }
    draft = full_draft_payload()
    draft["new_personas"].insert(0, {
        "proposal_key": "bakery-owner",
        "first_name": "Sofia",
        "last_name": "Silva",
        "nationality": "Portuguese",
        "description": "A helpful bakery owner",
        "gender": "female",
        "age": 35,
        "role": "Bakery owner",
    })
    request_payload = refinement_request_payload(
        {"type": "persona", "key": "delivery-driver"},
        draft,
    )
    request_payload["project"] = project
    corrected = deepcopy(draft["new_personas"][1])
    corrected.update(first_name="Teresa", last_name="Nunes")
    gateway = StubGateway(refinement_result("persona", corrected))

    result = DraftRefinementService(gateway).refine(
        DraftRefinementRequest.model_validate(request_payload),
        [reusable_persona()],
    )

    assert result.proposed_draft.new_personas[0].first_name == "Sofia"
    assert result.proposed_draft.new_personas[1].first_name == "Teresa"
    assert len(gateway.payloads) == 1


def test_outline_revision_can_add_four_distinct_bank_employees_and_scenes():
    from src.adventures.ai_creator import (
        OutlineRevisionRequest,
        OutlineRevisionService,
    )

    gateway = StubGateway({
        "summary": "Each bank now has its own employee and scene.",
        "outline": four_bank_outline_payload(),
    })

    result = OutlineRevisionService(gateway).revise(
        OutlineRevisionRequest.model_validate({
            "project": project_payload(),
            "draft": full_draft_payload(),
            "feedback": (
                "Visit four different banks and use a distinct employee at each bank."
            ),
        }),
        [reusable_persona()],
    )

    assert len(result.proposed_outline.personas) == 4
    assert len(result.proposed_outline.scenes) == 4
    assert {scene.persona_keys[0] for scene in result.proposed_outline.scenes} == {
        "bank-1-employee",
        "bank-2-employee",
        "bank-3-employee",
        "bank-4-employee",
    }
    changed_paths = {change.path for change in result.changes}
    assert "personas.bank-1-employee" in changed_paths
    assert "scenes.bank-4-visit" in changed_paths
    assert gateway.payload["feedback"].startswith("Visit four different banks")
    assert "current_level" not in str(gateway.payload)
    assert "CEFR" not in str(gateway.payload)


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (
            lambda outline: outline.update(complexity="complex"),
            "complexity",
        ),
        (
            lambda outline: outline["personas"][0].update(
                reuse_candidate_ids=[999]
            ),
            "persona reference",
        ),
    ],
)
def test_outline_revision_rejects_invalid_structural_proposal(mutation, message):
    from src.adventures.ai_creator import (
        AuthoringGenerationError,
        OutlineRevisionRequest,
        OutlineRevisionService,
    )

    proposed = four_bank_outline_payload()
    mutation(proposed)

    with pytest.raises(AuthoringGenerationError, match=message):
        OutlineRevisionService(StubGateway({
            "summary": "A revised structure.",
            "outline": proposed,
        })).revise(
            OutlineRevisionRequest.model_validate({
                "project": project_payload(),
                "draft": full_draft_payload(),
                "feedback": "Use four distinct employees.",
            }),
            [reusable_persona()],
        )


def test_outline_revision_rejects_proposal_without_changes():
    from src.adventures.ai_creator import (
        AuthoringGenerationError,
        OutlineRevisionRequest,
        OutlineRevisionService,
    )

    with pytest.raises(AuthoringGenerationError, match="did not change"):
        OutlineRevisionService(StubGateway({
            "summary": "No structural changes were needed.",
            "outline": outline_payload(),
        })).revise(
            OutlineRevisionRequest.model_validate({
                "project": project_payload(),
                "draft": full_draft_payload(),
                "feedback": "Use four distinct employees.",
            }),
            [reusable_persona()],
        )

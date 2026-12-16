"""Validated contracts and read-only preparation for adventure localization."""

from __future__ import annotations

from typing import Annotated, Self
from uuid import UUID

from pydantic import Field, ValidationError, model_validator
from sqlalchemy.exc import SQLAlchemyError

from src.adventures.ai_creator import (
    AdventureComplexity,
    AdventureOutline,
    AuthoringModel,
    ContentLocale,
    PersonaResolution,
    StableKey,
)
from src.adventures.locale_registry import legacy_language_for_locale


PlanText = Annotated[str, Field(min_length=1, max_length=2_000)]


class LocalizationBrief(AuthoringModel):
    target_locale: ContentLocale
    authoring_locale: ContentLocale = "en-GB"
    destination: Annotated[str, Field(max_length=500)] = ""
    must_preserve: Annotated[str, Field(max_length=2_000)] = ""
    adaptation_direction: Annotated[str, Field(max_length=2_000)] = ""
    prohibited_content: Annotated[str, Field(max_length=2_000)] = ""


class CulturalAdaptation(AuthoringModel):
    source_element: PlanText
    localized_element: PlanText
    rationale: PlanText


class LocalizationPersonaMapping(AuthoringModel):
    target_persona_key: StableKey
    source_persona_content_id: UUID | None = None
    adaptation_rationale: PlanText


class LocalizationSceneMapping(AuthoringModel):
    target_scene_key: StableKey
    source_scene_keys: Annotated[list[StableKey], Field(min_length=1)]
    adaptation_rationale: PlanText


class LocalizationPlan(AuthoringModel):
    preserved_elements: Annotated[list[PlanText], Field(min_length=1)]
    cultural_adaptations: list[CulturalAdaptation] = Field(default_factory=list)
    persona_mappings: Annotated[
        list[LocalizationPersonaMapping], Field(min_length=1)
    ]
    scene_mappings: Annotated[
        list[LocalizationSceneMapping], Field(min_length=1)
    ]
    assumptions: list[Annotated[str, Field(min_length=1, max_length=500)]] = (
        Field(default_factory=list)
    )
    proposed_outline: AdventureOutline

    @model_validator(mode="after")
    def mappings_match_outline(self) -> Self:
        proposed_persona_keys = {
            persona.proposal_key for persona in self.proposed_outline.personas
        }
        mapped_persona_keys = [
            mapping.target_persona_key for mapping in self.persona_mappings
        ]
        if (
            len(mapped_persona_keys) != len(set(mapped_persona_keys))
            or set(mapped_persona_keys) != proposed_persona_keys
        ):
            raise ValueError(
                "localization plan requires exactly one mapping per proposed persona"
            )

        mapped_source_personas = [
            mapping.source_persona_content_id
            for mapping in self.persona_mappings
            if mapping.source_persona_content_id is not None
        ]
        if len(mapped_source_personas) != len(set(mapped_source_personas)):
            raise ValueError("a source persona can be mapped only once")

        proposed_scene_keys = {
            scene.scene_key for scene in self.proposed_outline.scenes
        }
        mapped_scene_keys = [
            mapping.target_scene_key for mapping in self.scene_mappings
        ]
        if (
            len(mapped_scene_keys) != len(set(mapped_scene_keys))
            or set(mapped_scene_keys) != proposed_scene_keys
        ):
            raise ValueError(
                "localization plan requires exactly one mapping per proposed scene"
            )
        return self


class LocalizationProject(AuthoringModel):
    brief: LocalizationBrief
    plan: LocalizationPlan | None = None
    persona_resolutions: list[PersonaResolution] = Field(default_factory=list)

    @model_validator(mode="after")
    def decisions_match_plan(self) -> Self:
        if self.plan is None:
            if self.persona_resolutions:
                raise ValueError("persona decisions require a localization plan")
            return self

        if not self.persona_resolutions:
            return self

        expected = {
            persona.proposal_key
            for persona in self.plan.proposed_outline.personas
        }
        actual = [
            resolution.proposal_key for resolution in self.persona_resolutions
        ]
        if len(actual) != len(set(actual)) or set(actual) != expected:
            raise ValueError(
                "persona decisions must be empty or contain exactly one "
                "decision per proposed persona"
            )
        return self


class LocalizationSourcePersona(AuthoringModel):
    content_id: UUID
    first_name: Annotated[str, Field(min_length=1, max_length=100)]
    last_name: Annotated[str, Field(max_length=100)] = ""
    nationality: Annotated[str, Field(max_length=100)] = ""
    description: Annotated[str, Field(min_length=1, max_length=400)]
    gender: Annotated[str, Field(min_length=1, max_length=100)]
    age: Annotated[int, Field(ge=4, le=130)]
    role: Annotated[str, Field(min_length=1, max_length=2_000)]
    portrait_description: Annotated[str, Field(max_length=2_000)] = ""


class LocalizationSourceScene(AuthoringModel):
    scene_key: StableKey
    persona_content_id: UUID
    title: Annotated[str, Field(min_length=1, max_length=150)]
    situation: Annotated[str, Field(max_length=4_000)] = ""
    goal: Annotated[str, Field(max_length=4_000)] = ""
    steps: Annotated[str, Field(min_length=1, max_length=8_000)]
    location: Annotated[str, Field(max_length=100)] = ""
    intro: Annotated[str, Field(max_length=4_000)] = ""
    learning_focus: Annotated[str, Field(max_length=4_000)] = ""
    vocabulary: Annotated[str, Field(max_length=400)] = ""
    grammar: Annotated[str, Field(max_length=400)] = ""
    must: Annotated[str, Field(max_length=400)] = ""
    must_not: Annotated[str, Field(max_length=400)] = ""
    exit: Annotated[str, Field(max_length=400)] = ""
    ending: Annotated[str, Field(max_length=400)] = ""


class LocalizationSourceSnapshot(AuthoringModel):
    content_id: UUID
    target_locale: ContentLocale
    authoring_locale: ContentLocale
    title: Annotated[str, Field(min_length=1, max_length=100)]
    complexity: AdventureComplexity
    minutes: Annotated[int, Field(ge=1, le=120)]
    setting: Annotated[str, Field(max_length=200)] = ""
    description: Annotated[str, Field(max_length=200)] = ""
    intro: Annotated[str, Field(max_length=200)] = ""
    objectives: Annotated[str, Field(max_length=200)] = ""
    story_outline: Annotated[str, Field(max_length=500)] = ""
    cliff_hanger: Annotated[str, Field(max_length=200)] = ""
    personas: Annotated[list[LocalizationSourcePersona], Field(min_length=1)]
    scenes: Annotated[list[LocalizationSourceScene], Field(min_length=1)]


class LocalizationPersonaCandidate(AuthoringModel):
    persona_id: Annotated[int, Field(ge=1)]
    display_name: Annotated[str, Field(min_length=1, max_length=201)]
    role: Annotated[str, Field(min_length=1, max_length=2_000)]
    status: Annotated[str, Field(pattern=r"^(draft|review|published)$")]


class LocalizationContext(AuthoringModel):
    source: LocalizationSourceSnapshot
    reuse_candidates: list[LocalizationPersonaCandidate]


class LocalizationPreparationError(RuntimeError):
    """A source cannot safely proceed to localization."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int,
        existing_adventure_id: int | None = None,
    ):
        self.code = code
        self.status_code = status_code
        self.existing_adventure_id = existing_adventure_id
        super().__init__(message)

    def payload(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "code": self.code,
            "message": str(self),
        }
        if self.existing_adventure_id is not None:
            payload.update({
                "existing_adventure_id": self.existing_adventure_id,
                "redirect_url": (
                    f"/admin/adventures/{self.existing_adventure_id}/edit"
                ),
            })
        return payload


class LocalizationPlanError(ValueError):
    """A proposed localization violates trusted source invariants."""


class LocalizationPreparationService:
    """Construct the trusted, read-only context used by localization calls."""

    @staticmethod
    def _error(code: str, message: str, status_code: int):
        raise LocalizationPreparationError(
            code,
            message,
            status_code=status_code,
        )

    @classmethod
    def prepare(
        cls,
        *,
        source_id: int,
        expected_content_id: UUID | str,
        brief: LocalizationBrief,
    ) -> LocalizationContext:
        from src.data_manager import DataManager

        try:
            source = DataManager.get_localization_source(source_id)
            if source is None:
                cls._error(
                    "source_not_found",
                    "The source adventure was not found.",
                    404,
                )

            try:
                submitted_content_id = UUID(str(expected_content_id))
            except (TypeError, ValueError, AttributeError):
                submitted_content_id = None
            if submitted_content_id != source.content_id:
                cls._error(
                    "source_content_mismatch",
                    "The source adventure has changed. Reload it and try again.",
                    409,
                )

            if source.status != "published":
                cls._error(
                    "source_not_published",
                    "Only a published adventure can be localized.",
                    409,
                )

            if brief.target_locale == source.target_locale:
                cls._error(
                    "same_target_locale",
                    "Choose a target locale different from the source locale.",
                    400,
                )

            existing = DataManager.find_adventure_family_locale_variant(
                source.family_id,
                brief.target_locale,
            )
            if existing is not None:
                language = legacy_language_for_locale(brief.target_locale)
                starts_with_vowel = language[:1].casefold() in {
                    "a", "e", "i", "o", "u",
                }
                article = "an" if starts_with_vowel else "a"
                raise LocalizationPreparationError(
                    "target_variant_exists",
                    (
                        f"This adventure already has {article} {language} edition. "
                        "Modify or remove that edition instead."
                    ),
                    status_code=409,
                    existing_adventure_id=existing.adventure_id,
                )

            rows = DataManager.get_localization_source_scenes(source_id)
            snapshot = cls._build_snapshot(source, rows)
            candidates = [
                LocalizationPersonaCandidate(
                    persona_id=persona.persona_id,
                    display_name=(
                        f"{persona.first_name} {persona.last_name}".strip()
                    ),
                    role=persona.role,
                    status=persona.status,
                )
                for persona in DataManager.list_personas_for_locale(
                    brief.target_locale
                )
            ]
            return LocalizationContext(
                source=snapshot,
                reuse_candidates=candidates,
            )
        except LocalizationPreparationError:
            raise
        except SQLAlchemyError as exc:
            raise LocalizationPreparationError(
                "storage_failure",
                "The localization source could not be loaded. Try again.",
                status_code=500,
            ) from exc

    @classmethod
    def _build_snapshot(cls, source, rows) -> LocalizationSourceSnapshot:
        if not rows:
            cls._error(
                "source_incomplete",
                "The source adventure has no scenes and cannot be localized.",
                409,
            )

        personas: dict[UUID, LocalizationSourcePersona] = {}
        scenes = []
        scene_keys = set()
        try:
            for expected_order, (scene, persona) in enumerate(rows, start=1):
                if (
                    persona is None
                    or persona.target_locale != source.target_locale
                    or scene.scene_order_nr != expected_order
                    or not scene.scene_key
                    or scene.scene_key in scene_keys
                ):
                    raise ValueError("invalid source relationship")
                scene_keys.add(scene.scene_key)
                personas.setdefault(
                    persona.content_id,
                    LocalizationSourcePersona(
                        content_id=persona.content_id,
                        first_name=persona.first_name,
                        last_name=persona.last_name or "",
                        nationality=persona.nationality or "",
                        description=persona.description,
                        gender=persona.gender,
                        age=persona.age,
                        role=persona.role,
                        portrait_description=persona.portrait_description or "",
                    ),
                )
                scenes.append(LocalizationSourceScene(
                    scene_key=scene.scene_key,
                    persona_content_id=persona.content_id,
                    title=scene.title or "",
                    situation=scene.situation or "",
                    goal=scene.goal or "",
                    steps=scene.steps or "",
                    location=scene.location or "",
                    intro=scene.intro or "",
                    learning_focus=scene.learning_focus or "",
                    vocabulary=scene.vocabulary or "",
                    grammar=scene.grammar or "",
                    must=scene.must or "",
                    must_not=scene.must_not or "",
                    exit=scene.exit or "",
                    ending=scene.ending or "",
                ))

            return LocalizationSourceSnapshot(
                content_id=source.content_id,
                target_locale=source.target_locale,
                authoring_locale=source.authoring_locale,
                title=source.title,
                complexity=source.complexity,
                minutes=source.minutes,
                setting=source.setting or "",
                description=source.description or "",
                intro=source.intro or "",
                objectives=source.objectives or "",
                story_outline=source.story_outline or "",
                cliff_hanger=source.cliff_hanger or "",
                personas=list(personas.values()),
                scenes=scenes,
            )
        except (TypeError, ValueError, ValidationError) as exc:
            raise LocalizationPreparationError(
                "source_incomplete",
                "The source adventure is incomplete and cannot be localized.",
                status_code=409,
            ) from exc

    @staticmethod
    def validate_plan(
        plan: LocalizationPlan,
        context: LocalizationContext,
    ) -> None:
        """Validate model output against source and catalog data from storage."""
        if plan.proposed_outline.complexity != context.source.complexity:
            raise LocalizationPlanError(
                "The localization plan changed the source complexity"
            )

        expected_personas = {
            persona.content_id for persona in context.source.personas
        }
        mapped_personas = {
            mapping.source_persona_content_id
            for mapping in plan.persona_mappings
            if mapping.source_persona_content_id is not None
        }
        if mapped_personas != expected_personas:
            raise LocalizationPlanError(
                "The localization plan must map every source persona exactly once"
            )

        expected_scenes = {scene.scene_key for scene in context.source.scenes}
        referenced_scenes = {
            scene_key
            for mapping in plan.scene_mappings
            for scene_key in mapping.source_scene_keys
        }
        if referenced_scenes - expected_scenes:
            raise LocalizationPlanError(
                "The localization plan references an unknown source scene"
            )
        if referenced_scenes != expected_scenes:
            raise LocalizationPlanError(
                "The localization plan must represent every source scene"
            )

        trusted_candidate_ids = {
            candidate.persona_id for candidate in context.reuse_candidates
        }
        suggested_candidate_ids = {
            persona_id
            for persona in plan.proposed_outline.personas
            for persona_id in persona.reuse_candidate_ids
        }
        if not suggested_candidate_ids.issubset(trusted_candidate_ids):
            raise LocalizationPlanError(
                "The localization plan contains an untrusted persona reuse candidate"
            )

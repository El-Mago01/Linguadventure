"""Deterministic authoring-readiness checks for adventure drafts."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Iterable, Mapping

from src.adventures.locale_registry import SUPPORTED_CONTENT_LOCALES
from src.models import ADVENTURE_COMPLEXITIES


@dataclass(frozen=True)
class ReadinessItem:
    code: str
    title: str
    status: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return {
            "code": self.code,
            "title": self.title,
            "status": self.status,
            "message": self.message,
        }


@dataclass(frozen=True)
class ReadinessReport:
    content_fingerprint: str
    checks: tuple[ReadinessItem, ...]

    @property
    def blockers(self) -> tuple[ReadinessItem, ...]:
        return tuple(item for item in self.checks if item.status == "blocking")

    @property
    def warnings(self) -> tuple[ReadinessItem, ...]:
        return tuple(item for item in self.checks if item.status == "warning")

    @property
    def passed(self) -> tuple[ReadinessItem, ...]:
        return tuple(item for item in self.checks if item.status == "passed")

    @property
    def blocking_count(self) -> int:
        return len(self.blockers)

    @property
    def warning_count(self) -> int:
        return len(self.warnings)

    @property
    def passed_count(self) -> int:
        return len(self.passed)

    @property
    def ready_for_review(self) -> bool:
        return not self.blockers

    def as_dict(self) -> dict:
        return {
            "ready_for_review": self.ready_for_review,
            "content_fingerprint": self.content_fingerprint,
            "passed_count": self.passed_count,
            "warning_count": self.warning_count,
            "blocking_count": self.blocking_count,
            "checks": [item.as_dict() for item in self.checks],
        }


def _text(value: object) -> str:
    return "" if value is None else str(value).strip()


def _lines(value: object) -> set[str]:
    return {
        line.strip().casefold()
        for line in _text(value).replace(";", "\n").splitlines()
        if line.strip()
    }


def _content_payload(adventure, scenes: Iterable, personas: Mapping[int, object]) -> dict:
    adventure_fields = (
        "target_locale", "title", "complexity", "minutes", "setting",
        "description", "intro", "objectives", "story_outline",
        "cliff_hanger", "poster_visual_direction", "image_url",
    )
    scene_fields = (
        "scene_key", "scene_order_nr", "persona_id", "title", "situation",
        "goal", "steps", "location", "intro", "learning_focus",
        "vocabulary", "grammar", "must", "must_not", "exit", "ending",
    )
    persona_fields = (
        "persona_id", "target_locale", "first_name", "last_name",
        "description", "role", "portrait_description", "image_url",
    )
    used_persona_ids = {
        getattr(scene, "persona_id", None) for scene in scenes
    }
    return {
        "adventure": {
            field: getattr(adventure, field, None) for field in adventure_fields
        },
        "scenes": [
            {field: getattr(scene, field, None) for field in scene_fields}
            for scene in scenes
        ],
        "personas": [
            {field: getattr(persona, field, None) for field in persona_fields}
            for persona_id, persona in sorted(personas.items())
            if persona_id in used_persona_ids
        ],
    }


def _fingerprint(adventure, scenes: list, personas: Mapping[int, object]) -> str:
    canonical = json.dumps(
        _content_payload(adventure, scenes, personas),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _result(
    code: str,
    title: str,
    errors: list[str],
    *,
    passed_message: str,
) -> ReadinessItem:
    if errors:
        return ReadinessItem(code, title, "blocking", " ".join(errors))
    return ReadinessItem(code, title, "passed", passed_message)


def inspect_authoring_readiness(
    adventure,
    scenes: Iterable,
    personas: Mapping[int, object],
) -> ReadinessReport:
    """Return a stable report without changing database state."""

    ordered_scenes = list(scenes)
    checks: list[ReadinessItem] = []

    locale = _text(getattr(adventure, "target_locale", ""))
    locale_errors = [] if locale in SUPPORTED_CONTENT_LOCALES else [
        "Choose a supported target locale."
    ]
    checks.append(_result(
        "target_locale", "Target locale", locale_errors,
        passed_message=f"{locale} is supported.",
    ))

    required_overview = {
        "title": "title",
        "complexity": "complexity",
        "setting": "setting",
        "description": "description",
        "intro": "introduction",
        "objectives": "objectives",
        "story_outline": "story outline",
        "cliff_hanger": "ending",
    }
    missing_overview = [
        label for field, label in required_overview.items()
        if not _text(getattr(adventure, field, ""))
    ]
    complexity = _text(getattr(adventure, "complexity", ""))
    if complexity and complexity not in ADVENTURE_COMPLEXITIES:
        missing_overview.append("valid complexity")
    minutes = getattr(adventure, "minutes", None)
    try:
        valid_minutes = 1 <= int(minutes) <= 120
    except (TypeError, ValueError):
        valid_minutes = False
    if not valid_minutes:
        missing_overview.append("duration between 1 and 120 minutes")
    overview_errors = (
        ["Complete: " + ", ".join(missing_overview) + "."]
        if missing_overview else []
    )
    checks.append(_result(
        "overview_fields", "Adventure overview", overview_errors,
        passed_message="All required overview fields are complete.",
    ))

    expected_orders = list(range(1, len(ordered_scenes) + 1))
    actual_orders = [getattr(scene, "scene_order_nr", None) for scene in ordered_scenes]
    order_errors = []
    if not ordered_scenes:
        order_errors.append("Add at least one scene.")
    elif actual_orders != expected_orders:
        order_errors.append("Scene order must be consecutive and start at 1.")
    checks.append(_result(
        "scene_order", "Scene order", order_errors,
        passed_message="Scene order is consecutive and starts at 1.",
    ))

    keys = [_text(getattr(scene, "scene_key", "")) for scene in ordered_scenes]
    key_errors = []
    if any(not key for key in keys):
        key_errors.append("Every scene needs a stable key.")
    if len(set(keys)) != len(keys):
        key_errors.append("Scene keys must be unique.")
    checks.append(_result(
        "scene_keys", "Scene identities", key_errors,
        passed_message="Every scene has a unique stable key.",
    ))

    persona_errors = []
    for index, scene in enumerate(ordered_scenes, start=1):
        persona_id = getattr(scene, "persona_id", None)
        persona = personas.get(persona_id)
        if persona is None:
            persona_errors.append(f"Scene {index} has no available persona.")
        elif _text(getattr(persona, "target_locale", "")) != locale:
            persona_errors.append(
                f"Scene {index}'s persona does not use {locale}."
            )
    checks.append(_result(
        "scene_personas", "Scene personas", persona_errors,
        passed_message="Every scene has a persona in the target locale.",
    ))

    required_scene_fields = {
        "title": "title", "situation": "situation", "goal": "goal",
        "steps": "steps", "location": "location", "intro": "introduction",
        "learning_focus": "learning focus", "vocabulary": "vocabulary",
        "grammar": "grammar", "must": "required facts",
        "must_not": "prohibited outcomes", "exit": "exit condition",
        "ending": "ending",
    }
    scene_field_errors = []
    for index, scene in enumerate(ordered_scenes, start=1):
        missing = [
            label for field, label in required_scene_fields.items()
            if not _text(getattr(scene, field, ""))
        ]
        if missing:
            scene_field_errors.append(
                f"Scene {index} is missing: {', '.join(missing)}."
            )
    checks.append(_result(
        "scene_fields", "Scene content", scene_field_errors,
        passed_message="Every scene has the required authoring content.",
    ))

    ending_errors = []
    for index, scene in enumerate(ordered_scenes, start=1):
        ending = _text(getattr(scene, "ending", ""))
        if ending.endswith("?"):
            ending_errors.append(
                f"Scene {index}'s ending asks the learner another question."
            )
    checks.append(_result(
        "scene_endings", "Scene endings", ending_errors,
        passed_message="Scene endings are declarative closures.",
    ))

    constraint_errors = []
    for index, scene in enumerate(ordered_scenes, start=1):
        overlap = _lines(getattr(scene, "must", "")) & _lines(
            getattr(scene, "must_not", "")
        )
        if overlap:
            constraint_errors.append(
                f"Scene {index} requires and prohibits the same outcome."
            )
    checks.append(_result(
        "story_constraints", "Required and prohibited outcomes",
        constraint_errors,
        passed_message="No exact contradiction appears in scene constraints.",
    ))

    missing_visuals = []
    if not _text(getattr(adventure, "image_url", "")):
        missing_visuals.append("adventure poster")
    if not _text(getattr(adventure, "poster_visual_direction", "")):
        missing_visuals.append("poster visual direction")
    used_personas = {
        getattr(scene, "persona_id", None) for scene in ordered_scenes
    }
    for persona_id in sorted(used_personas, key=lambda value: str(value)):
        persona = personas.get(persona_id)
        if persona is None:
            continue
        if not _text(getattr(persona, "image_url", "")) and not _text(
            getattr(persona, "portrait_description", "")
        ):
            missing_visuals.append(f"visual for persona {persona_id}")
    if missing_visuals:
        checks.append(ReadinessItem(
            "visual_assets", "Visual assets", "warning",
            "Confirm that missing visuals are acceptable: "
            + ", ".join(missing_visuals) + ".",
        ))
    else:
        checks.append(ReadinessItem(
            "visual_assets", "Visual assets", "passed",
            "The adventure and its personas have visual guidance or images.",
        ))

    checks.extend((
        ReadinessItem(
            "complexity_fit", "Difficulty fit", "warning",
            "Confirm that language and task complexity match the selected level.",
        ),
        ReadinessItem(
            "story_consistency", "Story consistency", "warning",
            "Confirm coherent progression and that the final scene resolves or deliberately continues the story.",
        ),
        ReadinessItem(
            "duration_fit", "Duration fit", "warning",
            "Confirm that the planned dialogue and tasks roughly match the stated duration.",
        ),
        ReadinessItem(
            "safety_and_culture", "Safety and cultural review", "warning",
            "Confirm that safety concerns and cultural details have been reviewed.",
        ),
    ))

    return ReadinessReport(
        content_fingerprint=_fingerprint(adventure, ordered_scenes, personas),
        checks=tuple(checks),
    )


def validate_warning_acceptances(
    warning_codes: set[str],
    supplied: object,
) -> dict[str, str]:
    """Validate and normalize written acceptance for every current warning."""

    if not isinstance(supplied, dict):
        raise ValueError("warning_acceptances must be an object")
    normalized = {
        str(code): _text(reason) for code, reason in supplied.items()
    }
    missing = sorted(code for code in warning_codes if not normalized.get(code))
    if missing:
        raise ValueError(
            "A written acceptance is required for: " + ", ".join(missing)
        )
    oversized = sorted(
        code for code in warning_codes if len(normalized[code]) > 1000
    )
    if oversized:
        raise ValueError(
            "Warning acceptance reasons must be 1000 characters or fewer: "
            + ", ".join(oversized)
        )
    return {code: normalized[code] for code in sorted(warning_codes)}

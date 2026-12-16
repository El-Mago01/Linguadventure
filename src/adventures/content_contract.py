"""Portable multilingual content contracts for adventures and personas.

These historical v2 bundle models deliberately have no Flask or database
dependencies. Current AI-assisted authoring uses its own runtime contracts.
"""

from enum import StrEnum
from pathlib import PurePosixPath
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator


ContentLocale = Literal[
    "en-GB",
    "nl-NL",
    "de-DE",
    "fil-PH",
    "pt-PT",
    "es-ES",
    "it-IT",
    "pl-PL",
]

SUPPORTED_CONTENT_LOCALES = {
    "en-GB": "English (United Kingdom)",
    "nl-NL": "Dutch (Netherlands)",
    "de-DE": "German (Germany)",
    "fil-PH": "Filipino (Philippines)",
    "pt-PT": "Portuguese (Portugal)",
    "es-ES": "Spanish (Spain)",
    "it-IT": "Italian (Italy)",
    "pl-PL": "Polish (Poland)",
}

Slug = Annotated[
    str,
    Field(
        min_length=1,
        max_length=100,
        pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$",
    ),
]
NonEmptyText = Annotated[str, Field(min_length=1)]


def _portable_asset_reference(value: str) -> str:
    path = PurePosixPath(value)
    if (
        "\\" in value
        or path.is_absolute()
        or len(path.parts) < 2
        or path.parts[0] != "assets"
        or any(part in {"", ".", ".."} for part in path.parts)
    ):
        raise ValueError(
            "asset_ref must be a relative path below the bundle's assets directory"
        )
    return value


AssetRef = Annotated[str, AfterValidator(_portable_asset_reference)]


class LifecycleStatus(StrEnum):
    DRAFT = "draft"
    REVIEW = "review"
    PUBLISHED = "published"
    RETIRED = "retired"


class ContentModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class PersonaContentV2(ContentModel):
    content_id: UUID
    family_id: UUID
    slug: Slug
    target_locale: ContentLocale
    source_content_id: UUID | None = None
    version: Annotated[int, Field(ge=1)]
    status: LifecycleStatus
    first_name: NonEmptyText
    last_name: NonEmptyText
    nationality: str = ""
    description: NonEmptyText
    gender: NonEmptyText
    age: Annotated[int, Field(ge=4, le=130)]
    role: NonEmptyText
    asset_ref: AssetRef | None = None


class SceneContentV2(ContentModel):
    scene_key: Slug
    persona_ref: UUID
    title: NonEmptyText
    situation: str = ""
    goal: str = ""
    steps: NonEmptyText
    location: str = ""
    intro: str = ""
    learning_focus: str = ""
    vocabulary: str = ""
    grammar: str = ""
    must: str = ""
    must_not: str = ""
    exit: str = ""
    ending: str = ""


class AdventureContentV2(ContentModel):
    content_id: UUID
    family_id: UUID
    slug: Slug
    target_locale: ContentLocale
    authoring_locale: ContentLocale = "en-GB"
    source_content_id: UUID | None = None
    version: Annotated[int, Field(ge=1)]
    status: LifecycleStatus
    title: NonEmptyText
    level: NonEmptyText
    minutes: Annotated[int, Field(ge=1, le=120)]
    setting: str = ""
    description: str = ""
    intro: str = ""
    objectives: str = ""
    story_outline: str = ""
    cliff_hanger: str = ""
    asset_ref: AssetRef | None = None
    scenes: Annotated[list[SceneContentV2], Field(min_length=1, max_length=30)]

    @model_validator(mode="after")
    def scene_keys_are_unique(self) -> Self:
        scene_keys = [scene.scene_key for scene in self.scenes]
        if len(scene_keys) != len(set(scene_keys)):
            raise ValueError("scene_key values must be unique within an adventure")
        return self


class LocaleBundleV2(ContentModel):
    schema_version: Literal[2]
    bundle_version: Annotated[int, Field(ge=1)]
    target_locale: ContentLocale
    authoring_locale: ContentLocale = "en-GB"
    personas: Annotated[list[PersonaContentV2], Field(min_length=1)]
    adventures: Annotated[list[AdventureContentV2], Field(min_length=1)]

    @model_validator(mode="after")
    def content_is_internally_consistent(self) -> Self:
        for persona in self.personas:
            if persona.target_locale != self.target_locale:
                raise ValueError(
                    "persona target_locale must match bundle target_locale"
                )
        for adventure in self.adventures:
            if adventure.target_locale != self.target_locale:
                raise ValueError(
                    "adventure target_locale must match bundle target_locale"
                )
            if adventure.authoring_locale != self.authoring_locale:
                raise ValueError(
                    "adventure authoring_locale must match bundle authoring_locale"
                )

        content_ids = [persona.content_id for persona in self.personas]
        content_ids.extend(adventure.content_id for adventure in self.adventures)
        if len(content_ids) != len(set(content_ids)):
            raise ValueError("content_id values must be unique within a bundle")

        persona_slugs = [persona.slug for persona in self.personas]
        if len(persona_slugs) != len(set(persona_slugs)):
            raise ValueError("persona slug values must be unique within a bundle")
        adventure_slugs = [adventure.slug for adventure in self.adventures]
        if len(adventure_slugs) != len(set(adventure_slugs)):
            raise ValueError("adventure slug values must be unique within a bundle")

        persona_ids = {persona.content_id for persona in self.personas}
        for adventure in self.adventures:
            for scene in adventure.scenes:
                if scene.persona_ref not in persona_ids:
                    raise ValueError(
                        f"persona_ref {scene.persona_ref} does not resolve in this bundle"
                    )
        return self

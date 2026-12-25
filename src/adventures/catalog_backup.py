"""Portable, current-schema catalog backups for LinguAdventure content."""

from __future__ import annotations

import base64
from datetime import UTC, datetime
import hashlib
from io import BytesIO
import json
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse
from uuid import UUID

from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from src.models import (
    Adventure,
    AdventureFamily,
    Persona,
    PersonaFamily,
    Scene,
    db,
)


class CatalogBackupModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CatalogFamily(CatalogBackupModel):
    family_id: UUID
    created_at: datetime


class CatalogPersona(CatalogBackupModel):
    content_id: UUID
    family_id: UUID
    source_content_id: UUID | None
    slug: str
    target_locale: str
    version: int = Field(ge=1)
    status: Literal["draft", "review", "published", "retired"]
    first_name: str
    last_name: str
    nationality: str
    description: str
    gender: str
    age: int = Field(ge=4, le=130)
    role: str
    portrait_description: str
    asset_sha256: str | None = None


class CatalogScene(CatalogBackupModel):
    scene_order_nr: int = Field(ge=1)
    scene_key: str
    persona_ref: UUID
    title: str
    situation: str
    goal: str
    steps: str
    location: str
    intro: str
    learning_focus: str
    vocabulary: str
    grammar: str
    must: str
    must_not: str
    exit: str
    ending: str


class CatalogAdventure(CatalogBackupModel):
    content_id: UUID
    family_id: UUID
    source_content_id: UUID | None
    slug: str
    target_locale: str
    authoring_locale: str
    version: int = Field(ge=1)
    status: Literal["draft", "review", "published", "retired"]
    title: str
    creator: str
    complexity: Literal["simple", "moderate", "complex"]
    minutes: int = Field(ge=1, le=120)
    current_scene: int | None
    setting: str
    description: str
    intro: str
    objectives: str
    story_outline: str
    cliff_hanger: str
    poster_visual_direction: str
    asset_sha256: str | None = None
    scenes: list[CatalogScene]


class CatalogAsset(CatalogBackupModel):
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    media_type: Literal["image/jpeg"] = "image/jpeg"
    size_bytes: int = Field(ge=1, le=20 * 1024 * 1024)
    data_base64: str

    @model_validator(mode="after")
    def asset_bytes_match_metadata(self):
        try:
            content = base64.b64decode(self.data_base64, validate=True)
        except (ValueError, TypeError) as exc:
            raise ValueError("asset data is not valid base64") from exc
        if len(content) != self.size_bytes:
            raise ValueError("asset size does not match its content")
        if hashlib.sha256(content).hexdigest() != self.sha256:
            raise ValueError("asset hash does not match its content")
        try:
            with Image.open(BytesIO(content)) as image:
                if image.format != "JPEG":
                    raise ValueError("asset content is not a JPEG image")
                image.verify()
        except ValueError:
            raise
        except (
            UnidentifiedImageError,
            OSError,
            Image.DecompressionBombError,
        ) as exc:
            raise ValueError("asset content is not a valid JPEG image") from exc
        return self


class CatalogBackupV1(CatalogBackupModel):
    format: Literal["linguadventure-catalog-backup"]
    schema_version: Literal[1]
    exported_at: datetime
    content_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    persona_families: list[CatalogFamily]
    adventure_families: list[CatalogFamily]
    personas: list[CatalogPersona]
    adventures: list[CatalogAdventure]
    assets: list[CatalogAsset]

    def expected_content_digest(self) -> str:
        canonical = json.dumps(
            self.model_dump(
                mode="json",
                exclude={"exported_at", "content_digest"},
            ),
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        return hashlib.sha256(canonical).hexdigest()

    @model_validator(mode="after")
    def content_digest_matches(self):
        if self.content_digest != self.expected_content_digest():
            raise ValueError("catalog content digest does not match the payload")
        return self

    @model_validator(mode="after")
    def portable_references_resolve(self):
        persona_family_ids = {
            family.family_id for family in self.persona_families
        }
        adventure_family_ids = {
            family.family_id for family in self.adventure_families
        }
        persona_ids = {persona.content_id for persona in self.personas}
        personas_by_content_id = {
            persona.content_id: persona for persona in self.personas
        }
        adventure_ids = {
            adventure.content_id for adventure in self.adventures
        }
        asset_ids = {asset.sha256 for asset in self.assets}
        for persona in self.personas:
            if persona.family_id not in persona_family_ids:
                raise ValueError(
                    f"persona family_id {persona.family_id} does not resolve"
                )
            if (
                persona.source_content_id is not None
                and persona.source_content_id not in persona_ids
            ):
                raise ValueError(
                    "persona source_content_id does not resolve"
                )
            if (
                persona.asset_sha256 is not None
                and persona.asset_sha256 not in asset_ids
            ):
                raise ValueError(
                    "persona asset_sha256 does not resolve"
                )
        for adventure in self.adventures:
            if adventure.family_id not in adventure_family_ids:
                raise ValueError(
                    f"adventure family_id {adventure.family_id} does not resolve"
                )
            if (
                adventure.source_content_id is not None
                and adventure.source_content_id not in adventure_ids
            ):
                raise ValueError(
                    "adventure source_content_id does not resolve"
                )
            if (
                adventure.asset_sha256 is not None
                and adventure.asset_sha256 not in asset_ids
            ):
                raise ValueError(
                    "adventure asset_sha256 does not resolve"
                )
            scene_orders = [
                scene.scene_order_nr for scene in adventure.scenes
            ]
            if scene_orders != list(range(1, len(scene_orders) + 1)):
                raise ValueError(
                    "scene_order_nr values must be contiguous and start at 1"
                )
            for scene in adventure.scenes:
                if scene.persona_ref not in persona_ids:
                    raise ValueError(
                        f"persona_ref {scene.persona_ref} does not resolve"
                    )
                if (
                    personas_by_content_id[scene.persona_ref].target_locale
                    != adventure.target_locale
                ):
                    raise ValueError(
                        "scene persona target_locale must match its adventure"
                    )
        return self


class CatalogBackupError(RuntimeError):
    """The current catalog cannot be represented as a safe backup."""


def _text(value) -> str:
    return "" if value is None else str(value)


def _managed_asset(
    image_url: str | None,
    *,
    category: Literal["personas", "adventures"],
    static_root: Path,
    static_url_path: str,
    assets: dict[str, CatalogAsset],
) -> str | None:
    if not image_url:
        return None

    prefix = f"{static_url_path.rstrip('/')}/images/{category}/"
    image_path = urlparse(image_url).path
    if not image_path.startswith(prefix):
        raise CatalogBackupError(
            f"Catalog contains an unmanaged {category} image reference"
        )
    filename = image_path.removeprefix(prefix)
    if not filename or Path(filename).name != filename:
        raise CatalogBackupError(
            f"Catalog contains an invalid {category} image reference"
        )
    category_root = (static_root / "images" / category).resolve()
    file_path = (category_root / filename).resolve()
    if file_path.parent != category_root or not file_path.is_file():
        raise CatalogBackupError(
            f"Catalog contains a missing {category} image"
        )
    image_bytes = file_path.read_bytes()
    if not image_bytes or len(image_bytes) > 20 * 1024 * 1024:
        raise CatalogBackupError(
            f"Catalog contains an invalid {category} image"
        )
    try:
        with Image.open(BytesIO(image_bytes)) as image:
            if image.format != "JPEG":
                raise CatalogBackupError(
                    f"Catalog contains a non-JPEG {category} image"
                )
            image.verify()
    except CatalogBackupError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise CatalogBackupError(
            f"Catalog contains an invalid {category} image"
        ) from exc

    digest = hashlib.sha256(image_bytes).hexdigest()
    assets.setdefault(
        digest,
        CatalogAsset(
            sha256=digest,
            size_bytes=len(image_bytes),
            data_base64=base64.b64encode(image_bytes).decode("ascii"),
        ),
    )
    return digest


def export_catalog_backup(
    static_root: str | Path,
    *,
    static_url_path: str = "/static",
) -> CatalogBackupV1:
    """Build a portable read-only snapshot of the complete content catalog."""

    static_root = Path(static_root).resolve()
    persona_families = list(
        db.session.execute(
            db.select(PersonaFamily).order_by(PersonaFamily.family_id)
        ).scalars()
    )
    adventure_families = list(
        db.session.execute(
            db.select(AdventureFamily).order_by(AdventureFamily.family_id)
        ).scalars()
    )
    personas = list(
        db.session.execute(
            db.select(Persona).order_by(Persona.content_id)
        ).scalars()
    )
    adventures = list(
        db.session.execute(
            db.select(Adventure).order_by(Adventure.content_id)
        ).scalars()
    )
    scenes = list(
        db.session.execute(
            db.select(Scene).order_by(
                Scene.adventure_id,
                Scene.scene_order_nr,
            )
        ).scalars()
    )
    personas_by_id = {persona.persona_id: persona for persona in personas}
    adventure_ids = {adventure.adventure_id for adventure in adventures}
    scenes_by_adventure: dict[int, list[Scene]] = {}
    for scene in scenes:
        if scene.persona_id not in personas_by_id:
            raise CatalogBackupError(
                "A catalog scene references a missing persona"
            )
        if scene.adventure_id not in adventure_ids:
            raise CatalogBackupError(
                "A catalog scene references a missing adventure"
            )
        scenes_by_adventure.setdefault(scene.adventure_id, []).append(scene)
    assets: dict[str, CatalogAsset] = {}

    backup = CatalogBackupV1.model_construct(
        format="linguadventure-catalog-backup",
        schema_version=1,
        exported_at=datetime.now(UTC),
        content_digest="0" * 64,
        persona_families=[
            CatalogFamily(
                family_id=family.family_id,
                created_at=family.created_at,
            )
            for family in persona_families
        ],
        adventure_families=[
            CatalogFamily(
                family_id=family.family_id,
                created_at=family.created_at,
            )
            for family in adventure_families
        ],
        personas=[
            CatalogPersona(
                content_id=persona.content_id,
                family_id=persona.family_id,
                source_content_id=persona.source_content_id,
                slug=persona.slug,
                target_locale=persona.target_locale,
                version=persona.version,
                status=persona.status,
                first_name=persona.first_name,
                last_name=persona.last_name,
                nationality=_text(persona.nationality),
                description=persona.description,
                gender=persona.gender,
                age=persona.age,
                role=persona.role,
                portrait_description=_text(persona.portrait_description),
                asset_sha256=_managed_asset(
                    persona.image_url,
                    category="personas",
                    static_root=static_root,
                    static_url_path=static_url_path,
                    assets=assets,
                ),
            )
            for persona in personas
        ],
        adventures=[
            CatalogAdventure(
                content_id=adventure.content_id,
                family_id=adventure.family_id,
                source_content_id=adventure.source_content_id,
                slug=adventure.slug,
                target_locale=adventure.target_locale,
                authoring_locale=adventure.authoring_locale,
                version=adventure.version,
                status=adventure.status,
                title=adventure.title,
                creator=_text(adventure.creator),
                complexity=adventure.complexity,
                minutes=adventure.minutes,
                current_scene=adventure.current_scene,
                setting=_text(adventure.setting),
                description=_text(adventure.description),
                intro=_text(adventure.intro),
                objectives=_text(adventure.objectives),
                story_outline=_text(adventure.story_outline),
                cliff_hanger=_text(adventure.cliff_hanger),
                poster_visual_direction=_text(
                    adventure.poster_visual_direction
                ),
                asset_sha256=_managed_asset(
                    adventure.image_url,
                    category="adventures",
                    static_root=static_root,
                    static_url_path=static_url_path,
                    assets=assets,
                ),
                scenes=[
                    CatalogScene(
                        scene_order_nr=scene.scene_order_nr,
                        scene_key=scene.scene_key,
                        persona_ref=personas_by_id[scene.persona_id].content_id,
                        title=_text(scene.title),
                        situation=_text(scene.situation),
                        goal=_text(scene.goal),
                        steps=_text(scene.steps),
                        location=_text(scene.location),
                        intro=_text(scene.intro),
                        learning_focus=_text(scene.learning_focus),
                        vocabulary=_text(scene.vocabulary),
                        grammar=_text(scene.grammar),
                        must=_text(scene.must),
                        must_not=_text(scene.must_not),
                        exit=_text(scene.exit),
                        ending=_text(scene.ending),
                    )
                    for scene in scenes_by_adventure.get(
                        adventure.adventure_id, []
                    )
                ],
            )
            for adventure in adventures
        ],
        assets=[assets[digest] for digest in sorted(assets)],
    )
    payload = backup.model_dump(mode="json")
    payload["content_digest"] = backup.expected_content_digest()
    try:
        return CatalogBackupV1.model_validate(payload)
    except ValidationError as exc:
        raise CatalogBackupError(
            "Catalog backup validation failed"
        ) from exc

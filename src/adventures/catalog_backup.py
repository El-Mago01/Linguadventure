"""Portable, current-schema catalog backups for LinguAdventure content."""

from __future__ import annotations

import base64
from datetime import UTC, datetime
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import tempfile
from typing import Literal
from urllib.parse import urlparse
from uuid import UUID

from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from src.adventures.locale_registry import SUPPORTED_CONTENT_LOCALES
from src.models import (
    Adventure,
    AdventureFamily,
    AdventureReadinessReview,
    AuthoringRevision,
    Persona,
    PersonaFamily,
    Scene,
    Session,
    Message,
    Student_Adventure,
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
        persona_family_values = [
            family.family_id for family in self.persona_families
        ]
        adventure_family_values = [
            family.family_id for family in self.adventure_families
        ]
        if len(set(persona_family_values)) != len(persona_family_values):
            raise ValueError("persona family_id values must be unique")
        if len(set(adventure_family_values)) != len(adventure_family_values):
            raise ValueError("adventure family_id values must be unique")

        persona_family_ids = {
            *persona_family_values
        }
        adventure_family_ids = {
            *adventure_family_values
        }
        persona_id_values = [persona.content_id for persona in self.personas]
        adventure_id_values = [
            adventure.content_id for adventure in self.adventures
        ]
        if len(set(persona_id_values)) != len(persona_id_values):
            raise ValueError("persona content_id values must be unique")
        if len(set(adventure_id_values)) != len(adventure_id_values):
            raise ValueError("adventure content_id values must be unique")

        persona_ids = set(persona_id_values)
        personas_by_content_id = {
            persona.content_id: persona for persona in self.personas
        }
        adventure_ids = set(adventure_id_values)
        adventures_by_content_id = {
            adventure.content_id: adventure for adventure in self.adventures
        }
        asset_values = [asset.sha256 for asset in self.assets]
        if len(set(asset_values)) != len(asset_values):
            raise ValueError("asset sha256 values must be unique")
        asset_ids = set(asset_values)
        referenced_assets: set[str] = set()

        persona_edition_slots: set[tuple[UUID, str, int]] = set()
        persona_slug_slots: set[tuple[str, str, int]] = set()
        persona_published_slots: set[tuple[UUID, str]] = set()
        for persona in self.personas:
            if persona.target_locale not in SUPPORTED_CONTENT_LOCALES:
                raise ValueError("persona target_locale must be supported")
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
            if persona.source_content_id is not None:
                source = personas_by_content_id[persona.source_content_id]
                if source.family_id != persona.family_id:
                    raise ValueError(
                        "persona source content must belong to the same family"
                    )
            if (
                persona.asset_sha256 is not None
                and persona.asset_sha256 not in asset_ids
            ):
                raise ValueError(
                    "persona asset_sha256 does not resolve"
                )
            if persona.asset_sha256 is not None:
                referenced_assets.add(persona.asset_sha256)
            edition_slot = (
                persona.family_id,
                persona.target_locale,
                persona.version,
            )
            if edition_slot in persona_edition_slots:
                raise ValueError(
                    "persona family/locale/version values must be unique"
                )
            persona_edition_slots.add(edition_slot)
            slug_slot = (
                persona.target_locale,
                persona.slug,
                persona.version,
            )
            if slug_slot in persona_slug_slots:
                raise ValueError(
                    "persona locale/slug/version values must be unique"
                )
            persona_slug_slots.add(slug_slot)
            if persona.status == "published":
                published_slot = (persona.family_id, persona.target_locale)
                if published_slot in persona_published_slots:
                    raise ValueError(
                        "only one published persona edition is allowed per "
                        "family and locale"
                    )
                persona_published_slots.add(published_slot)

        adventure_edition_slots: set[tuple[UUID, str, int]] = set()
        adventure_slug_slots: set[tuple[str, str, int]] = set()
        adventure_published_slots: set[tuple[UUID, str]] = set()
        for adventure in self.adventures:
            if adventure.target_locale not in SUPPORTED_CONTENT_LOCALES:
                raise ValueError("adventure target_locale must be supported")
            if adventure.authoring_locale not in SUPPORTED_CONTENT_LOCALES:
                raise ValueError("adventure authoring_locale must be supported")
            if adventure.current_scene is not None:
                raise ValueError(
                    "adventure current_scene must be null in a portable backup"
                )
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
            if adventure.source_content_id is not None:
                source = adventures_by_content_id[
                    adventure.source_content_id
                ]
                if source.family_id != adventure.family_id:
                    raise ValueError(
                        "adventure source content must belong to the same family"
                    )
            if (
                adventure.asset_sha256 is not None
                and adventure.asset_sha256 not in asset_ids
            ):
                raise ValueError(
                    "adventure asset_sha256 does not resolve"
                )
            if adventure.asset_sha256 is not None:
                referenced_assets.add(adventure.asset_sha256)
            edition_slot = (
                adventure.family_id,
                adventure.target_locale,
                adventure.version,
            )
            if edition_slot in adventure_edition_slots:
                raise ValueError(
                    "adventure family/locale/version values must be unique"
                )
            adventure_edition_slots.add(edition_slot)
            slug_slot = (
                adventure.target_locale,
                adventure.slug,
                adventure.version,
            )
            if slug_slot in adventure_slug_slots:
                raise ValueError(
                    "adventure locale/slug/version values must be unique"
                )
            adventure_slug_slots.add(slug_slot)
            if adventure.status == "published":
                published_slot = (
                    adventure.family_id,
                    adventure.target_locale,
                )
                if published_slot in adventure_published_slots:
                    raise ValueError(
                        "only one published adventure edition is allowed per "
                        "family and locale"
                    )
                adventure_published_slots.add(published_slot)
            scene_orders = [
                scene.scene_order_nr for scene in adventure.scenes
            ]
            if scene_orders != list(range(1, len(scene_orders) + 1)):
                raise ValueError(
                    "scene_order_nr values must be contiguous and start at 1"
                )
            scene_keys = [scene.scene_key for scene in adventure.scenes]
            if any(not key.strip() for key in scene_keys):
                raise ValueError("scene_key values must not be empty")
            if len(set(scene_keys)) != len(scene_keys):
                raise ValueError(
                    "scene_key values must be unique within an adventure"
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
        if referenced_assets != asset_ids:
            raise ValueError("catalog backup contains unused assets")

        self._validate_lineage_has_no_cycles(
            self.personas,
            "persona",
        )
        self._validate_lineage_has_no_cycles(
            self.adventures,
            "adventure",
        )
        return self

    @staticmethod
    def _validate_lineage_has_no_cycles(items, label: str) -> None:
        sources = {
            item.content_id: item.source_content_id for item in items
        }
        for content_id in sources:
            visited: set[UUID] = set()
            current: UUID | None = content_id
            while current is not None:
                if current in visited:
                    raise ValueError(f"{label} source lineage contains a cycle")
                visited.add(current)
                current = sources[current]


class CatalogBackupError(RuntimeError):
    """The current catalog cannot be represented as a safe backup."""


class CatalogRestoreError(RuntimeError):
    """A catalog restore failed without leaving a partial catalog."""


class CatalogRestoreBlockedError(CatalogRestoreError):
    """Catalog state or managed files make restoration unsafe."""


class CatalogInspection(CatalogBackupModel):
    content_digest: str
    exported_at: datetime
    entity_counts: dict[str, int]
    asset_bytes: int
    destination_counts: dict[str, int]
    warnings: list[str]
    blockers: list[str]
    can_restore: bool


class CatalogRestoreResult(CatalogBackupModel):
    content_digest: str
    restored_counts: dict[str, int]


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


_DESTINATION_MODELS = {
    "persona_families": PersonaFamily,
    "adventure_families": AdventureFamily,
    "personas": Persona,
    "adventures": Adventure,
    "scenes": Scene,
    "learner_reservations": Student_Adventure,
    "sessions": Session,
    "messages": Message,
    "authoring_revisions": AuthoringRevision,
    "readiness_reviews": AdventureReadinessReview,
}


def catalog_destination_counts() -> dict[str, int]:
    """Return every table count that participates in the empty-catalog gate."""

    return {
        name: int(
            db.session.scalar(
                db.select(db.func.count()).select_from(model)
            )
            or 0
        )
        for name, model in _DESTINATION_MODELS.items()
    }


def _backup_entity_counts(backup: CatalogBackupV1) -> dict[str, int]:
    return {
        "persona_families": len(backup.persona_families),
        "adventure_families": len(backup.adventure_families),
        "personas": len(backup.personas),
        "adventures": len(backup.adventures),
        "scenes": sum(
            len(adventure.scenes) for adventure in backup.adventures
        ),
        "assets": len(backup.assets),
    }


def inspect_catalog_backup(backup: CatalogBackupV1) -> CatalogInspection:
    """Describe a validated backup and destination without writing either."""

    destination_counts = catalog_destination_counts()
    nonempty = [
        name for name, count in destination_counts.items() if count
    ]
    blockers = []
    if nonempty:
        blockers.append(
            "Restoration requires an empty catalog; non-empty tables: "
            + ", ".join(nonempty)
            + "."
        )
    return CatalogInspection(
        content_digest=backup.content_digest,
        exported_at=backup.exported_at,
        entity_counts=_backup_entity_counts(backup),
        asset_bytes=sum(asset.size_bytes for asset in backup.assets),
        destination_counts=destination_counts,
        warnings=[
            "Catalog recovery does not restore learner or administrator "
            "accounts, reservations, progress, sessions, or messages."
        ],
        blockers=blockers,
        can_restore=not blockers,
    )


def _asset_destinations(
    backup: CatalogBackupV1,
    static_root: Path,
) -> dict[tuple[str, str], Path]:
    destinations: dict[tuple[str, str], Path] = {}
    for persona in backup.personas:
        if persona.asset_sha256:
            key = ("personas", persona.asset_sha256)
            destinations[key] = (
                static_root
                / "images"
                / "personas"
                / f"{persona.asset_sha256}.jpg"
            )
    for adventure in backup.adventures:
        if adventure.asset_sha256:
            key = ("adventures", adventure.asset_sha256)
            destinations[key] = (
                static_root
                / "images"
                / "adventures"
                / f"{adventure.asset_sha256}.jpg"
            )
    return destinations


def _file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file_handle:
        for chunk in iter(lambda: file_handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _verify_existing_asset(path: Path, expected_digest: str) -> None:
    if not path.is_file() or _file_digest(path) != expected_digest:
        raise CatalogRestoreBlockedError(
            f"Managed asset {path.name} exists but its hash does not match."
        )


def _publish_staged_assets(
    staged_assets: dict[str, Path],
    destinations: dict[tuple[str, str], Path],
) -> list[Path]:
    created: list[Path] = []
    try:
        for (_category, digest), destination in destinations.items():
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists():
                _verify_existing_asset(destination, digest)
                continue
            try:
                os.link(staged_assets[digest], destination)
            except FileExistsError:
                _verify_existing_asset(destination, digest)
            else:
                created.append(destination)
        return created
    except Exception:
        for path in reversed(created):
            try:
                path.unlink()
            except FileNotFoundError:
                pass
        raise


def _image_url(
    digest: str | None,
    category: Literal["personas", "adventures"],
    static_url_path: str,
) -> str:
    if digest is None:
        return ""
    return (
        f"{static_url_path.rstrip('/')}/images/{category}/{digest}.jpg"
    )


def restore_catalog_backup(
    backup: CatalogBackupV1,
    static_root: str | Path,
    *,
    static_url_path: str = "/static",
) -> CatalogRestoreResult:
    """Atomically restore validated catalog content into an empty catalog."""

    static_root = Path(static_root).resolve()
    destinations = _asset_destinations(backup, static_root)
    assets_by_digest = {asset.sha256: asset for asset in backup.assets}
    created_files: list[Path] = []
    stage_root: Path | None = None

    try:
        static_root.mkdir(parents=True, exist_ok=True)
        for (_category, digest), destination in destinations.items():
            if destination.exists():
                _verify_existing_asset(destination, digest)

        stage_root = Path(
            tempfile.mkdtemp(prefix=".catalog-restore-", dir=static_root)
        )
        staged_assets: dict[str, Path] = {}
        for digest in {key[1] for key in destinations}:
            staged_path = stage_root / f"{digest}.jpg"
            staged_path.write_bytes(
                base64.b64decode(
                    assets_by_digest[digest].data_base64,
                    validate=True,
                )
            )
            if _file_digest(staged_path) != digest:
                raise CatalogRestoreError(
                    "A staged catalog asset failed hash verification."
                )
            staged_assets[digest] = staged_path

        db.session.rollback()
        if db.engine.dialect.name == "sqlite":
            db.session.connection().exec_driver_sql("BEGIN IMMEDIATE")
        destination_counts = catalog_destination_counts()
        nonempty = [
            name for name, count in destination_counts.items() if count
        ]
        if nonempty:
            raise CatalogRestoreBlockedError(
                "Restoration requires an empty catalog; non-empty tables: "
                + ", ".join(nonempty)
                + "."
            )

        persona_families = {
            family.family_id: PersonaFamily(
                family_id=family.family_id,
                created_at=family.created_at,
            )
            for family in backup.persona_families
        }
        adventure_families = {
            family.family_id: AdventureFamily(
                family_id=family.family_id,
                created_at=family.created_at,
            )
            for family in backup.adventure_families
        }
        db.session.add_all([
            *persona_families.values(),
            *adventure_families.values(),
        ])

        personas: dict[UUID, Persona] = {}
        for item in backup.personas:
            persona = Persona(
                content_id=item.content_id,
                family=persona_families[item.family_id],
                source_content_id=item.source_content_id,
                slug=item.slug,
                target_locale=item.target_locale,
                version=item.version,
                status=item.status,
                first_name=item.first_name,
                last_name=item.last_name,
                nationality=item.nationality,
                description=item.description,
                gender=item.gender,
                age=item.age,
                role=item.role,
                portrait_description=item.portrait_description,
                image_url=_image_url(
                    item.asset_sha256,
                    "personas",
                    static_url_path,
                ),
            )
            personas[item.content_id] = persona
            db.session.add(persona)

        adventures: dict[UUID, Adventure] = {}
        for item in backup.adventures:
            adventure = Adventure(
                content_id=item.content_id,
                family=adventure_families[item.family_id],
                source_content_id=item.source_content_id,
                slug=item.slug,
                target_locale=item.target_locale,
                authoring_locale=item.authoring_locale,
                version=item.version,
                status=item.status,
                title=item.title,
                creator=item.creator,
                complexity=item.complexity,
                minutes=item.minutes,
                current_scene=None,
                setting=item.setting,
                description=item.description,
                intro=item.intro,
                objectives=item.objectives,
                story_outline=item.story_outline,
                cliff_hanger=item.cliff_hanger,
                poster_visual_direction=item.poster_visual_direction,
                image_url=_image_url(
                    item.asset_sha256,
                    "adventures",
                    static_url_path,
                ),
            )
            adventures[item.content_id] = adventure
            db.session.add(adventure)

        db.session.flush()
        for item in backup.adventures:
            adventure = adventures[item.content_id]
            for scene_item in item.scenes:
                db.session.add(Scene(
                    adventure_id=adventure.adventure_id,
                    persona_id=personas[
                        scene_item.persona_ref
                    ].persona_id,
                    scene_order_nr=scene_item.scene_order_nr,
                    scene_key=scene_item.scene_key,
                    title=scene_item.title,
                    situation=scene_item.situation,
                    goal=scene_item.goal,
                    steps=scene_item.steps,
                    location=scene_item.location,
                    intro=scene_item.intro,
                    learning_focus=scene_item.learning_focus,
                    vocabulary=scene_item.vocabulary,
                    grammar=scene_item.grammar,
                    must=scene_item.must,
                    must_not=scene_item.must_not,
                    exit=scene_item.exit,
                    ending=scene_item.ending,
                ))
        db.session.flush()
        created_files = _publish_staged_assets(
            staged_assets,
            destinations,
        )
        db.session.commit()
    except CatalogRestoreBlockedError:
        db.session.rollback()
        for path in reversed(created_files):
            try:
                path.unlink()
            except FileNotFoundError:
                pass
        raise
    except Exception as exc:
        db.session.rollback()
        for path in reversed(created_files):
            try:
                path.unlink()
            except FileNotFoundError:
                pass
        raise CatalogRestoreError(
            "The catalog restore failed and was rolled back."
        ) from exc
    finally:
        if stage_root is not None:
            shutil.rmtree(stage_root, ignore_errors=True)

    return CatalogRestoreResult(
        content_digest=backup.content_digest,
        restored_counts=_backup_entity_counts(backup),
    )

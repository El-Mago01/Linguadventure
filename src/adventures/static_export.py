"""Export the legacy SQLite content catalog as validated v2 locale bundles."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import sqlite3
import unicodedata
from uuid import UUID, uuid5

from pydantic import ValidationError

from src.adventures.content_contract import LocaleBundleV2


EXPORT_NAMESPACE = UUID("9bb2f1f0-36d8-4d86-b6b5-cfc6cc372c72")
LEGACY_LANGUAGE_LOCALES = {
    "English": "en-GB",
    "Dutch": "nl-NL",
    "German": "de-DE",
    "Filipino": "fil-PH",
    "Portuguese": "pt-PT",
    "Spanish": "es-ES",
    "Italian": "it-IT",
    "Polish": "pl-PL",
}


@dataclass(frozen=True)
class ExportIssue:
    code: str
    entity: str
    message: str


@dataclass(frozen=True)
class BundleExportSummary:
    target_locale: str
    adventures: int
    scenes: int
    personas: int
    assets_copied: int
    content_file: str


@dataclass
class StaticExportReport:
    bundles: list[BundleExportSummary]
    warnings: list[ExportIssue]
    errors: list[ExportIssue]

    @property
    def success(self) -> bool:
        return not self.errors

    def to_dict(self) -> dict:
        return {
            "schema_version": 1,
            "success": self.success,
            "bundles": [asdict(bundle) for bundle in self.bundles],
            "warnings": [asdict(issue) for issue in self.warnings],
            "errors": [asdict(issue) for issue in self.errors],
        }


def _slugify(value: str, fallback: str) -> str:
    ascii_value = unicodedata.normalize("NFKD", value).encode(
        "ascii", "ignore"
    ).decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_value.lower()).strip("-")
    return slug or fallback


def _content_uuid(kind: str, database_id: int, locale: str | None = None) -> UUID:
    identity = f"{kind}:{database_id}"
    if locale is not None:
        identity = f"{identity}:{locale}"
    return uuid5(EXPORT_NAMESPACE, identity)


def _copy_managed_asset(
    *,
    image_url: str | None,
    category: str,
    content_id: UUID,
    static_root: Path,
    locale_root: Path,
    warnings: list[ExportIssue],
    entity: str,
) -> str | None:
    if not image_url:
        return None

    expected_prefix = f"/static/images/{category}/"
    if not image_url.startswith(expected_prefix):
        warnings.append(
            ExportIssue(
                code="unsupported_asset_reference",
                entity=entity,
                message=f"Asset reference {image_url!r} is outside the managed {category} folder.",
            )
        )
        return None

    filename = image_url.removeprefix(expected_prefix)
    if not filename or PurePosixPath(filename).name != filename:
        warnings.append(
            ExportIssue(
                code="invalid_asset_reference",
                entity=entity,
                message=f"Asset reference {image_url!r} is not a single managed filename.",
            )
        )
        return None

    source = static_root / "images" / category / filename
    if not source.is_file():
        warnings.append(
            ExportIssue(
                code="missing_asset",
                entity=entity,
                message=f"Managed asset {image_url!r} does not exist on disk.",
            )
        )
        return None

    suffix = source.suffix.lower() or ".bin"
    asset_ref = PurePosixPath("assets") / category / f"{content_id}{suffix}"
    destination = locale_root.joinpath(*asset_ref.parts)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    return str(asset_ref)


def _row_text(row: sqlite3.Row, field: str) -> str:
    return str(row[field] or "").strip()


def export_static_content(
    database_path: str | Path,
    static_root: str | Path,
    output_root: str | Path,
) -> StaticExportReport:
    """Export all legacy adventures grouped into validated locale bundles."""

    database_path = Path(database_path).resolve()
    static_root = Path(static_root).resolve()
    output_root = Path(output_root).resolve()
    report = StaticExportReport(bundles=[], warnings=[], errors=[])

    connection = sqlite3.connect(
        f"file:{database_path}?mode=ro",
        uri=True,
    )
    connection.row_factory = sqlite3.Row
    try:
        adventures = connection.execute(
            "SELECT * FROM adventure ORDER BY adventure_id"
        ).fetchall()
        personas = {
            row["persona_id"]: row
            for row in connection.execute(
                "SELECT * FROM persona ORDER BY persona_id"
            ).fetchall()
        }
        scenes = connection.execute(
            "SELECT * FROM scene ORDER BY adventure_id, scene_order_nr, scene_id"
        ).fetchall()
    finally:
        connection.close()

    scenes_by_adventure: dict[int, list[sqlite3.Row]] = {}
    for scene in scenes:
        scenes_by_adventure.setdefault(scene["adventure_id"], []).append(scene)

    referenced_persona_ids = {scene["persona_id"] for scene in scenes}
    for persona_id in sorted(set(personas) - referenced_persona_ids):
        report.errors.append(
            ExportIssue(
                code="unassigned_persona",
                entity=f"persona:{persona_id}",
                message="Persona is not used by a scene, so its target locale cannot be inferred.",
            )
        )

    adventures_by_locale: dict[str, list[sqlite3.Row]] = {}
    for adventure in adventures:
        language = _row_text(adventure, "language")
        locale = LEGACY_LANGUAGE_LOCALES.get(language)
        if locale is None:
            report.errors.append(
                ExportIssue(
                    code="unsupported_language",
                    entity=f"adventure:{adventure['adventure_id']}",
                    message=f"Legacy language {language!r} has no configured locale.",
                )
            )
            continue
        adventures_by_locale.setdefault(locale, []).append(adventure)

    persona_locales: dict[int, set[str]] = {}
    for locale, locale_adventures in adventures_by_locale.items():
        for adventure in locale_adventures:
            for scene in scenes_by_adventure.get(adventure["adventure_id"], []):
                persona_locales.setdefault(scene["persona_id"], set()).add(locale)
    for persona_id, locales in sorted(persona_locales.items()):
        if len(locales) > 1:
            report.warnings.append(
                ExportIssue(
                    code="cross_locale_persona",
                    entity=f"persona:{persona_id}",
                    message=(
                        "Legacy persona is shared across locales and was cloned into: "
                        + ", ".join(sorted(locales))
                        + ". Review the variants before import."
                    ),
                )
            )

    for locale, locale_adventures in sorted(adventures_by_locale.items()):
        locale_root = output_root / locale
        persona_ids = {
            scene["persona_id"]
            for adventure in locale_adventures
            for scene in scenes_by_adventure.get(adventure["adventure_id"], [])
        }
        persona_payloads = []
        persona_content_ids: dict[int, UUID] = {}
        assets_copied = 0

        for persona_id in sorted(persona_ids):
            persona = personas.get(persona_id)
            if persona is None:
                report.errors.append(
                    ExportIssue(
                        code="missing_persona",
                        entity=f"persona:{persona_id}",
                        message=f"A scene references missing persona {persona_id}.",
                    )
                )
                continue
            content_id = _content_uuid("persona-content", persona_id, locale)
            persona_content_ids[persona_id] = content_id
            persona_name = (
                f"{_row_text(persona, 'first_name')} "
                f"{_row_text(persona, 'last_name')}"
            ).strip()
            asset_ref = _copy_managed_asset(
                image_url=_row_text(persona, "image_url"),
                category="personas",
                content_id=content_id,
                static_root=static_root,
                locale_root=locale_root,
                warnings=report.warnings,
                entity=f"persona:{persona_id}",
            )
            assets_copied += int(asset_ref is not None)
            persona_payloads.append(
                {
                    "content_id": content_id,
                    "family_id": _content_uuid("persona-family", persona_id),
                    "slug": f"{_slugify(persona_name, 'persona')}-{persona_id}",
                    "target_locale": locale,
                    "source_content_id": None,
                    "version": 1,
                    "status": "published",
                    "first_name": _row_text(persona, "first_name"),
                    "last_name": _row_text(persona, "last_name"),
                    "nationality": _row_text(persona, "nationality"),
                    "description": _row_text(persona, "description"),
                    "gender": _row_text(persona, "gender"),
                    "age": persona["age"],
                    "role": _row_text(persona, "role"),
                    "asset_ref": asset_ref,
                }
            )

        adventure_payloads = []
        locale_scene_count = 0
        for adventure in locale_adventures:
            adventure_id = adventure["adventure_id"]
            adventure_scenes = scenes_by_adventure.get(adventure_id, [])
            locale_scene_count += len(adventure_scenes)
            content_id = _content_uuid("adventure-content", adventure_id, locale)
            asset_ref = _copy_managed_asset(
                image_url=_row_text(adventure, "image_url"),
                category="adventures",
                content_id=content_id,
                static_root=static_root,
                locale_root=locale_root,
                warnings=report.warnings,
                entity=f"adventure:{adventure_id}",
            )
            assets_copied += int(asset_ref is not None)

            scene_payloads = []
            for scene in adventure_scenes:
                persona_ref = persona_content_ids.get(scene["persona_id"])
                if persona_ref is None:
                    continue
                scene_slug = _slugify(_row_text(scene, "title"), "untitled")
                scene_payloads.append(
                    {
                        "scene_key": f"scene-{scene['scene_id']}-{scene_slug}",
                        "persona_ref": persona_ref,
                        "title": _row_text(scene, "title"),
                        "situation": _row_text(scene, "situation"),
                        "goal": _row_text(scene, "goal"),
                        "steps": _row_text(scene, "steps"),
                        "location": _row_text(scene, "location"),
                        "intro": _row_text(scene, "intro"),
                        "learning_focus": "",
                        "vocabulary": _row_text(scene, "vocabulary"),
                        "grammar": _row_text(scene, "grammar"),
                        "must": _row_text(scene, "must"),
                        "must_not": _row_text(scene, "must_not"),
                        "exit": _row_text(scene, "exit"),
                        "ending": _row_text(scene, "ending"),
                    }
                )

            minutes = adventure["minutes"]
            if minutes is None or str(minutes).strip() == "":
                minutes = min(120, max(5, len(scene_payloads) * 5))
                report.warnings.append(
                    ExportIssue(
                        code="derived_minutes",
                        entity=f"adventure:{adventure_id}",
                        message=f"Missing duration was derived as {minutes} minutes from the scene count.",
                    )
                )
            adventure_payloads.append(
                {
                    "content_id": content_id,
                    "family_id": _content_uuid("adventure-family", adventure_id),
                    "slug": f"{_slugify(_row_text(adventure, 'title'), 'adventure')}-{adventure_id}",
                    "target_locale": locale,
                    "authoring_locale": "en-GB",
                    "source_content_id": None,
                    "version": 1,
                    "status": "published" if adventure["is_active"] else "retired",
                    "title": _row_text(adventure, "title"),
                    "level": _row_text(adventure, "level"),
                    "minutes": minutes,
                    "setting": _row_text(adventure, "setting"),
                    "description": _row_text(adventure, "description"),
                    "intro": _row_text(adventure, "intro"),
                    "objectives": _row_text(adventure, "objectives"),
                    "story_outline": _row_text(adventure, "story_outline"),
                    "cliff_hanger": _row_text(adventure, "cliff_hanger"),
                    "asset_ref": asset_ref,
                    "scenes": scene_payloads,
                }
            )

        try:
            bundle = LocaleBundleV2.model_validate(
                {
                    "schema_version": 2,
                    "bundle_version": 1,
                    "target_locale": locale,
                    "authoring_locale": "en-GB",
                    "personas": persona_payloads,
                    "adventures": adventure_payloads,
                }
            )
        except ValidationError as error:
            report.errors.append(
                ExportIssue(
                    code="bundle_validation_failed",
                    entity=f"locale:{locale}",
                    message=str(error),
                )
            )
            continue

        locale_root.mkdir(parents=True, exist_ok=True)
        content_path = locale_root / "content.json"
        content_path.write_text(
            json.dumps(bundle.model_dump(mode="json"), indent=2, ensure_ascii=False)
            + "\n",
            encoding="utf-8",
        )
        report.bundles.append(
            BundleExportSummary(
                target_locale=locale,
                adventures=len(bundle.adventures),
                scenes=locale_scene_count,
                personas=len(bundle.personas),
                assets_copied=assets_copied,
                content_file=f"{locale}/content.json",
            )
        )

    output_root.mkdir(parents=True, exist_ok=True)
    (output_root / "export-report.json").write_text(
        json.dumps(report.to_dict(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return report


def _count_label(count: int, singular: str) -> str:
    return f"{count} {singular if count == 1 else singular + 's'}"


def main(argv: list[str] | None = None) -> int:
    """Run the preservation export from the repository root or explicit paths."""

    project_root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(
        description="Export the legacy LinguAdventure catalog as v2 locale bundles."
    )
    parser.add_argument(
        "--database",
        type=Path,
        default=project_root / "data" / "linguadventure.sqlite",
    )
    parser.add_argument(
        "--static-root",
        type=Path,
        default=project_root / "static",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=project_root / "Adventure-schemes" / "v2",
    )
    arguments = parser.parse_args(argv)

    report = export_static_content(
        arguments.database,
        arguments.static_root,
        arguments.output,
    )
    for bundle in report.bundles:
        print(
            f"{bundle.target_locale}: "
            f"{_count_label(bundle.adventures, 'adventure')}, "
            f"{_count_label(bundle.scenes, 'scene')}, "
            f"{_count_label(bundle.personas, 'persona')}, "
            f"{_count_label(bundle.assets_copied, 'asset')}"
        )
    for warning in report.warnings:
        print(f"WARNING {warning.code} {warning.entity}: {warning.message}")
    for error in report.errors:
        print(f"ERROR {error.code} {error.entity}: {error.message}")
    print(f"Warnings: {len(report.warnings)}")
    print(f"Errors: {len(report.errors)}")
    return 0 if report.success else 1


if __name__ == "__main__":
    raise SystemExit(main())

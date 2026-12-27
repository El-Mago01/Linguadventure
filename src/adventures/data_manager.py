"""
This module contains the handling of adventure and Student data which is modeled in model-module.
It creates an abstraction layer for the app-module by providing an interface tailored for
the storage of the data or fetching of adventure related data externally by adventure_data_fetcher-module
The service requests will come from the app-module. The data_manager takes of the fulfillment
of these requests by using the partners models and adventure_data_fetcher.
"""

from datetime import UTC
import logging
import os
from typing import Any

from flask import current_app
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError

from src.site_landing.data_manager import StudentDataManager
from sqlalchemy import and_
from src.adventures.helper_functions import delete_saved_image, save_as_image
from src.adventures.authoring_history import (
    AuthoringRevisionHistory,
    legacy_revision_history,
)
from src.adventures.locale_registry import (
    content_slug,
    legacy_language_for_locale,
    normalize_content_locale,
)
from src.adventures.readiness import (
    inspect_authoring_readiness,
    validate_warning_acceptances,
)
from src.support_functions import calculate_progress_percent

from src.models import (
    ADVENTURE_COMPLEXITIES,
    db,
    Adventure,
    AdventureReadinessReview,
    AuthoringRevision,
    Student,
    Student_Adventure,
    Persona,
    Scene,
    Session,
)

sdm = StudentDataManager


def _available_variant_slug(model, target_locale: str, preferred: str) -> str:
    """Return a contract-safe slug not used by another v1 family in a locale."""
    base_slug = content_slug(preferred, fallback="content")
    used_slugs = set(
        db.session.execute(
            db.select(model.slug).where(
                model.target_locale == target_locale,
                model.version == 1,
            )
        ).scalars()
    )
    if base_slug not in used_slugs:
        return base_slug
    suffix = 2
    while True:
        suffix_text = f"-{suffix}"
        candidate = f"{base_slug[:100 - len(suffix_text)]}{suffix_text}"
        if candidate not in used_slugs:
            return candidate
        suffix += 1


def _reservation_is_unstarted(
    reservation: Student_Adventure,
    source_adventure_id: int,
) -> bool:
    """Return whether replacing this reservation preserves all activity."""
    has_sessions = db.session.scalar(
        db.select(db.func.count(Session.session_id)).where(
            Session.adventure_id == source_adventure_id,
            Session.student_id == reservation.student_id,
        )
    ) or 0
    return (
        reservation.completed_scenes == 0
        and reservation.progress_percent == 0
        and not reservation.adventure_completed
        and not has_sessions
    )


def _move_unstarted_reservation(
    reservation: Student_Adventure,
    source_adventure_id: int,
    replacement_adventure_id: int,
) -> bool:
    """Move a reservation only when no learner activity would be lost."""
    if not _reservation_is_unstarted(reservation, source_adventure_id):
        return False

    replacement_scene_count = db.session.scalar(
        db.select(db.func.count(Scene.scene_id)).where(
            Scene.adventure_id == replacement_adventure_id
        )
    ) or 0
    if replacement_scene_count == 0:
        return False

    reservation.adventure_id = replacement_adventure_id
    reservation.current_scene_id = None
    reservation.status_code = "1" + "0" * (replacement_scene_count - 1)
    reservation.status = "Not started"
    reservation.progress_percent = 0.0
    reservation.total_scenes = replacement_scene_count
    reservation.completed_scenes = 0
    reservation.adventure_completed = False
    return True

# =========================================================================
# -------------------------------------------------------------------------
# ************************** AdventureDataManager *************************
# -------------------------------------------------------------------------
# =========================================================================

class AdventureDataManager:
    """
    Data manager class.
    Data manager controls all the db services and the fetching of the required data
    and storing them in the right format

    Knows HOW to retrieve adventure/scene/session/student information
    Knows HOW to store adventure/scene/session/student data
    Knows HOW to update adventure/scene/session/student data
    Knows HOW to delete adventure/scene/session/student data
    """

    def __init__(self):
        pass

    @staticmethod
    def _validate_scene_payloads(
        scenes: list[dict],
        target_locale: str | None = None,
    ) -> tuple[bool, str]:
        if not isinstance(scenes, list) or not scenes:
            return False, "Add at least one scene"
        if len(scenes) > 30:
            return False, "An adventure can contain at most 30 scenes"

        scene_ids = set()
        issues = []
        for index, scene in enumerate(scenes, start=1):
            if not scene.get("persona_id"):
                issues.append(f"Scene {index}: select a persona")
            else:
                try:
                    persona_id = int(scene["persona_id"])
                    if persona_id < 1:
                        raise ValueError
                    selected_persona = db.session.get(Persona, persona_id)
                    if selected_persona is None:
                        issues.append(
                            f"Scene {index}: the selected persona no longer exists; choose another persona"
                        )
                    elif (
                        target_locale
                        and selected_persona.target_locale != target_locale
                    ):
                        issues.append(
                            f"Scene {index}: select a persona for the same target language"
                        )
                    elif selected_persona.status == "retired":
                        issues.append(
                            f"Scene {index}: the selected persona is retired; choose another persona"
                        )
                except (TypeError, ValueError):
                    issues.append(f"Scene {index}: select a valid persona")
            if not str(scene.get("title", "")).strip():
                issues.append(f"Scene {index}: enter a scene title")
            if not str(scene.get("steps", "")).strip():
                issues.append(f"Scene {index}: enter the conversation steps")

            scene_id = scene.get("scene_id")
            if scene_id not in (None, ""):
                try:
                    scene_id = int(scene_id)

                    if scene_id < 1:
                        raise ValueError
                except (TypeError, ValueError):
                    issues.append(
                        f"Scene {index} has an invalid database ID; reload the editor and try again"
                    )
                else:
                    if scene_id in scene_ids:
                        issues.append(
                            f"Scene {index} repeats scene ID {scene_id}; reload the editor and try again"
                        )
                    scene_ids.add(scene_id)
        if issues:
            return False, "; ".join(issues)

        return True, "OK"


    @staticmethod
    def validate_adventure_payload(
        adventure: dict,
        *,
        require_overview_fields: bool,
    ) -> tuple[bool, str]:
        """Return all corrections an administrator can make before saving."""
        issues = []
        required_fields = (
            ("title", "Adventure title is required"),
            ("complexity", "Adventure complexity is required"),
        )
        for field, message in required_fields:
            if require_overview_fields or field in adventure:
                if not str(adventure.get(field, "")).strip():
                    issues.append(message)

        if "complexity" in adventure:
            complexity = str(adventure.get("complexity", "")).strip()
            if complexity and complexity not in ADVENTURE_COMPLEXITIES:
                issues.append(
                    "Adventure complexity must be Simple, Moderate, or Complex"
                )

        locale_was_submitted = (
            "target_locale" in adventure or "language" in adventure
        )
        normalized_target_locale = None
        if require_overview_fields or locale_was_submitted:
            locale_value = adventure.get(
                "target_locale", adventure.get("language", "")
            )
            if not str(locale_value or "").strip():
                issues.insert(1, "Target language is required")
            else:
                try:
                    normalized_target_locale = normalize_content_locale(
                        locale_value
                    )
                except ValueError:
                    issues.insert(1, "Target language is not supported")

        if "minutes" in adventure and adventure["minutes"] not in (None, ""):
            try:
                minutes = int(adventure["minutes"])
                if minutes < 1 or minutes > 120:
                    raise ValueError
            except (TypeError, ValueError):
                issues.append(
                    "Approximate minutes must be between 1 and 120"
                )
        poster_visual_direction = str(
            adventure.get("poster_visual_direction") or ""
        ).strip()
        if len(poster_visual_direction) > 1000:
            issues.append("Poster visual direction must be 1000 characters or fewer")
        scenes_are_valid, scene_reason = (
            AdventureDataManager._validate_scene_payloads(
                adventure.get("scenes"),
                normalized_target_locale,
            )
        )
        if not scenes_are_valid:
            issues.extend(scene_reason.split("; "))
        image_data = adventure.get("image_url")
        if image_data and not (
            isinstance(image_data, str)
            and image_data.startswith("data:image/jpeg;base64,")
        ):
            issues.append(
                "Adventure poster must be a JPEG image; choose the poster again"
            )
        if issues:
            return (
                False,
                "Please correct the following before saving: "
                + "; ".join(issues)
                + ".",
            )

        return True, "OK"


    @staticmethod
    def _apply_scene_data(scene: Scene, scene_data: dict, scene_order_nr: int) -> None:
        scene.scene_order_nr = scene_order_nr
        scene.persona_id = int(scene_data["persona_id"])
        scene.title = scene_data.get("title", "")
        scene.scene_key = scene_data.get("scene_key") or content_slug(
            f"scene-{scene_order_nr}-{scene.title}", fallback=f"scene-{scene_order_nr}"
        )
        scene.situation = scene_data.get("situation", "")
        scene.goal = scene_data.get("goal", "")
        scene.steps = scene_data.get("steps", "")
        scene.location = scene_data.get("location", "")
        scene.intro = scene_data.get("intro", "")
        scene.learning_focus = scene_data.get(
            "learning_focus", scene_data.get("language", "")
        )
        scene.vocabulary = scene_data.get("vocabulary", "")
        scene.grammar = scene_data.get("grammar", "")
        scene.must = scene_data.get("must", "")
        scene.must_not = scene_data.get(
            "must_not",
            scene_data.get("mustNot", ""),
        )
        scene.exit = scene_data.get("exit", "")
        scene.ending = scene_data.get("ending", "")

    @staticmethod
    def _adventure_update_has_changes(
        adventure: Adventure,
        submitted: dict,
        submitted_scenes: list[dict],
    ) -> bool:
        """Compare persisted authoring content without database identities."""

        def text(value) -> str:
            return "" if value is None else str(value)

        field_map = {
            "title": "title",
            "creator": "creator",
            "complexity": "complexity",
            "setting": "setting",
            "description": "description",
            "intro": "intro",
            "objectives": "objectives",
            "storyOutline": "story_outline",
            "cliffhanger": "cliff_hanger",
            "poster_visual_direction": "poster_visual_direction",
        }
        for payload_field, model_field in field_map.items():
            if payload_field in submitted and text(submitted[payload_field]) != text(
                getattr(adventure, model_field)
            ):
                return True

        if "minutes" in submitted and int(submitted["minutes"]) != adventure.minutes:
            return True
        if (
            "authoring_locale" in submitted
            and normalize_content_locale(submitted["authoring_locale"])
            != adventure.authoring_locale
        ):
            return True
        if "image_url" in submitted:
            submitted_image = text(submitted["image_url"])
            if submitted_image != text(adventure.image_url):
                return True

        existing_scenes = db.session.execute(
            db.select(Scene)
            .where(Scene.adventure_id == adventure.adventure_id)
            .order_by(Scene.scene_order_nr)
        ).scalars().all()
        if len(existing_scenes) != len(submitted_scenes):
            return True

        scene_text_fields = (
            "title",
            "situation",
            "goal",
            "steps",
            "location",
            "intro",
            "vocabulary",
            "grammar",
            "must",
            "exit",
            "ending",
        )
        for scene_order_nr, (existing, incoming) in enumerate(
            zip(existing_scenes, submitted_scenes), start=1
        ):
            if int(incoming["persona_id"]) != existing.persona_id:
                return True
            incoming_key = incoming.get("scene_key") or content_slug(
                f"scene-{scene_order_nr}-{incoming.get('title', '')}",
                fallback=f"scene-{scene_order_nr}",
            )
            if text(incoming_key) != text(existing.scene_key):
                return True
            for field in scene_text_fields:
                if text(incoming.get(field, "")) != text(getattr(existing, field)):
                    return True
            incoming_focus = incoming.get(
                "learning_focus", incoming.get("language", "")
            )
            if text(incoming_focus) != text(existing.learning_focus):
                return True
            incoming_must_not = incoming.get(
                "must_not", incoming.get("mustNot", "")
            )
            if text(incoming_must_not) != text(existing.must_not):
                return True

        return False


    # =========================================================================
    # All class definitions related to adventure management
    # =========================================================================

    @staticmethod
    def _serialize_adventure_rows(adventures: list[Adventure]) -> list[dict]:
        """Attach ordered scenes to already-selected adventure editions."""
        serialized = []
        for adventure in adventures:
            item = adventure.serialize()
            scenes = db.session.execute(
                db.select(Scene)
                .where(Scene.adventure_id == adventure.adventure_id)
                .order_by(Scene.scene_order_nr.asc())
            ).scalars().all()
            item["scenes"] = [scene.serialize() for scene in scenes]
            serialized.append(item)
        return serialized

    @staticmethod
    def list_admin_adventures(
        target_locale: str | None = None,
        statuses: set[str] | list[str] | tuple[str, ...] | None = None,
    ) -> list[dict]:
        """List editions for administration, optionally scoped by locale/status."""
        stmt = db.select(Adventure)
        if target_locale:
            try:
                locale = normalize_content_locale(target_locale)
            except ValueError:
                return []
            stmt = stmt.where(Adventure.target_locale == locale)
        if statuses:
            allowed = {"draft", "review", "published", "retired"}
            selected = set(statuses) & allowed
            if not selected:
                return []
            stmt = stmt.where(Adventure.status.in_(selected))
        adventures = db.session.execute(
            stmt.order_by(Adventure.title.asc(), Adventure.version.desc())
        ).scalars().all()
        return AdventureDataManager._serialize_adventure_rows(adventures)

    @staticmethod
    def list_published_adventures(target_locale: str) -> list[dict]:
        """List learner-discoverable editions for one exact locale."""
        try:
            locale = normalize_content_locale(target_locale)
        except ValueError:
            return []
        adventures = db.session.execute(
            db.select(Adventure)
            .where(
                Adventure.target_locale == locale,
                Adventure.status == "published",
            )
            .order_by(Adventure.title.asc())
        ).scalars().all()
        return AdventureDataManager._serialize_adventure_rows(adventures)

    @staticmethod
    def get_localization_source(source_id: int) -> Adventure | None:
        """Return one exact source edition without serializing unrelated data."""
        return db.session.get(Adventure, source_id)

    @staticmethod
    def get_localization_source_scenes(
        source_id: int,
    ) -> list[tuple[Scene, Persona | None]]:
        """Return ordered source scenes with their directly referenced personas."""
        return list(
            db.session.execute(
                db.select(Scene, Persona)
                .outerjoin(Persona, Persona.persona_id == Scene.persona_id)
                .where(Scene.adventure_id == source_id)
                .order_by(Scene.scene_order_nr.asc())
            ).all()
        )

    @staticmethod
    def find_adventure_family_locale_variant(
        family_id,
        target_locale: str,
    ) -> Adventure | None:
        """Return the newest edition in a family/locale across all lifecycles."""
        return db.session.execute(
            db.select(Adventure)
            .where(
                Adventure.family_id == family_id,
                Adventure.target_locale == target_locale,
            )
            .order_by(
                Adventure.version.desc(),
                Adventure.adventure_id.desc(),
            )
        ).scalars().first()

    @staticmethod
    def create_adventure(
        adventure: dict,
        creator: str,
    ) -> tuple[Adventure | None, str, str | None]:
        """
        The received adventure needs to be split apart and then stored in the various databases.

        :param : adventure, a dict which includes the adventure and scene details
        :return: 
        """


        try:
            payload_is_valid, reason = (
                AdventureDataManager.validate_adventure_payload(
                    adventure,
                    require_overview_fields=True,
                )
            )
        except SQLAlchemyError:
            db.session.rollback()
            logging.exception("Could not validate adventure creation data")
            return (
                None,
                "The adventure could not be validated because the database is unavailable. Try again.",
                "storage",
            )
        if not payload_is_valid:
            db.session.rollback()
            return None, reason, "validation"

        scenes = adventure.get("scenes", [])

        try:
            if adventure.get("image_url", ""):
                saved_image_link = save_as_image(adventure.get("image_url", ""), "Adventures")
            else:
                saved_image_link = ""
            target_locale = normalize_content_locale(
                adventure.get("target_locale", adventure.get("language"))
            )
            new_adventure = Adventure(
                title = adventure.get("title",""),
                creator = creator,
                slug=_available_variant_slug(
                    Adventure,
                    target_locale,
                    adventure.get("slug") or adventure.get("title", ""),
                ),
                target_locale=target_locale,
                authoring_locale=normalize_content_locale(
                    adventure.get("authoring_locale", "en-GB")
                ),
                status="draft",
                complexity=str(adventure.get("complexity", "")).lower(),
                minutes = adventure.get("minutes"),
                setting = adventure.get("setting",""),
                description = adventure.get("description", ""),
                intro = adventure.get("intro", ""),
                objectives = adventure.get("objectives",""),
                story_outline = adventure.get("storyOutline",""),
                cliff_hanger = adventure.get("cliffhanger",""),
                poster_visual_direction=str(
                    adventure.get("poster_visual_direction") or ""
                ).strip(),
                image_url = saved_image_link,
            )

            db.session.add(new_adventure)

        # db.session.flush sends the INSERT to the database so movie.movie_id is generated,
        # but the transaction is not permanently committed yet. Commitment follows at
        # db.session.commit
            db.session.flush()
            if not new_adventure.adventure_id:
                raise RuntimeError("Adventure ID not generated")


            for scene_order_nr, scene_data in enumerate(scenes, start=1):
                new_scene = Scene(adventure_id=new_adventure.adventure_id)
                AdventureDataManager._apply_scene_data(
                    new_scene,
                    scene_data,
                    scene_order_nr,
                )
                db.session.add(new_scene)

            db.session.commit()

        except (ValueError, TypeError):
            db.session.rollback()
            return (
                None,
                "The adventure poster could not be read. Choose a valid JPEG image and try again.",
                "validation",
            )
        except (OSError, RuntimeError, SQLAlchemyError):
            db.session.rollback()
            logging.exception("Could not create adventure")
            return (
                None,
                "The adventure could not be saved because of a storage error. Try again. If it continues, contact support.",
                "storage",
            )


        return (
            new_adventure,
            f"Adventure {new_adventure.adventure_id}: {new_adventure.title} created successfully!",
            None,
        )

    @staticmethod
    def _persist_authoring_history(
        adventure: Adventure,
        *,
        history: AuthoringRevisionHistory,
        administrator_id: int | None,
    ) -> None:
        for revision in history.revisions:
            provenance = revision.provenance
            db.session.add(AuthoringRevision(
                adventure_id=adventure.adventure_id,
                revision_number=revision.revision_number,
                workflow=revision.workflow,
                stage=revision.stage,
                operation=revision.operation,
                snapshot_json=revision.snapshot,
                change_json=revision.changed_fields,
                summary=revision.summary,
                administrator_feedback=revision.administrator_feedback,
                created_at=revision.created_at,
                content_fingerprint=revision.content_fingerprint,
                administrator_id=administrator_id,
                parent_revision_number=revision.parent_revision,
                restored_revision_number=revision.restored_revision,
                provenance_available=provenance is not None,
                model_name=provenance.model_name if provenance else None,
                model_temperature=(provenance.temperature if provenance else None),
                prompt_identifier=(provenance.prompt_identifier if provenance else None),
                prompt_fingerprint=(provenance.prompt_fingerprint if provenance else None),
                request_fingerprint=(provenance.request_fingerprint if provenance else None),
                result_fingerprint=(provenance.result_fingerprint if provenance else None),
                provenance_receipt=(provenance.receipt if provenance else None),
                source_content_id=(provenance.source_content_id if provenance else None),
            ))

    @staticmethod
    def list_authoring_revisions(adventure_id: int) -> list[dict] | None:
        if db.session.get(Adventure, adventure_id) is None:
            return None
        revisions = db.session.execute(
            db.select(AuthoringRevision)
            .where(AuthoringRevision.adventure_id == adventure_id)
            .order_by(AuthoringRevision.revision_number)
        ).scalars().all()
        return [AdventureDataManager._revision_summary(row) for row in revisions]

    @staticmethod
    def _revision_summary(row: AuthoringRevision) -> dict:
        timestamp = row.created_at
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=UTC)
        created_at = timestamp.isoformat()
        if created_at.endswith("+00:00"):
            created_at = created_at[:-6] + "Z"
        return {
            "revision_number": row.revision_number,
            "workflow": row.workflow,
            "stage": row.stage,
            "operation": row.operation,
            "summary": row.summary,
            "changed_fields": row.change_json,
            "administrator_feedback": row.administrator_feedback,
            "created_at": created_at,
            "parent_revision": row.parent_revision_number,
            "restored_revision": row.restored_revision_number,
            "content_fingerprint": row.content_fingerprint,
            "provenance_available": row.provenance_available,
            "administrator_id": row.administrator_id,
        }

    @staticmethod
    def get_authoring_revision(
        adventure_id: int,
        revision_number: int,
    ) -> dict | None:
        row = db.session.execute(
            db.select(AuthoringRevision).where(
                AuthoringRevision.adventure_id == adventure_id,
                AuthoringRevision.revision_number == revision_number,
            )
        ).scalar_one_or_none()
        if row is None:
            return None
        result = {
            **AdventureDataManager._revision_summary(row),
            "snapshot": row.snapshot_json,
            "comparison": {
                "previous_revision": row.parent_revision_number,
                "changed_fields": row.change_json,
            },
            "provenance": ({
                "model_name": row.model_name,
                "temperature": row.model_temperature,
                "prompt_identifier": row.prompt_identifier,
                "prompt_fingerprint": row.prompt_fingerprint,
                "request_fingerprint": row.request_fingerprint,
                "result_fingerprint": row.result_fingerprint,
                "source_content_id": (
                    str(row.source_content_id) if row.source_content_id else None
                ),
            } if row.provenance_available else None),
        }
        return result

    @staticmethod
    def get_ai_authoring_usage_summary() -> dict:
        """Summarize accepted authoring revisions without claiming call totals."""
        rows = db.session.execute(
            db.select(
                AuthoringRevision.model_name,
                AuthoringRevision.workflow,
                AuthoringRevision.operation,
                AuthoringRevision.created_at,
            )
        ).all()
        groups: dict[tuple[str, str, str], dict] = {}
        for model_name, workflow, operation, created_at in rows:
            key = (
                str(model_name or "Unavailable (legacy)"),
                str(workflow),
                str(operation),
            )
            group = groups.setdefault(key, {
                "model_name": key[0],
                "workflow": key[1],
                "operation": key[2],
                "accepted_revisions": 0,
                "last_accepted_at": None,
            })
            group["accepted_revisions"] += 1
            if created_at is not None and (
                group["last_accepted_at"] is None
                or created_at > group["last_accepted_at"]
            ):
                group["last_accepted_at"] = created_at

        result_groups = []
        for key in sorted(groups):
            group = groups[key]
            created_at = group["last_accepted_at"]
            result_groups.append({
                **group,
                "last_accepted_at": (
                    created_at.isoformat() if created_at is not None else None
                ),
            })
        return {
            "total_accepted_revisions": len(rows),
            "groups": result_groups,
        }

    @staticmethod
    def get_authoring_readiness(adventure_id: int):
        """Build the current readiness report from persisted authoring data."""
        adventure = db.session.get(Adventure, adventure_id)
        if adventure is None:
            return None
        scenes = db.session.execute(
            db.select(Scene)
            .where(Scene.adventure_id == adventure_id)
            .order_by(Scene.scene_order_nr)
        ).scalars().all()
        persona_ids = {scene.persona_id for scene in scenes if scene.persona_id}
        personas = {}
        if persona_ids:
            personas = {
                persona.persona_id: persona
                for persona in db.session.execute(
                    db.select(Persona).where(Persona.persona_id.in_(persona_ids))
                ).scalars()
            }
        return inspect_authoring_readiness(adventure, scenes, personas)

    @staticmethod
    def submit_adventure_for_review(
        adventure_id: int,
        *,
        content_fingerprint: object,
        warning_acceptances: object,
        administrator_id: int | None,
    ):
        """Atomically save readiness evidence and move a draft to review."""
        try:
            adventure = db.session.get(Adventure, adventure_id)
            if adventure is None:
                return None, None, "Adventure not found.", "not_found"
            if adventure.status != "draft":
                return (
                    None,
                    None,
                    "Only a draft adventure can be submitted for review.",
                    "conflict",
                )
            report = AdventureDataManager.get_authoring_readiness(adventure_id)
            if str(content_fingerprint or "") != report.content_fingerprint:
                return (
                    None,
                    report,
                    "The adventure changed after this readiness report. Run the checks again.",
                    "conflict",
                )
            if not report.ready_for_review:
                return (
                    None,
                    report,
                    "Resolve all blocking readiness checks before submitting for review.",
                    "conflict",
                )
            try:
                accepted = validate_warning_acceptances(
                    {item.code for item in report.warnings},
                    warning_acceptances,
                )
            except ValueError as exc:
                return None, report, str(exc), "validation"

            transition = db.session.execute(
                db.update(Adventure)
                .where(
                    Adventure.adventure_id == adventure_id,
                    Adventure.status == "draft",
                )
                .values(status="review")
            )
            if transition.rowcount != 1:
                db.session.rollback()
                return (
                    None,
                    report,
                    "The adventure status changed. Reload it before submitting for review.",
                    "conflict",
                )
            db.session.add(AdventureReadinessReview(
                adventure_id=adventure_id,
                content_fingerprint=report.content_fingerprint,
                report_json=report.as_dict(),
                warning_acceptances_json=accepted,
                administrator_id=administrator_id,
            ))
            db.session.commit()
            db.session.refresh(adventure)
            return adventure, report, "Adventure submitted for review.", None
        except SQLAlchemyError:
            db.session.rollback()
            logging.exception(
                "Could not submit adventure %s for review", adventure_id
            )
            return (
                None,
                None,
                "The readiness submission could not be saved. Try again.",
                "storage",
            )

    @staticmethod
    def save_generated_adventure_draft(
        project,
        draft,
        creator: str,
        revision_history: AuthoringRevisionHistory | None = None,
        administrator_id: int | None = None,
    ) -> tuple[Adventure | None, dict[str, int], dict[str, int], str, str | None]:
        """Persist an approved AI draft and its new personas in one transaction."""
        resolution_by_key = {
            resolution.proposal_key: resolution
            for resolution in project.persona_resolutions
        }
        reused_personas: dict[str, int] = {}
        created_personas: dict[str, int] = {}

        try:
            for proposal_key, resolution in resolution_by_key.items():
                if resolution.mode != "reuse":
                    continue
                persona = db.session.get(Persona, resolution.persona_id)
                if (
                    persona is None
                    or persona.target_locale != project.brief.target_locale
                    or persona.status == "retired"
                ):
                    db.session.rollback()
                    return (
                        None,
                        {},
                        {},
                        "A selected persona is no longer available. Review the persona choices and try again.",
                        "conflict",
                    )
                reused_personas[proposal_key] = persona.persona_id

            for generated in draft.new_personas:
                new_persona = Persona(
                    first_name=generated.first_name,
                    last_name=generated.last_name,
                    nationality=generated.nationality,
                    description=generated.description,
                    gender=generated.gender,
                    age=generated.age,
                    role=generated.role,
                    portrait_description=generated.portrait_description,
                    target_locale=project.brief.target_locale,
                    status="draft",
                    slug=_available_variant_slug(
                        Persona,
                        project.brief.target_locale,
                        f"{generated.first_name}-{generated.last_name}",
                    ),
                )
                db.session.add(new_persona)
                db.session.flush()
                created_personas[generated.proposal_key] = new_persona.persona_id

            persona_ids = reused_personas | created_personas
            generated_adventure = draft.adventure
            new_adventure = Adventure(
                title=generated_adventure.title,
                creator=creator,
                slug=_available_variant_slug(
                    Adventure,
                    project.brief.target_locale,
                    generated_adventure.title,
                ),
                target_locale=project.brief.target_locale,
                authoring_locale=project.brief.authoring_locale,
                status="draft",
                complexity=generated_adventure.complexity,
                minutes=generated_adventure.minutes,
                setting=generated_adventure.setting,
                description=generated_adventure.description,
                intro=generated_adventure.intro,
                objectives=generated_adventure.objectives,
                story_outline=generated_adventure.story_outline,
                cliff_hanger=generated_adventure.cliff_hanger,
                image_url="",
            )
            db.session.add(new_adventure)
            db.session.flush()

            if revision_history is None:
                revision_history = legacy_revision_history(
                    workflow="creator",
                    project=project,
                    draft=draft,
                )
            if administrator_id is None:
                administrator_id = db.session.scalar(
                    db.select(Student.student_id).where(Student.email == creator)
                )
            AdventureDataManager._persist_authoring_history(
                new_adventure,
                history=revision_history,
                administrator_id=administrator_id,
            )

            for scene_order_nr, generated_scene in enumerate(draft.scenes, start=1):
                scene_data = generated_scene.model_dump(mode="json")
                scene_data["persona_id"] = persona_ids[generated_scene.persona_key]
                new_scene = Scene(adventure_id=new_adventure.adventure_id)
                AdventureDataManager._apply_scene_data(
                    new_scene,
                    scene_data,
                    scene_order_nr,
                )
                db.session.add(new_scene)

            db.session.commit()
        except (KeyError, TypeError, ValueError, RuntimeError, SQLAlchemyError):
            db.session.rollback()
            logging.exception("Could not save generated adventure draft")
            return (
                None,
                {},
                {},
                "The adventure could not be saved because of a storage error. Try again.",
                "storage",
            )

        return (
            new_adventure,
            created_personas,
            reused_personas,
            "Adventure draft saved successfully",
            None,
        )

    @staticmethod
    def save_localized_adventure_draft(
        source_id: int,
        save_request,
        creator: str,
        revision_history: AuthoringRevisionHistory | None = None,
        administrator_id: int | None = None,
    ) -> tuple[Adventure | None, dict[str, int], dict[str, int], str, str | None]:
        """Persist one localized edition and its new personas atomically."""
        project = save_request.project
        draft = save_request.draft
        resolution_by_key = {
            resolution.proposal_key: resolution
            for resolution in project.persona_resolutions
        }
        mapping_by_key = {
            mapping.target_persona_key: mapping
            for mapping in project.plan.persona_mappings
        }
        reused_personas: dict[str, int] = {}
        created_personas: dict[str, int] = {}

        try:
            source = db.session.get(Adventure, source_id)
            if source is None:
                return None, {}, {}, "The source adventure was not found.", "not_found"
            if source.content_id != save_request.source_content_id:
                db.session.rollback()
                return (
                    None,
                    {},
                    {},
                    "The source adventure has changed. Reload it and try again.",
                    "source_content_mismatch",
                )
            if source.status != "published":
                db.session.rollback()
                return (
                    None,
                    {},
                    {},
                    "Only a published adventure can be localized.",
                    "source_not_published",
                )
            existing_target = db.session.execute(
                db.select(Adventure)
                .where(
                    Adventure.family_id == source.family_id,
                    Adventure.target_locale == project.brief.target_locale,
                )
                .order_by(
                    Adventure.version.desc(),
                    Adventure.adventure_id.desc(),
                )
            ).scalars().first()
            if existing_target is not None:
                language = legacy_language_for_locale(
                    project.brief.target_locale
                )
                db.session.rollback()
                return (
                    None,
                    {},
                    {},
                    f"This adventure already has an {language} edition."
                    if language[:1].casefold() in {"a", "e", "i", "o", "u"}
                    else f"This adventure already has a {language} edition.",
                    "target_variant_exists",
                )

            source_persona_ids = {
                mapping.source_persona_content_id
                for mapping in mapping_by_key.values()
                if mapping.source_persona_content_id is not None
            }
            source_personas = {
                persona.content_id: persona
                for persona in db.session.execute(
                    db.select(Persona).where(
                        Persona.content_id.in_(source_persona_ids)
                    )
                ).scalars()
            }

            mapped_source_families = {
                persona.family_id for persona in source_personas.values()
            }
            target_variants_by_family: dict[object, list[Persona]] = {}
            if mapped_source_families:
                for persona in db.session.execute(
                    db.select(Persona).where(
                        Persona.family_id.in_(mapped_source_families),
                        Persona.target_locale == project.brief.target_locale,
                    )
                ).scalars():
                    target_variants_by_family.setdefault(
                        persona.family_id,
                        [],
                    ).append(persona)

            for proposal_key, mapping in mapping_by_key.items():
                if mapping.source_persona_content_id is None:
                    continue
                source_persona = source_personas[
                    mapping.source_persona_content_id
                ]
                family_variants = target_variants_by_family.get(
                    source_persona.family_id,
                    [],
                )
                if not family_variants:
                    continue
                resolution = resolution_by_key[proposal_key]
                allowed_ids = {
                    persona.persona_id
                    for persona in family_variants
                    if persona.status != "retired"
                }
                if not allowed_ids:
                    language = legacy_language_for_locale(
                        project.brief.target_locale
                    )
                    db.session.rollback()
                    return (
                        None,
                        {},
                        {},
                        f"A mapped persona has only retired {language} "
                        "variants. Restore one before continuing.",
                        "persona_reuse_conflict",
                    )
                if (
                    resolution.mode != "reuse"
                    or resolution.persona_id not in allowed_ids
                ):
                    language = legacy_language_for_locale(
                        project.brief.target_locale
                    )
                    db.session.rollback()
                    return (
                        None,
                        {},
                        {},
                        f"A mapped persona already has an {language} variant. "
                        "Reuse that persona instead of creating another."
                        if language[:1].casefold()
                        in {"a", "e", "i", "o", "u"}
                        else (
                            f"A mapped persona already has a {language} "
                            "variant. Reuse that persona instead of creating "
                            "another."
                        ),
                        "persona_reuse_conflict",
                    )

            for proposal_key, resolution in resolution_by_key.items():
                if resolution.mode != "reuse":
                    continue
                persona = db.session.get(Persona, resolution.persona_id)
                if (
                    persona is None
                    or persona.target_locale != project.brief.target_locale
                    or persona.status == "retired"
                ):
                    db.session.rollback()
                    return (
                        None,
                        {},
                        {},
                        "A selected persona is no longer available. Review the persona choices and try again.",
                        "conflict",
                    )
                reused_personas[proposal_key] = persona.persona_id

            for generated in draft.new_personas:
                mapping = mapping_by_key[generated.proposal_key]
                persona_kwargs = {}
                if mapping.source_persona_content_id is not None:
                    source_persona = source_personas[
                        mapping.source_persona_content_id
                    ]
                    persona_kwargs = {
                        "family_id": source_persona.family_id,
                        "source_content_id": source_persona.content_id,
                    }
                new_persona = Persona(
                    **persona_kwargs,
                    first_name=generated.first_name,
                    last_name=generated.last_name,
                    nationality=generated.nationality,
                    description=generated.description,
                    gender=generated.gender,
                    age=generated.age,
                    role=generated.role,
                    portrait_description=generated.portrait_description,
                    target_locale=project.brief.target_locale,
                    version=1,
                    status="draft",
                    slug=_available_variant_slug(
                        Persona,
                        project.brief.target_locale,
                        f"{generated.first_name}-{generated.last_name}",
                    ),
                    image_url="",
                )
                db.session.add(new_persona)
                db.session.flush()
                created_personas[generated.proposal_key] = new_persona.persona_id

            persona_ids = reused_personas | created_personas
            generated_adventure = draft.adventure
            new_adventure = Adventure(
                family_id=source.family_id,
                source_content_id=source.content_id,
                title=generated_adventure.title,
                creator=creator,
                slug=_available_variant_slug(
                    Adventure,
                    project.brief.target_locale,
                    generated_adventure.title,
                ),
                target_locale=project.brief.target_locale,
                authoring_locale=project.brief.authoring_locale,
                version=1,
                status="draft",
                complexity=generated_adventure.complexity,
                minutes=generated_adventure.minutes,
                setting=generated_adventure.setting,
                description=generated_adventure.description,
                intro=generated_adventure.intro,
                objectives=generated_adventure.objectives,
                story_outline=generated_adventure.story_outline,
                cliff_hanger=generated_adventure.cliff_hanger,
                poster_visual_direction="",
                image_url="",
            )
            db.session.add(new_adventure)
            db.session.flush()

            if revision_history is None:
                revision_history = legacy_revision_history(
                    workflow="localizer",
                    project=project,
                    draft=draft,
                )
            if administrator_id is None:
                administrator_id = db.session.scalar(
                    db.select(Student.student_id).where(Student.email == creator)
                )
            AdventureDataManager._persist_authoring_history(
                new_adventure,
                history=revision_history,
                administrator_id=administrator_id,
            )

            for scene_order_nr, generated_scene in enumerate(
                draft.scenes,
                start=1,
            ):
                scene_data = generated_scene.model_dump(mode="json")
                scene_data["persona_id"] = persona_ids[
                    generated_scene.persona_key
                ]
                new_scene = Scene(adventure_id=new_adventure.adventure_id)
                AdventureDataManager._apply_scene_data(
                    new_scene,
                    scene_data,
                    scene_order_nr,
                )
                db.session.add(new_scene)

            db.session.commit()
        except (KeyError, TypeError, ValueError, RuntimeError, SQLAlchemyError):
            db.session.rollback()
            logging.exception("Could not save localized adventure draft")
            return (
                None,
                {},
                {},
                "The localized adventure could not be saved because of a storage error. Try again.",
                "storage",
            )

        return (
            new_adventure,
            created_personas,
            reused_personas,
            "Localized adventure draft saved successfully",
            None,
        )


    @staticmethod
    def get_all_adventures(target_language=None, sorting_command=None) -> list[dict]  |None:
        """
        Interface function for searching for adventures with a specific title within the imdb web-site.
        The search is actually performed by the adventure_data_fetcher module.
        :param target_language:
        :param sorting_command: Indicates how to sort. On what field, and asc or desc.
        :return:
        """

        return AdventureDataManager.list_admin_adventures(target_language)


    @staticmethod
    def get_all_student_adventures(student_id: int, sorting_command: dict|None=None) -> tuple[list[dict] | None, str]:
        """
        returns a list of all adventures for the active Student
        :return:
        """
        if sorting_command is None:
            sorting_command = {"sort_by": "title", "direction": "asc"}

        sort_by = sorting_command.get("sort_by", "title")
        direction = sorting_command.get("direction", "asc")

        stmt = (db.select(Adventure, Student_Adventure)
                .join(Student_Adventure, Student_Adventure.adventure_id==Adventure.adventure_id)
                .where(Student_Adventure.student_id==student_id))
        if sort_by == "title":
            if direction == "asc":
                stmt = stmt.order_by(Adventure.title.asc())
            else:
                stmt = stmt.order_by(Adventure.title.desc())
        else:
            if direction == "asc":
                stmt = stmt.order_by(Adventure.creator.asc())
            else:
                stmt = stmt.order_by(Adventure.creator.desc())

        all_adventures = db.session.execute(stmt).all()

        # serializing the data of the 2 tables combined:
        # One important consideration: duplicate keys
        # When both dictionaries contain the same key, the value from the last dictionary takes precedence.
        # i.e. in this case student_adventure
        all_serialized_adventures  = [
            {
                **adventure.serialize(), # the ** is for dictionary unpacking
                "content_status": adventure.status,
                **student_adventure.serialize()
            }
            for adventure, student_adventure in all_adventures
        ]
        all_adventures = []
        for a_serialized_adventure in all_serialized_adventures:
            stmt = db.select(Scene).join(Adventure,
                Adventure.adventure_id == Scene.adventure_id).where(Adventure.adventure_id == a_serialized_adventure.get("adventure_id", -1))
            scenes = db.session.execute(stmt).scalars().all()
            if len(scenes) < 1:
                return None, "No scenes found for this adventure. An adventure must have at least 1 scene"
            a_serialized_adventure["scenes"] = [scene.serialize() for scene in scenes]
            all_adventures.append(a_serialized_adventure)
        if len(all_adventures) == 0:
            return all_adventures, "No adventures stored in database."
        return all_adventures, "OK"

    @staticmethod
    def get_all_adventures_for_student(student_id: int, sorting_command: dict|None=None) -> list[dict] | None:
        """
        Returns a list of all adventures for the student matching the student_id that matches the target language the student
        wants to learn
        :return:
        """
        if sorting_command is None:
            sorting_command = {"sort_by": "title", "direction": "asc"}

        sort_by = sorting_command.get("sort_by", "title")
        direction = sorting_command.get("direction", "asc")

        target_locale, reason = StudentDataManager.get_student_target_locale(
            student_id
        )
        if target_locale is None:
            return None
        try:
            retired_reservations = db.session.execute(
                db.select(Adventure, Student_Adventure)
                .join(
                    Student_Adventure,
                    Student_Adventure.adventure_id
                    == Adventure.adventure_id,
                )
                .where(
                    Student_Adventure.student_id == student_id,
                    Adventure.target_locale == target_locale,
                    Adventure.status == "retired",
                )
            ).all()
            reconciled = False
            for retired, reservation in retired_reservations:
                replacement = db.session.execute(
                    db.select(Adventure)
                    .where(
                        Adventure.family_id == retired.family_id,
                        Adventure.target_locale == retired.target_locale,
                        Adventure.status == "published",
                    )
                    .order_by(Adventure.version.desc())
                ).scalars().first()
                if replacement is None:
                    continue
                existing_replacement = db.session.get(
                    Student_Adventure,
                    (replacement.adventure_id, student_id),
                )
                if existing_replacement is not None:
                    if _reservation_is_unstarted(
                        reservation,
                        retired.adventure_id,
                    ):
                        db.session.delete(reservation)
                        reconciled = True
                    continue
                reconciled = _move_unstarted_reservation(
                    reservation,
                    retired.adventure_id,
                    replacement.adventure_id,
                ) or reconciled
            if reconciled:
                db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            logging.exception(
                "Could not reconcile learner %s with current adventure editions",
                student_id,
            )
        stmt = (db.select(Adventure, Student_Adventure)
                .join(Student_Adventure, Student_Adventure.adventure_id==Adventure.adventure_id)
                .where(
                    and_(
                        Student_Adventure.student_id==student_id,
                        Adventure.target_locale == target_locale
                    )
                )
        )
        if sort_by == "title":
            if direction == "asc":
                stmt = stmt.order_by(Adventure.title.asc())
            else:
                stmt = stmt.order_by(Adventure.title.desc())
        else:
            if direction == "asc":
                stmt = stmt.order_by(Adventure.creator.asc())
            else:
                stmt = stmt.order_by(Adventure.creator.desc())

        rows = db.session.execute(stmt).all()
        serialized = []
        for adventure, student_adventure in rows:
            item = {
                **adventure.serialize(),
                "content_status": adventure.status,
                **student_adventure.serialize(),
            }
            scenes = db.session.execute(
                db.select(Scene)
                .where(Scene.adventure_id == adventure.adventure_id)
                .order_by(Scene.scene_order_nr.asc())
            ).scalars().all()
            item["scenes"] = [scene.serialize() for scene in scenes]
            serialized.append(item)
        return serialized


    @staticmethod
    def get_adventure(adventure_id: int) -> dict | None:
        """
        returns an adventure object with the provided adventure_id or none if the adventure_id is not found.
        :param adventure_id:
        :return:
        """

        if not AdventureDataManager.adventure_exists(adventure_id):
            return None
        stmt = db.select(Adventure).where(
            Adventure.adventure_id == adventure_id)
        adventure = db.session.execute(stmt).scalars().one()
        an_adventure = adventure.serialize()
        an_adventure["scenes"], reason = AdventureDataManager.get_all_scenes(adventure_id)
        return an_adventure


    @staticmethod
    def adventure_exists(adventure_id: int) -> bool:
        """
        Checks if the received adventure_id exists in the database
        :param adventure_id: 

        :return: boolean -> True if the adventure exists, False otherwise
        """

        stmt = db.select(Adventure).where(Adventure.adventure_id == adventure_id)
        existing_adventures = db.session.execute(stmt).scalars().all()

        if len(existing_adventures) == 1:
            return True
        return False

    @staticmethod
    def adventure_access_for_student(
        adventure_id: int,
        student_id: int,
        *,
        require_reservation: bool,
    ) -> tuple[bool, str]:
        """Authorize an exact content edition for a learner's current locale."""
        adventure = db.session.get(Adventure, adventure_id)
        if adventure is None:
            return False, "Adventure not found"
        target_locale, reason = StudentDataManager.get_student_target_locale(
            student_id
        )
        if target_locale is None:
            return False, reason
        if adventure.target_locale != target_locale:
            return False, "Adventure target locale does not match learner locale"
        is_reserved = AdventureDataManager.student_adventure_exists(
            adventure_id, student_id
        )
        if require_reservation and not is_reserved:
            return False, "Adventure is not reserved by this learner"
        if not is_reserved and adventure.status != "published":
            return False, "Adventure is not published"
        return True, "OK"


    @staticmethod
    def update_adventure(
        adventure_id: int,
        updated_adventure_data: dict,
    ) -> tuple[Adventure | None, str, str | None, str | None]:
        """
        Update the user_name of the User object that has the provided user_id
        :param adventure_id:
        :param updated_adventure_data:
        :return:
        """

        try:
            adventure_id = int(adventure_id)
        except (TypeError, ValueError):
            return (
                None,
                "Adventure ID is invalid. Return to Adventure Administration and reopen the adventure.",
                "validation",
                None,
            )

        try:
            payload_is_valid, reason = (
                AdventureDataManager.validate_adventure_payload(
                    updated_adventure_data,
                    require_overview_fields=False,
                )
            )
        except SQLAlchemyError:
            db.session.rollback()
            logging.exception("Could not validate adventure update data")
            return (
                None,
                "The adventure could not be validated because the database is unavailable. Try again.",
                "storage",
                None,
            )
        if not payload_is_valid:
            db.session.rollback()
            return None, reason, "validation", None

        updated_scene_data = updated_adventure_data["scenes"]

        try:
            stmt = db.select(Adventure).where(Adventure.adventure_id == adventure_id)
            adventure_to_update = db.session.execute(stmt).scalars().one_or_none()
            if adventure_to_update is None:
                return (
                    None,
                    f"Adventure {adventure_id} no longer exists. Return to Adventure Administration and reopen it.",
                    "not_found",
                    None,
                )

            if "language" in updated_adventure_data or "target_locale" in updated_adventure_data:
                submitted_locale = normalize_content_locale(
                    updated_adventure_data.get(
                        "target_locale", updated_adventure_data.get("language")
                    )
                )
                if submitted_locale != adventure_to_update.target_locale:
                    return (
                        None,
                        "The target locale of an existing adventure cannot be changed.",
                        "validation",
                        None,
                    )

            scenes_are_valid, scene_reason = (
                AdventureDataManager._validate_scene_payloads(
                    updated_scene_data,
                    adventure_to_update.target_locale,
                )
            )
            if not scenes_are_valid:
                return None, scene_reason, "validation", None

            if not AdventureDataManager._adventure_update_has_changes(
                adventure_to_update,
                updated_adventure_data,
                updated_scene_data,
            ):
                return adventure_to_update, "No changes to save", None, "unchanged"

            if adventure_to_update.status in {"published", "retired"}:
                next_version = db.session.scalar(
                    db.select(db.func.max(Adventure.version)).where(
                        Adventure.family_id == adventure_to_update.family_id,
                        Adventure.target_locale == adventure_to_update.target_locale,
                    )
                ) or adventure_to_update.version
                versioned_adventure = Adventure(
                    family=adventure_to_update.family,
                    source_content_id=adventure_to_update.source_content_id,
                    slug=adventure_to_update.slug,
                    target_locale=adventure_to_update.target_locale,
                    authoring_locale=adventure_to_update.authoring_locale,
                    version=next_version + 1,
                    status="draft",
                    title=updated_adventure_data.get(
                        "title", adventure_to_update.title
                    ),
                    creator=updated_adventure_data.get(
                        "creator", adventure_to_update.creator
                    ),
                    complexity=updated_adventure_data.get(
                        "complexity", adventure_to_update.complexity
                    ),
                    minutes=updated_adventure_data.get(
                        "minutes", adventure_to_update.minutes
                    ),
                    setting=updated_adventure_data.get(
                        "setting", adventure_to_update.setting
                    ),
                    description=updated_adventure_data.get(
                        "description", adventure_to_update.description
                    ),
                    intro=updated_adventure_data.get(
                        "intro", adventure_to_update.intro
                    ),
                    objectives=updated_adventure_data.get(
                        "objectives", adventure_to_update.objectives
                    ),
                    story_outline=updated_adventure_data.get(
                        "storyOutline", adventure_to_update.story_outline
                    ),
                    cliff_hanger=updated_adventure_data.get(
                        "cliffhanger", adventure_to_update.cliff_hanger
                    ),
                    poster_visual_direction=updated_adventure_data.get(
                        "poster_visual_direction",
                        adventure_to_update.poster_visual_direction,
                    ),
                    image_url=adventure_to_update.image_url,
                )
                if "language" in updated_adventure_data or "target_locale" in updated_adventure_data:
                    versioned_adventure.target_locale = normalize_content_locale(
                        updated_adventure_data.get(
                            "target_locale", updated_adventure_data.get("language")
                        )
                    )
                if "authoring_locale" in updated_adventure_data:
                    versioned_adventure.authoring_locale = normalize_content_locale(
                        updated_adventure_data["authoring_locale"]
                    )
                if "image_url" in updated_adventure_data:
                    image_data = updated_adventure_data["image_url"]
                    versioned_adventure.image_url = (
                        save_as_image(image_data, "Adventures")
                        if image_data
                        else ""
                    )
                db.session.add(versioned_adventure)
                db.session.flush()
                for scene_order_nr, scene_data in enumerate(
                    updated_scene_data, start=1
                ):
                    versioned_scene = Scene(
                        adventure_id=versioned_adventure.adventure_id
                    )
                    AdventureDataManager._apply_scene_data(
                        versioned_scene, scene_data, scene_order_nr
                    )
                    db.session.add(versioned_scene)
                db.session.commit()
                return (
                    versioned_adventure,
                    "Published adventure preserved; a new draft version was created",
                    None,
                    "version_created",
                )

            adventure_fields = {
                "title": "title",
                "creator": "creator",
                "complexity": "complexity",
                "minutes": "minutes",
                "setting": "setting",
                "description": "description",
                "intro": "intro",
                "objectives": "objectives",
                "storyOutline": "story_outline",
                "cliffhanger": "cliff_hanger",
                "poster_visual_direction": "poster_visual_direction",
            }
            for payload_field, model_field in adventure_fields.items():
                if payload_field in updated_adventure_data:
                    setattr(
                        adventure_to_update,
                        model_field,
                        updated_adventure_data[payload_field],
                    )

            if "language" in updated_adventure_data or "target_locale" in updated_adventure_data:
                adventure_to_update.target_locale = normalize_content_locale(
                    updated_adventure_data.get(
                        "target_locale", updated_adventure_data.get("language")
                    )
                )
            if "authoring_locale" in updated_adventure_data:
                adventure_to_update.authoring_locale = normalize_content_locale(
                    updated_adventure_data["authoring_locale"]
                )

            if "image_url" in updated_adventure_data:
                image_data = updated_adventure_data["image_url"]
                adventure_to_update.image_url = (
                    save_as_image(image_data, "Adventures")
                    if image_data
                    else ""
                )

            existing_scenes = db.session.execute(
                db.select(Scene).where(Scene.adventure_id == adventure_id)
            ).scalars().all()
            existing_scenes_by_id = {
                scene.scene_id: scene for scene in existing_scenes
            }
            retained_scene_ids = set()

            # Move draft-scene identities out of the final uniqueness space so
            # reordering and key changes remain atomic on SQLite.
            for scene in existing_scenes:
                scene.scene_order_nr += 1000
                scene.scene_key = f"staged-{scene.scene_id}-{scene.scene_key}"[:100]
            db.session.flush()

            for scene_order_nr, scene_data in enumerate(updated_scene_data, start=1):
                scene_id = scene_data.get("scene_id")
                if scene_id in (None, ""):
                    scene_to_update = Scene(adventure_id=adventure_id)
                    db.session.add(scene_to_update)
                else:
                    scene_id = int(scene_id)
                    scene_to_update = existing_scenes_by_id.get(scene_id)
                    if scene_to_update is None:
                        db.session.rollback()
                        return (
                            None,
                            f"Scene {scene_order_nr} no longer belongs to this adventure. Reload the editor and apply your changes again.",
                            "conflict",
                            None,
                        )
                    retained_scene_ids.add(scene_id)

                AdventureDataManager._apply_scene_data(
                    scene_to_update,
                    scene_data,
                    scene_order_nr,
                )

            for scene in existing_scenes:
                if scene.scene_id not in retained_scene_ids:
                    db.session.delete(scene)

            if adventure_to_update.status == "review":
                adventure_to_update.status = "draft"

            db.session.commit()
            return (
                adventure_to_update,
                "Adventure updated successfully",
                None,
                "updated",
            )
        except (ValueError, TypeError):
            db.session.rollback()
            return (
                None,
                "The adventure contains a value that could not be processed. Review the fields and try again.",
                "validation",
                None,
            )
        except (OSError, RuntimeError, SQLAlchemyError):
            db.session.rollback()
            logging.exception("Could not update adventure %s", adventure_id)
            return (
                None,
                "The adventure could not be saved because of a storage error. Try again. If it continues, contact support.",
                "storage",
                None,
            )
        #     return None
        #
        # if not isinstance(updated_adventure_data, dict):
        #     return None
        #
        # updated_scene_data = updated_adventure_data.get("scenes")
        # scenes_are_valid, _ = AdventureDataManager._validate_scene_payloads(
        #     updated_scene_data
        # )
        # if not scenes_are_valid:
        #     db.session.rollback()
        #     return None
        #
        # try:
        #     stmt = db.select(Adventure).where(Adventure.adventure_id == adventure_id)
        #     adventure_to_update = db.session.execute(stmt).scalars().one_or_none()
        #     if adventure_to_update is None:
        #         return None
        #
        #     adventure_fields = {
        #         "title": "title",
        #         "creator": "creator",
        #         "language": "language",
        #         "level": "level",
        #         "minutes": "minutes",
        #         "setting": "setting",
        #         "description": "description",
        #         "intro": "intro",
        #         "objectives": "objectives",
        #         "storyOutline": "story_outline",
        #         "cliffhanger": "cliff_hanger",
        #     }
        #     for payload_field, model_field in adventure_fields.items():
        #         if payload_field in updated_adventure_data:
        #             setattr(
        #                 adventure_to_update,
        #                 model_field,
        #                 updated_adventure_data[payload_field],
        #             )
        #
        #     if "image_url" in updated_adventure_data:
        #         image_data = updated_adventure_data["image_url"]
        #         adventure_to_update.image_url = (
        #             save_as_image(image_data, "Adventures")
        #             if image_data
        #             else ""
        #         )
        #
        #     existing_scenes = db.session.execute(
        #         db.select(Scene).where(Scene.adventure_id == adventure_id)
        #     ).scalars().all()
        #     existing_scenes_by_id = {
        #         scene.scene_id: scene for scene in existing_scenes
        #     }
        #     retained_scene_ids = set()
        #
        #     for scene_order_nr, scene_data in enumerate(updated_scene_data, start=1):
        #         scene_id = scene_data.get("scene_id")
        #         if scene_id in (None, ""):
        #             scene_to_update = Scene(adventure_id=adventure_id)
        #             db.session.add(scene_to_update)
        #         else:
        #             scene_id = int(scene_id)
        #             scene_to_update = existing_scenes_by_id.get(scene_id)
        #             if scene_to_update is None:
        #                 raise ValueError(
        #                     f"Scene {scene_id} does not belong to adventure {adventure_id}"
        #                 )
        #             retained_scene_ids.add(scene_id)
        #
        #         AdventureDataManager._apply_scene_data(
        #             scene_to_update,
        #             scene_data,
        #             scene_order_nr,
        #         )
        #
        #     for scene in existing_scenes:
        #         if scene.scene_id not in retained_scene_ids:
        #             db.session.delete(scene)
        #
        #     db.session.commit()
        #     return adventure_to_update
        # except (ValueError, TypeError, SQLAlchemyError):
        #     db.session.rollback()
        #     return None


    @staticmethod
    def act_deact_adventure(adventure_id: int, act_deact: bool) -> bool:
        """
        Activates or deactivates the adventure indicated via the adventure_id

        :param adventure_id: adventure identifier
        :param act_deact: boolean -> True if the adventure should be activated, False otherwise
        :return: The Adventure object fitting the adventure_id or None if the adventure does not exist in the DB
        """


        try:
            stmt = db.select(Adventure).where(
                Adventure.adventure_id == adventure_id
            )
            selected_adventure = (
                db.session.execute(stmt).scalars().one_or_none()
            )

            if not selected_adventure:
                return False
            if act_deact:
                if selected_adventure.status != "review":
                    return False
                previously_published = db.session.execute(
                    db.select(Adventure).where(
                        Adventure.family_id == selected_adventure.family_id,
                        Adventure.target_locale
                        == selected_adventure.target_locale,
                        Adventure.status == "published",
                        Adventure.adventure_id
                        != selected_adventure.adventure_id,
                    )
                ).scalars().all()
                for edition in previously_published:
                    edition.status = "retired"
                    reservations = db.session.execute(
                        db.select(Student_Adventure).where(
                            Student_Adventure.adventure_id
                            == edition.adventure_id
                        )
                    ).scalars().all()
                    for reservation in reservations:
                        _move_unstarted_reservation(
                            reservation,
                            edition.adventure_id,
                            selected_adventure.adventure_id,
                        )
                selected_adventure.status = "published"
            else:
                if selected_adventure.status != "published":
                    return False
                selected_adventure.status = "retired"
            db.session.commit()
            return True
        except SQLAlchemyError:
            db.session.rollback()
            logging.exception(
                "Could not update lifecycle for adventure %s",
                adventure_id,
            )
            return False


    @staticmethod
    def delete_adventure(adventure_id: int, commit: bool = True) -> Adventure | None:
        """
        Deletes the adventure from the adventure table

        :param adventure_id: adventure identifier
        :param commit: An indicator if the commit should be given or if the commit will be
                       done outside of this function

        :return: The Adventure object fitting the adventure_id or None if the adventure does not exist in the DB
        """

        if not AdventureDataManager.adventure_exists(adventure_id):
            return None
        try:
            stmt = db.select(Adventure).where(Adventure.adventure_id == adventure_id)
            adventure_to_delete = db.session.execute(stmt).scalars().one_or_none()
            if adventure_to_delete is None:
                return None
            if adventure_to_delete.status in {"published", "retired"}:
                adventure_to_delete.status = "retired"
                if commit:
                    db.session.commit()
                return adventure_to_delete
            progress_references = db.session.scalar(
                db.select(db.func.count())
                .select_from(Student_Adventure)
                .where(Student_Adventure.adventure_id == adventure_id)
            )
            session_references = db.session.scalar(
                db.select(db.func.count())
                .select_from(Session)
                .where(Session.adventure_id == adventure_id)
            )
            if progress_references or session_references:
                return None
            db.session.execute(
                db.delete(AuthoringRevision).where(
                    AuthoringRevision.adventure_id == adventure_id
                )
            )
            db.session.execute(
                db.delete(AdventureReadinessReview).where(
                    AdventureReadinessReview.adventure_id == adventure_id
                )
            )
            db.session.delete(adventure_to_delete)
            db.session.flush()

            stmt = db.select(Scene).where(Scene.adventure_id == adventure_id)
            scenes_to_delete = db.session.execute(stmt).scalars().all()
            for scene_to_delete in scenes_to_delete:
                db.session.delete(scene_to_delete)
                db.session.flush()
            if commit:
                db.session.commit()
        except OperationalError:
            logging.error(
                f"Fatal error while deleting adventure {adventure_id} from database")
            db.session.rollback()
            return None
        image_to_delete = adventure_to_delete.image_url
        if image_to_delete:
            try:
                os.remove(image_to_delete)
            except FileNotFoundError:
                logging.error(f"Image {image_to_delete} not found")

        return adventure_to_delete


    @staticmethod
    def reserve_adventure(adventure_id: int, student_id: int) -> tuple[None, str] | tuple[
        list[dict[Any, Any] | Student_Adventure], str] | tuple[list[dict[Any, Any]], str]:
        """
        Reserves an adventure for a student and returns the student adventure object
        The scene_status that is stored in the student_adventure object has the following codification:
        Each character in the scene_status represents if a scene is locked played by a student together
        with the status of that scene ("achieved", "started" "blocked").
        '0' indicates that the scene is blocked,
        '1' indicates that the scene is available / unblocked
        '2' indicates that the scene was already played by the student and he/she achieved the goal.

        E.g. scene_status = "2100" means:
        Scene 0 was already played by the student
        Scene 1 is available to be played by the student
        Scene 2 is blocked
        Scene 3 is blocked

        The initial code for a 4-scene adventure is : "1000
        """
        if not AdventureDataManager.adventure_exists(adventure_id):
            return None, "Adventure does not exist"

        if not sdm.student_exists(student_id):
            return None, "Student does not exist"

        adventure_record = db.session.get(Adventure, adventure_id)
        if adventure_record is None:
            return None, f"Adventure with id {adventure_id} is not found"

        if not sdm.student_is_active(student_id):
            return None, "Student is not active"

        student_locale, reason = sdm.get_student_target_locale(student_id)
        if student_locale is None:
            return None, f"Student did not set a language to learn in the profile. Reason: {reason}"

        if adventure_record.target_locale != student_locale:
            return None, f"The language of the adventure does not match the language the student wants to learn. Reason: {reason}"

        # check if the student has already reserved this adventure
        if AdventureDataManager.student_adventure_exists(adventure_id, student_id):
            student_adventure, reason = AdventureDataManager.get_student_adventure(adventure_id, student_id, False)
            if student_adventure is None:
                return None, f"Student adventure does not exist. Reason {reason}"
            return [student_adventure], "Student has already reserved this adventure"

        if adventure_record.status != "published":
            return None, "Adventure is not published"

        nr_of_scenes=AdventureDataManager.get_number_of_scenes(adventure_id)
        status_code = "1"
        for i in range(1, nr_of_scenes):
            status_code += "0"

        new_student_adventure = Student_Adventure(
            adventure_id=adventure_id,
            student_id=student_id,
            current_scene_id=None,  # No current_scene selected yet
            status_code=status_code,
            adventure_achievement = "",
            estimated_CEFR_level="Not measured",
            strengths="",
            areas_to_improve="",
            practice_tips="",
            status="Not started",
            progress_percent=0.0,
            total_scenes=nr_of_scenes,
            completed_scenes=0,
            adventure_completed=False,
        )
        try:
            db.session.add(new_student_adventure)
            db.session.commit()
        except (OperationalError, IntegrityError) as e:
            return None, f"New student_adventure could not be stored in table. Reason: {e}"
        new_student_adventure = new_student_adventure.serialize()
        return [new_student_adventure], "Storage successful!"


    @staticmethod
    def get_scene_status(adventure_id:int, student_id:int, scene_id:int)->tuple[bool, str]:
        """
        Fetch and analyze the status_code for a specific scene_id for a specific adventure/student_id
        E.g. status_code = "2100" means:
        Scene 0 was already played by the student
        Scene 1 is available to be played by the student
        Scene 2 is blocked
        Scene 3 is blocked
        if is_scene_unlocked is requested for
        :param adventure_id:
        :param scene_id:
        :param student_id:
        :return:
        """
        adventure = AdventureDataManager.get_adventure(adventure_id)
        if adventure is None:
            return False, "No adventure found"
        if adventure.get("status") not in {"published", "retired"}:
            return False, "Adventure is not playable"
        if not sdm.student_is_active(student_id):
            return False, "Student is not active"

        # check if the student has already reserved this adventure
        if not AdventureDataManager.student_adventure_exists(adventure_id, student_id):
            return False, "Adventure not yet reserved for this student"
        student_adventure, reason = AdventureDataManager.get_student_adventure(adventure_id, student_id, False)
        if not student_adventure:
            return False, f"Adventure reserved for this student, but was not found in the database. Reason : {reason}"
        if not isinstance(student_adventure, dict):
            return False, f"Could not get the adventure for this student. Reason: wrong type received: {type(student_adventure)}"
        if len(student_adventure) == 0 or not isinstance(student_adventure, dict):
            return False, "student_adventure cannot be empty and in it's list there must be a dict"
        status_code = student_adventure["status_code"]
        scene_to_check = AdventureDataManager.get_scene_by_id(scene_id)
        if scene_to_check is None:
            return False, "Scene not found"
        scene_to_check = scene_to_check.serialize()
        if not "scene_order_nr" in scene_to_check:
            return False, "Scene order number not found"
        scene_order_nr = scene_to_check["scene_order_nr"]
        if not isinstance(status_code, str) or not isinstance(scene_order_nr, int):
            return False, "status_code must be a string"
        status_code_scene = status_code[scene_order_nr-1]
        if status_code_scene == '2':
            return True, "Achieved"
        elif status_code_scene == '1':
            return True, "Ongoing"
        elif status_code_scene == '0':
            return False, "Blocked"

        return False, "WRONGLY STORED STATUS_CODE"


    @staticmethod
    def complete_and_unlock_scene(adventure_id: int, current_scene_id: int, student_id: int) -> tuple[bool|None, str]:
        """
        Update the status code of current and next scene in the list. E.g. if such a request arrives the following
        take place to update the status_code in the student_adventure table:
        1. get the scene details for received adventure_id
        2. get the student_adventure details for the received adventure_id and student_id
        3. using the current_scene_id, identify the current and next scene_index.
        4. Update the status code for the current and next scene_index
        E.g. if current status_code = "2100" and the received current_scene_id indicates the 2nd index :
        "2100" should become "2210". Each index has the following meaning:
        Scene 0 was already played by the student
        Scene 1 is available to be played by the student
        Scene 2 is blocked
        Scene 3 is blocked
        if is_scene_unlocked is requested for
        :param adventure_id:
        :param current_scene_id:
        :param student_id:
        :return: bool
        """
        scenes, reason = AdventureDataManager.get_all_scenes(adventure_id)
        # The scenes are already ordered by the scene_order_nr

        if scenes is None or len(scenes) == 0:
            return None, f"No scenes found. Reason {reason}"

        # check if the student has already been reserved this adventure
        if not AdventureDataManager.student_adventure_exists(adventure_id, student_id):
            return None, "Adventure not yet reserved for this student"
        student_adventure, reason = AdventureDataManager.get_student_adventure(adventure_id, student_id, True)
        if student_adventure is None:
            return None, f"No adventure registration found for this student. Reason: {reason}"

        if not isinstance(student_adventure, Student_Adventure):
            return None, "Adventure reserved for this student, but was not found in the database"

        #from the student_adventure table, fetch the status_code (the dict located in the first element of the tuple)
        status_code = student_adventure.status_code
        if len(status_code) != len(scenes):
            return None, "There is a mismatch in length between number of scenes and number of status codes"
        # set the status code for this scene to '2' and for a next scene to '1'. I.e. open the next scene.
        for index in range(len(scenes)):
            if not isinstance(scenes[index], dict):
                return None, "Wrongly stored scenes object. A scene within the scenes list must be a dictionary"
            if scenes[index].get("scene_id", -1) == current_scene_id:
                status_code = status_code[:index] + '2' + status_code[index+1:]
                if index < len(scenes) - 1 and status_code[index + 1] == "0":
                    status_code = status_code[:index+1] + '1' + status_code[index+2:]
                student_adventure.status_code = status_code
                student_adventure.completed_scenes = status_code.count("2")
                student_adventure.progress_percent = calculate_progress_percent(status_code)
                available_scene_index = status_code.find("1")
                if available_scene_index >= 0:
                    student_adventure.current_scene_id = scenes[available_scene_index]["scene_id"]
                else:
                    student_adventure.current_scene_id = current_scene_id
                if student_adventure.completed_scenes == len(scenes):
                    student_adventure.status = "completed"
                else:
                    student_adventure.status = "ongoing"
        db.session.commit()
        return True, "Status updated. Next scene unlocked"

    @staticmethod
    def all_scenes_completed(adventure_id: int, student_id:int) -> bool:

        # check if the student has already reserved this adventure
        if not AdventureDataManager.student_adventure_exists(adventure_id, student_id):
            return False
        student_adventure, reason = AdventureDataManager.get_student_adventure(adventure_id, student_id, False)
        if student_adventure is None:
            return False


        if not isinstance(student_adventure, dict):
            return False

        if not student_adventure["status_code"]:
            return False
        status_code =  student_adventure["status_code"]
        if '0' in status_code or '1' in status_code:
            return False
        wanted_status_code = "2" * len(status_code)
        if status_code == wanted_status_code:
            return True
        return False

    @staticmethod
    def scene_is_last(adventure_id: int, scene_id: int) -> tuple[bool,str]:
        """
        Checks if the provided scene is indeed the last scene of this adventure
        Algorithm:
        1. get all the scenes that belong to the adventure, each scene includes an order number
        2. The order number of the last scene is determined by the number of scenes for the adventure.
           I.e. if an adventure has 2 scenes, the order-nr of the last scene must be 2.
        3. For each scene, check if the scene_id matches.
            - if the scene_id matches, check if the order number of that scene matches the number of scenes in the adventure
        :param adventure_id:
        :param scene_id:
        :return:
        """
        scenes, reason = AdventureDataManager.get_all_scenes(adventure_id)
        # The scenes are already ordered by the scene_order_nr

        if scenes is None or len(scenes) == 0:
            return False, f"No scenes found. Reason: {reason}"
        number_of_scenes = len(scenes)
        for a_scene in scenes:
            if not isinstance(a_scene, dict):
                return False, "Scene is not a dict"
            if not "scene_order_nr" in a_scene or not "scene_id" in a_scene:
                return False, f"No scene - {a_scene} is corrupted as it fails required information, i.e. scene_order_nr and scene_id"
            if a_scene["scene_id"] == scene_id:
                if a_scene["scene_order_nr"] == number_of_scenes:
                    return True, ""

        return False, f"Scene is not the last scene"

    @staticmethod
    def scene_is_unlocked(adventure_id:int, student_id:int, scene_id:int)->bool:
        """
        Checks if the status of the scene for this student is unlocked
                if status_code_scene == '2':
            return True, "Achieved"
        elif status_code_scene == '1':
            return True, "Ongoing"
        elif status_code_scene == '0':
            return False, "Blocked"
        :param adventure_id:
        :param student_id:
        :param scene_id:
        :return:
        """
        scene_status, reason = AdventureDataManager.get_scene_status(adventure_id, student_id, scene_id)
        return scene_status


    @staticmethod
    def get_full_student_adventure_data(adventure_id, student_id) -> tuple[dict | None, str]:
        """

        :param adventure_id:
        :param student_id:
        :return:
        """
        if not AdventureDataManager.adventure_exists(adventure_id):
            return None, "Adventure does not exist"

        if not sdm.student_exists(student_id):
            return None, "Student does not exist"

        try:
            stmt = (
                db.select(Student_Adventure, Student, Adventure)
                .select_from(Student_Adventure)
                .join(Student, Student_Adventure.student_id == Student.student_id)
                .join(Adventure, Student_Adventure.adventure_id == Adventure.adventure_id)
                .where(
                    Student_Adventure.adventure_id == adventure_id,
                    Student_Adventure.student_id == student_id,
                )
            )
            full_student_overview = db.session.execute(stmt).all()

        except OperationalError as e:
            return {}, f"Could not fetch the data from the database: See also error description\n {e}"
        student_adventure, student, adventure = full_student_overview[0]

        student_adventure_d = student_adventure.serialize()
        student_d = student.serialize()
        adventure_d = adventure.serialize()
        adventure_d["content_status"] = adventure.status
        all_scenes, reason = AdventureDataManager.get_all_scenes(adventure_id)
        if all_scenes is None or len(all_scenes) == 0:
            return {}, f"No scenes found. Reason: {reason}"
        all_scenes_status = student_adventure_d.get("status_code","")
        if len(all_scenes) != len(all_scenes_status):
            return {}, f"Student adventure data retrieval failed: The number of scenes ({len(all_scenes)})do not match with the length of status {len(all_scenes_status)}"
        for scene in all_scenes:
            # Decide if this scene should be locked or available and if it can be played
            if not isinstance(scene, dict):
                return {}, f"Student adventure data retrieval failed: scene is wrongly stored: for {adventure_id}"
            this_scene_status =  all_scenes_status[0]
            all_scenes_status = all_scenes_status[1:]
            if this_scene_status == "0":
                scene["status"] = "locked"
                scene["can_play"] = False
            elif this_scene_status == "1":
                scene["status"] = "available"
                scene["can_play"] = True
            elif this_scene_status == "2":
                scene["status"] = "completed"
                scene["can_play"] = True
            else:
                return {}, "Student adventure data retrieval failed: Invalid status value"
            # Per scene fetch the persona
            persona_id = scene.get("persona_id", -1)
            persona = PersonaDataManager.get_persona(persona_id)
            if persona:
                scene["persona"] = persona.serialize()
            else:
                scene["persona"] = {}
        adventure_d["scenes"] = all_scenes
        return (
            adventure_d | student_d | student_adventure_d,
            "Student adventure data retrieval successful",
        )

    @staticmethod
    def store_adventure_evaluation(state, evaluation:dict) -> None | bool:
        """
        Store the received adventure evaluation in the database
        :param state: Student adventure internal state with sessions data
        :param evaluation:evaluation of the adventure
        :return:
        """
        if not isinstance(state["adventure_id"], int):
            return None

        if not AdventureDataManager.adventure_exists(state["adventure_id"]):
            return None
        stmt = db.select(Student_Adventure).where(
            and_(Student_Adventure.adventure_id == state["adventure_id"],
                 Student_Adventure.student_id == state["student_id"])
        )
        student_adventure_to_update = db.session.execute(stmt).scalars().one()
        if student_adventure_to_update is None:
            return None

        student_adventure_to_update.adventure_achievement = evaluation.get("adventure_achievement","")
        student_adventure_to_update.estimated_CEFR_level = evaluation.get("estimated_CEFR_level","")
        student_adventure_to_update.strengths = evaluation.get("strengths") or ""
        student_adventure_to_update.practice_tips = evaluation.get("practice_tips") or ""
        student_adventure_to_update.areas_to_improve = evaluation.get("areas_to_improve") or ""
        student_adventure_to_update.missing_to_next_level = evaluation.get("missing_to_next_level") or ""
        status_code = student_adventure_to_update.status_code
        student_adventure_to_update.progress_percent = calculate_progress_percent(status_code)
        student_adventure_to_update.total_scenes = len(status_code)
        student_adventure_to_update.completed_scenes = status_code.count("2")
        if state["adventure_completed"]:
            student_adventure_to_update.status = "completed"
        else:
            student_adventure_to_update.status = "ongoing"
        student_adventure_to_update.adventure_completed = state["adventure_completed"]

        db.session.commit()
        return True


    @staticmethod
    def change_adventure_status(adventure_id: int, student_id: int, new_status: str) -> tuple[bool, str]:
        """
        the following status are allowed:
        "Reserved", "
        """
        if not AdventureDataManager.adventure_exists(adventure_id):
            return False, "Status not changed: adventure does not exist"

        if not sdm.student_exists(adventure_id):
            return False, "Status not changed: student does not exist"

        if len(new_status) != AdventureDataManager.get_number_of_scenes(adventure_id):
            return False, "Status not changed, new status setting not allowed."

        for char in new_status:
            if char not in ["0", "1", "2"]:
                return False, "Status not changed, new status setting not allowed."

        if not AdventureDataManager.student_adventure_exists(adventure_id, student_id):
            return False, "Status not changed, student_adventure entry does not exist"
        try:
            a_student_adventure, reason = AdventureDataManager.get_student_adventure(adventure_id, student_id, False)
            if a_student_adventure is None:
                return False, f"Status not changed, could not find the specific adventure for this student"
            if not isinstance(a_student_adventure, dict):
                return False, f"Status not changed. Reason: unexpected type received while getting this adventure of the student"
            a_student_adventure["status"] = new_status
            db.session.add(a_student_adventure)
            db.session.commit()
        except OperationalError as e:
            return False, f"Status not change, could not store the Student_Adventure data. Reason: {e}"

        return True, "Status changed"


    @staticmethod
    def student_adventure_exists(adventure_id: int, student_id: int) -> bool:

        """
        Checks if the received adventure_id and student_id exists in the database
        :param adventure_id:
        :param student_id:

        :return: boolean -> True if the adventure exists, False otherwise
        """


        if not AdventureDataManager.adventure_exists(adventure_id):
            return False
        if not sdm.student_exists(student_id):
            return False

        stmt = db.select(Student_Adventure).where(and_(
            Student_Adventure.adventure_id == adventure_id,
            Student_Adventure.student_id == student_id))
        existing_adventures = db.session.execute(stmt).scalars().all()

        if len(existing_adventures) < 1:
            return False
        return True

    @staticmethod
    def get_student_adventure(adventure_id: int, student_id: int, db_obj:bool=False) -> tuple[dict|Student_Adventure|None, str]:
        """
        get the specific student_adventure. As such, if more than 1 student_adventures exist, all found elements will
        be returned. If not found and empty
        :param adventure_id:
        :param student_id:
        :param db_obj: Return of the pure Student_Adventure or a dict.
        :return:
        """
        if not AdventureDataManager.adventure_exists(adventure_id):
            return None, "Adventure does not exist"

        if not sdm.student_exists(student_id):
            return None, "Student does not exist"

        stmt = db.select(Student_Adventure).where(and_(
            Student_Adventure.adventure_id == adventure_id), Student_Adventure.student_id == student_id)
        existing_student_adventures = db.session.execute(stmt).scalars().all()

        if len(existing_student_adventures) != 1:
            return None, "This adventure is listed more than once for this student. This should not occur"
        if db_obj:
            return existing_student_adventures[0], "OK"
        try:
            student_adventure = existing_student_adventures[0].serialize()
        except IndexError as e:
            return None, f"Could not create a dictionary for this adventure for the student. See also {e}"

        return student_adventure, "OK"


    @staticmethod
    def delete_student_adventures(student_id:int)-> tuple[list|None, str]:
        """
        Delete all the data related for this student, meaning that calling this function the following
        transaction is made:
        - deletion of all the related adventures the student had reserved in Student_Adventure table
        - deletion of all the sessions per adventure the student has stored in Sessions table
        - deletion of all the messages per sessions.

        As this is quite some stuff to delete and something can go wrong, before commitment of the
        new final state where all of the above entries are deleted, we'll flush first before we
        delete a student_adventure entry.

        Algorithm
        1. get a list with all the reserved student_adventures from the Student_Adventure table
        2. for each student_adventure within the list of student_adventures do the following:
            a. get a list with the available sessions for this student
            b. Per session within the list of available sessions:
                I. delete the session using delete_session_data which in itself delete all the
                    relevant messages for this session. Do not commit yet.
            c. delete this specific student_adventure from the Student_Adventure table
        3. commit the whole transaction.

        :param student_id:
        :return:
        """
        from src.play.data_manager import SessionDataManager as sesdm
        # 1. Get a list with all the reserved student_adventures
        student_adventures, reason = AdventureDataManager.get_all_student_adventures(student_id)
        if student_adventures is None:
            return None, f"Error, could not fetch reserved adventures for this student due to {reason}"

        deleted_student_adventures = []

        # 2. For each student_adventure from the list, get the sessions and delete them.
        for student_adventure in student_adventures:
            #2a. get the sessions for this specific student_adventure reservation
            created_sessions, reason = sesdm.get_sessions_data(student_id)
            if created_sessions is None:
                return None, f"Error, could not fetch sessions for this student due to {reason}"
            # 2b. Per session, delete the available messages and delete this session
            for session in created_sessions:
                session_id = session.session_id
                if session_id is None:
                    return None, f"Error, session is stored without a session_id"
                try:
                    # Call on delete_session_data that deletes the current session together with
                    # all the messages for this session. No commitment for the deletion is made.
                    deleted_session, reason = sesdm.delete_session_data(session_id, False)
                    if deleted_session is None:
                        db.session.rollback()
                        return None, f"Error, failed to delete session {session_id}. Reason: {reason}."
                except OperationalError as e:
                    logging.error(
                        f"Fatal error while deleting session {session_id} from database")
                    db.session.rollback()
                    return None, f"Fatal error while deleting adventure {session_id} from database"

            # Now that all the sessions are deleted
            stmt = db.select(Student_Adventure).where(
                and_(
                    Student_Adventure.student_id == student_id,
            Student_Adventure.adventure_id == student_adventure["adventure_id"]
                )
            )
            student_adventures_to_delete = db.session.execute(stmt).scalars().one_or_none()
            if student_adventures_to_delete is None:
                return None, "Adventure not found"
            db.session.delete(student_adventures_to_delete)
            db.session.flush()
            deleted_student_adventures.append(student_adventures_to_delete)
        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            return None, f"We almost made it. Needed to rollback the deletion of all data stored for this student. Reason: {e}"

        return deleted_student_adventures, "OK"

# =========================================================================
# -------------------------------------------------------------------------
# *************************** SCENE RELATED DATA **************************
# -------------------------------------------------------------------------
# =========================================================================



    # =========================================================================
    # All method definitions related to scenes management
    # =========================================================================

    @staticmethod
    def get_number_of_scenes(adventure_id: int) -> int:
        """
        Derive the number of scenes that exists for a specific adventure.
        :param adventure_id:
        :return:
        """

        stmt = db.select(Scene).join(Adventure, Adventure.adventure_id == Scene.adventure_id).where(Adventure.adventure_id == adventure_id)
        scenes = db.session.execute(stmt).all()
        return len(scenes)

    @staticmethod
    def scene_exists(adventure_id: int, scene_id: int) -> bool:
        """
        Checks if the received combination of adventure_id and scene_id exists in the scene table
        :param scene_id:
        :param adventure_id:

        :return: boolean -> True if the adventure exists, False otherwise
        """
        if not AdventureDataManager.adventure_exists(adventure_id):
            return False

        stmt = (db.select(Scene)
        .where(and_(
            Scene.adventure_id == adventure_id,
            Scene.scene_id == scene_id)))
        existing_scene = db.session.execute(stmt).scalars().all()

        if len(existing_scene) < 1:
            return False
        return True


    @staticmethod
    def set_current_scene(adventure_id:int, student_id:int, current_scene_id: int) -> tuple[bool, str]:
        """
        the following status are allowed:
        "Reserved", "
        """
        if not AdventureDataManager.adventure_exists(adventure_id):
            return False, "Current scene not changed: adventure does not exist"

        if not sdm.student_exists(adventure_id):
            return False, "Current scene not changed: student does not exist"

        if not AdventureDataManager.student_adventure_exists(adventure_id, student_id):
            return False, "The adventure is not yet assigned to this student"

        if not AdventureDataManager.scene_exists(adventure_id, current_scene_id):
            return False, "Current scene not changed, new scene does not exist."

        a_student_adventure, reason = AdventureDataManager.get_student_adventure(adventure_id, student_id, True)
        if a_student_adventure is None:
            return False, f"Student not assigned to this adventure. Reason {reason}"
        a_student_adventure.current_scene_id = current_scene_id
        try:
            db.session.add(a_student_adventure)
            db.session.commit()
        except OperationalError as e:
            return False, f"Status not change, could not store the Student_Adventure data. Reason: {e}"

        return True, "current_scene allocated"


    @staticmethod
    def get_all_scenes(adventure_id:int)-> tuple[list[dict|None], str]:
        """
        get all scenes for the provided adventure_id
        :param adventure_id:
        :return:
        """

        try:
            stmt = db.select(Scene).where(
                Scene.adventure_id == adventure_id).order_by(Scene.scene_order_nr)
            scenes = db.session.execute(stmt).scalars().all()
            if len(scenes) < 1:
                return [], f"No scenes found for adventure with id {adventure_id}"
            return [scene.serialize() for scene in scenes], "OK"
        except OperationalError:
            return [], "Operational error encountered"


    @staticmethod
    def get_scene_by_id(scene_id:int)-> Scene | None:
        """
        returns the scene object with the provided scene_id
        :param scene_id:
        :return:
        """

        try:
            stmt = db.select(Scene).where(
                Scene.scene_id == scene_id)
            scene = db.session.execute(stmt).scalars().one()
            if scene is None:
                return None
            return scene
        except OperationalError:
            return None

# =========================================================================
# -------------------------------------------------------------------------
# *************************** PersonaDataManager **************************
# -------------------------------------------------------------------------
# =========================================================================

class PersonaDataManager:
        """
        Data manager class.
        Data manager controls all the db services and the fetching of the required data
        and storing them in the right format

        Knows HOW to retrieve adventure/scene/session/student information
        Knows HOW to store adventure/scene/session/student data
        Knows HOW to update adventure/scene/session/student data
        Knows HOW to delete adventure/scene/session/student data
        """

        def __init__(self):
            pass

        @staticmethod
        def _validate_persona_payload(
            persona: dict,
            *,
            default_target_locale: str | None = None,
        ) -> tuple[dict | None, str]:
            if not isinstance(persona, dict) or not persona:
                return None, "persona must be a non-empty object"

            normalized = dict(persona)
            for field in (
                "first_name",
                "last_name",
                "description",
                "gender",
                "role",
            ):
                value = str(persona.get(field) or "").strip()
                if not value:
                    return None, f"{field} is required"
                normalized[field] = value

            try:
                age = int(persona.get("age", "-1"))
            except (TypeError, ValueError):
                return None, "age must be a whole number between 4 and 130"

            if isinstance(persona.get("age"), bool) or not 4 <= age <= 130:
                return None, "age must be a whole number between 4 and 130"
            normalized["age"] = age
            normalized["nationality"] = str(
                persona.get("nationality") or ""
            ).strip()
            normalized["portrait_description"] = str(
                persona.get("portrait_description") or ""
            ).strip()
            if len(normalized["portrait_description"]) > 2000:
                return None, "portrait_description must be 2000 characters or fewer"
            try:
                normalized["target_locale"] = normalize_content_locale(
                    persona.get("target_locale", persona.get("language")),
                    default=default_target_locale,
                )
            except ValueError as exc:
                return None, str(exc)
            return normalized, "OK"

        @staticmethod
        def _prepare_persona_image(image_data: str | None) -> tuple[str, bool]:
            if not image_data:
                return "", False
            if image_data.startswith("data:image/jpeg;base64,"):
                return save_as_image(image_data, "Personas"), True

            static_url_path = (current_app.static_url_path or "/static").rstrip("/")
            if image_data.startswith(f"{static_url_path}/images/personas/"):
                return image_data, False
            raise ValueError("image_url must be a JPEG upload or a persona image URL")

        @staticmethod
        def _image_is_still_referenced(image_url: str) -> bool:
            if not image_url:
                return False
            reference_count = db.session.scalar(
                db.select(db.func.count())
                .select_from(Persona)
                .where(Persona.image_url == image_url)
            )
            return bool(reference_count)

        # =========================================================================
        # All class definitions related to persona handling
        # =========================================================================
        @staticmethod
        def get_all_personas(sorting_command=None) -> list[Persona]:
            """
            Interface function for searching for adventures with a specific title within the imdb web-site.
            The search is actually performed by the adventure_data_fetcher module.
            :param sorting_command:
            :return:
            """
            if sorting_command is None:
                sorting_command = {"sort_by": "title", "direction": "asc"}
            sort_by = sorting_command.get("sort_by", "title")
            direction = sorting_command.get("direction", "asc")
            stmt = db.select(Persona)
            if sort_by == "first_name":
                if direction == "asc":
                    stmt = stmt.order_by(Persona.first_name.asc())
                else:
                    stmt = stmt.order_by(Persona.first_name.desc())
            else:
                if direction == "asc":
                    stmt = stmt.order_by(Persona.last_name.asc())
                else:
                    stmt = stmt.order_by(Persona.last_name.desc())
            all_personas = db.session.execute(stmt).scalars().all()
            return all_personas

        @staticmethod
        def list_personas_for_locale(
            target_locale: str,
            *,
            include_retired: bool = False,
        ) -> list[Persona]:
            """Return personas usable by content in one exact locale."""
            try:
                locale = normalize_content_locale(target_locale)
            except ValueError:
                return []
            stmt = db.select(Persona).where(Persona.target_locale == locale)
            if not include_retired:
                stmt = stmt.where(Persona.status != "retired")
            stmt = stmt.order_by(
                Persona.first_name.asc(), Persona.last_name.asc()
            )
            return list(db.session.execute(stmt).scalars().all())

        @staticmethod
        def get_persona(persona_id: int) -> Persona | None:
            """
            Returns an adventure object with the provided persona_id or none if the persona_id is not found.
            :param persona_id:
            :return:
            """

            if not PersonaDataManager.persona_exists(persona_id):
                return None
            stmt = db.select(Persona).where(
                Persona.persona_id == persona_id)
            persona = db.session.execute(stmt).scalars().one()
            return persona

        @staticmethod
        def create_persona(persona: dict) -> tuple[Persona|None, str]:
            """
            Stores a new persona in the database.

            :param : persona object as dict
            :return: Persona object
            """
            normalized, reason = PersonaDataManager._validate_persona_payload(persona)
            if normalized is None:
                return None, reason

            saved_image_link = ""
            created_image_file = False
            try:
                image_data = normalized.get(
                    "image_url",
                    normalized.get("photo"),
                )
                saved_image_link, created_image_file = (
                    PersonaDataManager._prepare_persona_image(image_data)
                )
                new_persona = Persona(
                    target_locale=normalized["target_locale"],
                    status=normalized.get("status", "draft"),
                    slug=_available_variant_slug(
                        Persona,
                        normalized["target_locale"],
                        normalized.get("slug")
                        or f"{normalized['first_name']}-{normalized['last_name']}",
                    ),
                    first_name=normalized["first_name"],
                    last_name=normalized["last_name"],
                    nationality=normalized["nationality"],
                    description=normalized["description"],
                    gender=normalized["gender"],
                    image_url=saved_image_link,
                    age=normalized["age"],
                    role=normalized["role"],
                    portrait_description=normalized["portrait_description"],
                )
                db.session.add(new_persona)
                db.session.commit()
            except (OSError, RuntimeError, ValueError, SQLAlchemyError) as e:
                db.session.rollback()
                if created_image_file and saved_image_link:
                    try:
                        delete_saved_image(saved_image_link, "Personas")
                    except (OSError, RuntimeError, ValueError):
                        logging.exception("Could not clean up an unused persona image")
                return None, f"Persona could not be created. Reason: {str(e)}"

            return (
                new_persona, f"persona {new_persona.first_name} {new_persona.last_name} created successfully!",)

        @staticmethod
        def persona_exists(persona_id: int) -> bool:
            """
            Checks if the received persona_id exists in the database
            :param persona_id:

            :return: boolean -> True if the persona exists, False otherwise
            """
            stmt = db.select(Persona).where(Persona.persona_id == persona_id)
            existing_adventures = db.session.execute(stmt).scalars().all()

            if len(existing_adventures) != 0:
                return True
            return False


        @staticmethod
        def update_persona(persona_id: int, updated_persona_data:dict) -> Persona | None:
            """
            Update the user_name of the User object that has the provided user_id
            :param persona_id:
            :param updated_persona_data:
            :return:
            """
            try:
                persona_id = int(persona_id)
            except (TypeError, ValueError):
                return None

            persona_to_update = db.session.get(Persona, persona_id)
            if persona_to_update is None:
                return None

            normalized, _ = PersonaDataManager._validate_persona_payload(
                updated_persona_data,
                default_target_locale=persona_to_update.target_locale,
            )
            if normalized is None:
                return None
            if normalized["target_locale"] != persona_to_update.target_locale:
                return None

            old_image_url = persona_to_update.image_url or ""
            new_image_url = old_image_url
            created_image_file = False
            try:
                if persona_to_update.status in {"published", "retired"}:
                    next_version = db.session.scalar(
                        db.select(db.func.max(Persona.version)).where(
                            Persona.family_id == persona_to_update.family_id,
                            Persona.target_locale == persona_to_update.target_locale,
                        )
                    ) or persona_to_update.version
                    persona_to_update = Persona(
                        family=persona_to_update.family,
                        source_content_id=persona_to_update.source_content_id,
                        slug=persona_to_update.slug,
                        target_locale=normalized.get(
                            "target_locale", persona_to_update.target_locale
                        ),
                        version=next_version + 1,
                        status="draft",
                        first_name=persona_to_update.first_name,
                        last_name=persona_to_update.last_name,
                        nationality=persona_to_update.nationality,
                        description=persona_to_update.description,
                        gender=persona_to_update.gender,
                        age=persona_to_update.age,
                        role=persona_to_update.role,
                        portrait_description=persona_to_update.portrait_description,
                        image_url=persona_to_update.image_url,
                    )
                    db.session.add(persona_to_update)

                remove_image = updated_persona_data.get("remove_image") is True
                image_was_submitted = (
                    "image_url" in updated_persona_data
                    or "photo" in updated_persona_data
                )
                if remove_image:
                    new_image_url = ""
                elif image_was_submitted:
                    image_data = updated_persona_data.get(
                        "image_url",
                        updated_persona_data.get("photo"),
                    )
                    new_image_url, created_image_file = (
                        PersonaDataManager._prepare_persona_image(image_data)
                    )

                persona_to_update.first_name = normalized["first_name"]
                persona_to_update.last_name = normalized["last_name"]
                persona_to_update.image_url = new_image_url
                persona_to_update.age = normalized["age"]
                persona_to_update.role = normalized["role"]
                persona_to_update.portrait_description = normalized[
                    "portrait_description"
                ]
                persona_to_update.nationality = normalized["nationality"]
                persona_to_update.description = normalized["description"]
                persona_to_update.gender = normalized["gender"]
                persona_to_update.target_locale = normalized["target_locale"]
                db.session.commit()
            except (OSError, RuntimeError, ValueError, SQLAlchemyError):
                db.session.rollback()
                if created_image_file and new_image_url:
                    try:
                        delete_saved_image(new_image_url, "Personas")
                    except (OSError, RuntimeError, ValueError):
                        logging.exception("Could not clean up an unused persona image")
                return None

            if (
                old_image_url
                and old_image_url != new_image_url
                and not PersonaDataManager._image_is_still_referenced(old_image_url)
            ):
                try:
                    delete_saved_image(old_image_url, "Personas")
                except (OSError, RuntimeError, ValueError):
                    logging.exception("Could not delete the previous persona image")
                    persona_to_update.image_url = old_image_url
                    try:
                        db.session.commit()
                    except SQLAlchemyError:
                        db.session.rollback()
                    if created_image_file and new_image_url:
                        try:
                            delete_saved_image(new_image_url, "Personas")
                        except (OSError, RuntimeError, ValueError):
                            logging.exception(
                                "Could not clean up the replacement persona image"
                            )
                    return None
            return persona_to_update


        @staticmethod
        def delete_persona(persona_id: int, commit: bool = True) -> Persona | None:
            """
            Deletes the persona from the persona table

            :param persona_id: persona identifier
            :param commit: An indicator if the commit should be given or if the commit will be
                           done outside of this function (i.e. commit = False)

            :return: The Persona object fitting the persona_id or None if the persona does not exist in the DB
            """

            if not PersonaDataManager.persona_exists(persona_id):
                return None
            stmt = db.select(Persona).where(Persona.persona_id == persona_id)
            persona_to_delete = db.session.execute(stmt).scalars().one_or_none()
            if persona_to_delete is None:
                return None
            if persona_to_delete.status in {"published", "retired"}:
                persona_to_delete.status = "retired"
                if commit:
                    db.session.commit()
                return persona_to_delete
            scene_references = db.session.scalar(
                db.select(db.func.count())
                .select_from(Scene)
                .where(Scene.persona_id == persona_id)
            )
            if scene_references:
                return None
            image_to_delete = persona_to_delete.image_url or ""
            try:
                db.session.delete(persona_to_delete)
                if commit:
                    db.session.commit()
            except SQLAlchemyError:
                logging.error(
                    f"Fatal error while deleting persona {persona_id} from database")
                db.session.rollback()
                return None

            if (
                commit
                and image_to_delete
                and not PersonaDataManager._image_is_still_referenced(image_to_delete)
            ):
                try:
                    delete_saved_image(image_to_delete, "Personas")
                except (OSError, RuntimeError, ValueError):
                    logging.exception("Could not delete the persona image")
                    return None

            return persona_to_delete


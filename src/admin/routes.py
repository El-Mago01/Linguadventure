"""
Method	    Route              	            Purpose
GET         /admin/adventure_admin/         open the adventure administrator adventure_admin.html
GET         /admin/adventures/new           Open new adventure editor new_adventure.html
GET         /admin/adventures/<id>/edit     Open existing adventure editor
GET	        /api/adventures 	            List adventures
GET	        /api/adventures/<id>	        Retrieve adventure including scenes
POST	    /api/adventures	                Create adventure
PUT	        /api/adventures/<id>	        Update complete adventure
PATCH	    /api/adventures/<id>	        Update activation status
DELETE	    /api/adventures/<id>	        Delete adventure
"""

import hashlib
import logging
from pathlib import Path

from flask import Blueprint, current_app, render_template, request, abort, jsonify
from pydantic import ValidationError
from src.data_manager import DataManager as dm
from helper_functions import is_valid_email_address
from flask_login import current_user
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from src.authorization import admin_required
from src.adventures.ai_creator import (
    AUTHORING_SYSTEM_PROMPT,
    FULL_DRAFT_SYSTEM_PROMPT,
    OUTLINE_REVISION_SYSTEM_PROMPT,
    REFINEMENT_SYSTEM_PROMPT,
    AdventureOutlineService,
    AuthoringConflictError,
    AuthoringBrief,
    AuthoringGenerationError,
    DraftRefinementRequest,
    DraftRefinementService,
    FullAdventureDraft,
    FullDraftProject,
    FullDraftService,
    LangChainAuthoringGateway,
    OutlineReady,
    OutlineRevisionRequest,
    OutlineRevisionService,
    authoring_result_payload,
)
from src.adventures.authoring_history import (
    AuthoringHistoryError,
    AuthoringRevisionHistory,
    canonical_fingerprint,
    issue_authoring_provenance,
    legacy_revision_history,
    validate_history_for_save,
)
from src.adventures.image_generation import (
    ImageGenerationError,
    ImageGenerationService,
    OpenAIImageGateway,
)
from src.adventures.catalog_backup import (
    CatalogBackupError,
    CatalogBackupV1,
    CatalogRestoreBlockedError,
    CatalogRestoreError,
)
from src.adventures.ai_localizer import (
    LOCALIZATION_DRAFT_REFINEMENT_SYSTEM_PROMPT,
    LOCALIZATION_FULL_DRAFT_SYSTEM_PROMPT,
    LOCALIZATION_OUTLINE_SYSTEM_PROMPT,
    LOCALIZATION_REFINEMENT_SYSTEM_PROMPT,
    LocalizationDraftRefinementRequest,
    LocalizationDraftRefinementService,
    LocalizationDraftRequest,
    LocalizationFullDraftService,
    LocalizationGenerationError,
    LocalizationOutlineRequest,
    LocalizationOutlineService,
    LocalizationPlanError,
    LocalizationPlanRefinementRequest,
    LocalizationPlanRefinementService,
    LocalizationPreparationError,
    LocalizationPreparationService,
    LocalizationSaveRequest,
    localization_persona_reuse_suggestions,
)
from src.ai_observability import build_ai_observability_report
from src.security_audit import record_admin_action


admin = Blueprint("admin", __name__)
logger = logging.getLogger(__name__)


MAX_CATALOG_BACKUP_REQUEST_BYTES = 64 * 1024 * 1024
CATALOG_RESTORE_CONFIRMATION = "RESTORE EMPTY CATALOG"
CATALOG_INSPECTION_TOKEN_MAX_AGE = 15 * 60


ADVENTURE_WRITE_STATUS = {
    "validation": 400,
    "not_found": 404,
    "conflict": 409,
    "storage": 500,
}


def _with_authoring_provenance(
    payload: dict,
    *,
    workflow: str,
    operation: str,
    prompt_identifier: str,
    prompt: str,
    request_payload,
    source_content_id=None,
) -> dict:
    """Attach a signed receipt without exposing prompts or raw model output."""
    provenance = issue_authoring_provenance(
        current_app.secret_key,
        actor_id=current_user.student_id,
        workflow=workflow,
        operation=operation,
        model_name=current_app.config.get(
            "AI_AUTHORING_MODEL", "gpt-4.1-mini"
        ),
        temperature=float(current_app.config.get(
            "AI_AUTHORING_TEMPERATURE", 0.3
        )),
        prompt_identifier=prompt_identifier,
        prompt_fingerprint=canonical_fingerprint(prompt),
        request_fingerprint=canonical_fingerprint(request_payload),
        result_fingerprint=canonical_fingerprint(payload),
        source_content_id=source_content_id,
    )
    return {
        **payload,
        "authoring_provenance": provenance.model_dump(mode="json"),
    }


def _generation_operation(default: str, regeneration: str) -> str:
    requested = request.headers.get("X-Authoring-Operation", default)
    return regeneration if requested == regeneration else default


def _image_generation_service() -> ImageGenerationService:
    service = current_app.extensions.get("ai_image_service")
    if service is not None:
        return service
    gateway = OpenAIImageGateway.create(
        timeout=float(current_app.config.get("AI_IMAGE_TIMEOUT", 120.0))
    )
    return ImageGenerationService(
        gateway,
        model=current_app.config.get(
            "AI_IMAGE_MODEL", "gpt-image-2.6-flare"
        ),
        quality=current_app.config.get("AI_IMAGE_QUALITY", "medium"),
        compression=int(current_app.config.get("AI_IMAGE_COMPRESSION", 85)),
        moderation=current_app.config.get("AI_IMAGE_MODERATION", "auto"),
    )


def _image_safety_identifier() -> str:
    identity = f"linguadventure-admin:{current_user.student_id}"
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def _generation_feedback() -> tuple[str | None, tuple | None]:
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return None, (
            jsonify({
                "message": "The image request must be a JSON object.",
                "code": "invalid_request",
                "retryable": False,
            }),
            400,
        )
    feedback = payload.get("feedback", "")
    if not isinstance(feedback, str) or len(feedback.strip()) > 1000:
        return None, (
            jsonify({
                "message": "Feedback must be text of 1000 characters or fewer.",
                "code": "invalid_feedback",
                "retryable": False,
            }),
            400,
        )
    return feedback.strip(), None


def _image_generation_failure(
    error: ImageGenerationError,
    *,
    action: str,
    target: str,
):
    logger.warning(
        "AI image generation failed actor_id=%s action=%s target=%s code=%s retryable=%s",
        current_user.student_id,
        action,
        target,
        error.code,
        error.retryable,
    )
    record_admin_action(
        actor_id=current_user.student_id,
        action=action,
        target=target,
        success=False,
    )
    return jsonify({
        "message": str(error),
        "code": error.code,
        "retryable": error.retryable,
    }), error.status_code


def _managed_persona_reference(persona) -> tuple[str, bytes] | None:
    image_url = str(getattr(persona, "image_url", "") or "")
    static_url_path = (current_app.static_url_path or "/static").rstrip("/")
    prefix = f"{static_url_path}/images/personas/"
    if not image_url.startswith(prefix):
        return None
    filename = image_url.removeprefix(prefix)
    if not filename or Path(filename).name != filename:
        return None
    static_folder = current_app.static_folder
    if not static_folder:
        return None
    path = (Path(static_folder).resolve() / "images" / "personas" / filename).resolve()
    expected_parent = (Path(static_folder).resolve() / "images" / "personas").resolve()
    if path.parent != expected_parent or not path.is_file():
        return None
    content = path.read_bytes()
    if not content or len(content) > 20 * 1024 * 1024:
        return None
    return filename, content


"""
========================================================================================
=========****************** Adventure Administration ************************===========
========================================================================================
"""


@admin.route("/admin/adventure_admin/", methods=["GET"])
@admin_required(user_getter=lambda: current_user)
def adventure_admin():
    """
    Upon request, the admin is presented with an adventure administration page where adventures can be added, changed,
    deleted, activated/deactivated etc. If the admin indicate to create a new adventure, he'll be redirected to a form
    where the new adventure can be shaped and added. For deletion, a confirmation is required.

    :param user_id:
    :return:
    """
    email = current_user.email
    if is_valid_email_address(email):
        if dm.student_exists(email):
            student = dm.get_student(email)
            adventures = dm.get_all_adventures()
            return render_template("/admin/adventure_admin.html", adventures=adventures, student=student)

    abort(404, description="Invalid email address") #XXXX FIND THE RIGHT ERROR CODE


@admin.route("/admin/ai-observability", methods=["GET"])
@admin_required(user_getter=lambda: current_user)
def ai_observability():
    report = build_ai_observability_report(
        current_app.config,
        dm.get_ai_authoring_usage_summary(),
    )
    return render_template(
        "admin/ai_observability.html",
        report=report,
        student=current_user,
    )


@admin.route("/admin/adventures/new", methods=["GET"])
@admin_required(user_getter=lambda: current_user)
def add_adventure():
    """
    After the admin filled out a form to register a new adventure in the system, this function is called to
    ensure that this adventure is checked on validity and that it is added to the database.

    :param adventure:
    :return:
    """

    email = current_user.email

    if is_valid_email_address(email):
        if dm.student_exists(email):
            student = dm.get_student(email)
            return render_template("admin/adventure_editor.html", student=student)
    abort(404, description="Invalid email address") #XXXX FIND THE RIGHT ERROR CODE


@admin.route("/admin/adventures/ai/new", methods=["GET"])
@admin_required(user_getter=lambda: current_user)
def create_adventure_with_ai():
    return render_template(
        "admin/adventure_creator.html",
        student=current_user,
    )


@admin.route("/api/admin/catalog-backup", methods=["GET"])
@admin_required(api=True, user_getter=lambda: current_user)
def download_catalog_backup():
    """Download a validated, self-contained snapshot of the content catalog."""

    try:
        backup = dm.export_catalog_backup(
            current_app.static_folder,
            static_url_path=current_app.static_url_path or "/static",
        )
    except CatalogBackupError:
        logger.warning(
            "Catalog backup rejected inconsistent content actor_id=%s",
            current_user.student_id,
        )
        record_admin_action(
            actor_id=current_user.student_id,
            action="catalog_backup.export",
            target="catalog:all",
            success=False,
        )
        return jsonify({
            "message": (
                "The catalog backup could not be created because stored "
                "content or a managed image is inconsistent."
            )
        }), 409
    record_admin_action(
        actor_id=current_user.student_id,
        action="catalog_backup.export",
        target="catalog:all",
        success=True,
    )
    timestamp = backup.exported_at.strftime("%Y%m%dT%H%M%SZ")
    response = current_app.response_class(
        backup.model_dump_json(indent=2) + "\n",
        mimetype="application/json",
    )
    response.headers["Content-Disposition"] = (
        "attachment; filename="
        f"linguadventure-catalog-{timestamp}.json"
    )
    return response


def _catalog_inspection_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(
        current_app.secret_key,
        salt="linguadventure-catalog-inspection-v1",
    )


def _catalog_request_limit_failure():
    configured_limit = current_app.config.get("MAX_CONTENT_LENGTH")
    request_limit = min(
        MAX_CATALOG_BACKUP_REQUEST_BYTES,
        int(configured_limit or MAX_CATALOG_BACKUP_REQUEST_BYTES),
    )
    if (
        request.content_length is not None
        and request.content_length > request_limit
    ):
        return (
            jsonify({
                "message": "Catalog backup uploads may not exceed 64 MiB."
            }),
            413,
        )
    return None


def _catalog_upload():
    limit_failure = _catalog_request_limit_failure()
    if limit_failure is not None:
        return None, limit_failure
    uploaded = request.files.get("backup")
    if uploaded is None or not uploaded.filename:
        return None, (
            jsonify({"message": "Select a catalog backup JSON file."}),
            400,
        )
    if not uploaded.filename.casefold().endswith(".json"):
        return None, (
            jsonify({"message": "The catalog backup must be a JSON file."}),
            400,
        )
    payload = uploaded.stream.read(MAX_CATALOG_BACKUP_REQUEST_BYTES + 1)
    if len(payload) > MAX_CATALOG_BACKUP_REQUEST_BYTES:
        return None, (
            jsonify({
                "message": "Catalog backup uploads may not exceed 64 MiB."
            }),
            413,
        )
    try:
        return CatalogBackupV1.model_validate_json(payload), None
    except (ValidationError, ValueError):
        return None, (
            jsonify({
                "message": "The selected file is not a valid catalog backup."
            }),
            400,
        )


def _record_catalog_action(action: str, success: bool, digest=None) -> None:
    record_admin_action(
        actor_id=current_user.student_id,
        action=action,
        target=f"catalog:{digest or 'upload'}",
        success=success,
    )


@admin.route("/api/admin/catalog-backup/inspect", methods=["POST"])
@admin_required(api=True, user_getter=lambda: current_user)
def inspect_uploaded_catalog_backup():
    backup, failure = _catalog_upload()
    if failure is not None:
        _record_catalog_action("catalog_backup.inspect", False)
        return failure

    report = dm.inspect_catalog_backup(backup)
    payload = report.model_dump(mode="json")
    if report.can_restore:
        payload["inspection_token"] = (
            _catalog_inspection_serializer().dumps({
                "content_digest": backup.content_digest,
                "schema_version": backup.schema_version,
            })
        )
    _record_catalog_action(
        "catalog_backup.inspect",
        True,
        backup.content_digest,
    )
    return jsonify(payload)


@admin.route("/api/admin/catalog-backup/restore", methods=["POST"])
@admin_required(api=True, user_getter=lambda: current_user)
def restore_uploaded_catalog_backup():
    limit_failure = _catalog_request_limit_failure()
    if limit_failure is not None:
        _record_catalog_action("catalog_backup.restore", False)
        return limit_failure
    if request.form.get("confirmation", "") != CATALOG_RESTORE_CONFIRMATION:
        _record_catalog_action("catalog_backup.restore", False)
        return jsonify({
            "message": (
                "Enter RESTORE EMPTY CATALOG exactly to confirm restoration."
            )
        }), 400

    backup, failure = _catalog_upload()
    if failure is not None:
        _record_catalog_action("catalog_backup.restore", False)
        return failure

    token = request.form.get("inspection_token", "")
    try:
        inspected = _catalog_inspection_serializer().loads(
            token,
            max_age=CATALOG_INSPECTION_TOKEN_MAX_AGE,
        )
    except (BadSignature, SignatureExpired):
        _record_catalog_action(
            "catalog_backup.restore",
            False,
            backup.content_digest,
        )
        return jsonify({
            "message": (
                "The inspection token is missing, invalid, or expired. "
                "Inspect the backup again."
            )
        }), 409
    if (
        inspected.get("content_digest") != backup.content_digest
        or inspected.get("schema_version") != backup.schema_version
    ):
        _record_catalog_action(
            "catalog_backup.restore",
            False,
            backup.content_digest,
        )
        return jsonify({
            "message": (
                "The uploaded backup does not match the inspected backup. "
                "Inspect it again."
            )
        }), 409

    try:
        result = dm.restore_catalog_backup(
            backup,
            current_app.static_folder,
            static_url_path=current_app.static_url_path or "/static",
        )
    except CatalogRestoreBlockedError as exc:
        logger.warning(
            "Catalog restore blocked actor_id=%s digest=%s",
            current_user.student_id,
            backup.content_digest,
        )
        _record_catalog_action(
            "catalog_backup.restore",
            False,
            backup.content_digest,
        )
        return jsonify({"message": str(exc)}), 409
    except CatalogRestoreError:
        logger.exception(
            "Catalog restore rolled back actor_id=%s digest=%s",
            current_user.student_id,
            backup.content_digest,
        )
        _record_catalog_action(
            "catalog_backup.restore",
            False,
            backup.content_digest,
        )
        return jsonify({
            "message": "The catalog restore failed and was rolled back."
        }), 500

    _record_catalog_action(
        "catalog_backup.restore",
        True,
        backup.content_digest,
    )
    return jsonify(result.model_dump(mode="json"))


@admin.route(
    "/admin/adventures/<int:source_id>/localize",
    methods=["GET"],
)
@admin_required(user_getter=lambda: current_user)
def localize_adventure_with_ai(source_id: int):
    try:
        source = LocalizationPreparationService.load_source_snapshot(source_id)
    except LocalizationPreparationError as exc:
        abort(exc.status_code, description=str(exc))
    return render_template(
        "admin/adventure_localizer.html",
        student=current_user,
        source_id=source_id,
        source=source.model_dump(mode="json"),
    )


@admin.route(
    "/api/adventures/<int:adventure_id>/authoring-revisions",
    methods=["GET"],
)
@admin_required(api=True, user_getter=lambda: current_user)
def list_authoring_revisions(adventure_id: int):
    revisions = dm.list_authoring_revisions(adventure_id)
    if revisions is None:
        return jsonify({"message": "Adventure not found."}), 404
    return jsonify(revisions), 200


@admin.route(
    "/api/adventures/<int:adventure_id>/authoring-revisions/<int:revision_number>",
    methods=["GET"],
)
@admin_required(api=True, user_getter=lambda: current_user)
def get_authoring_revision(adventure_id: int, revision_number: int):
    revision = dm.get_authoring_revision(adventure_id, revision_number)
    if revision is None:
        return jsonify({"message": "Authoring revision not found."}), 404
    return jsonify(revision), 200


def _outline_generation_failure_response():
    record_admin_action(
        actor_id=current_user.student_id,
        action="adventure_outline.generate",
        target="adventure:outline",
        success=False,
    )
    return jsonify({
        "message": "The AI could not generate a valid outline. Please try again."
    }), 502


@admin.route("/api/adventures/ai/outline", methods=["POST"])
@admin_required(api=True, user_getter=lambda: current_user)
def generate_adventure_outline():
    try:
        brief = AuthoringBrief.model_validate(request.get_json(silent=True))
    except ValidationError as exc:
        reasons = "; ".join(error["msg"] for error in exc.errors())
        return jsonify({
            "message": f"Please correct the authoring brief: {reasons}."
        }), 400

    gateway = current_app.extensions.get("ai_authoring_gateway")
    if gateway is None:
        try:
            gateway = LangChainAuthoringGateway.create(
                model_name=current_app.config.get(
                    "AI_AUTHORING_MODEL", "gpt-4.1-mini"
                ),
                temperature=current_app.config.get(
                    "AI_AUTHORING_TEMPERATURE", 0.3
                ),
            )
        except Exception:
            return _outline_generation_failure_response()
    service = AdventureOutlineService(gateway)
    personas = dm.list_personas_for_locale(brief.target_locale)
    try:
        result = service.generate(brief, personas)
    except AuthoringGenerationError:
        return _outline_generation_failure_response()

    record_admin_action(
        actor_id=current_user.student_id,
        action="adventure_outline.generate",
        target="adventure:outline",
        success=True,
    )
    payload = authoring_result_payload(result, personas)
    return jsonify(_with_authoring_provenance(
        payload,
        workflow="creator",
        operation=_generation_operation(
            "generate_outline", "regenerate_outline"
        ),
        prompt_identifier="creator.outline.v1",
        prompt=AUTHORING_SYSTEM_PROMPT,
        request_payload=brief,
    )), 200


@admin.route("/api/adventures/ai/outline/refine", methods=["POST"])
@admin_required(api=True, user_getter=lambda: current_user)
def refine_adventure_outline():
    try:
        revision_request = OutlineRevisionRequest.model_validate(
            request.get_json(silent=True)
        )
    except ValidationError as exc:
        return _validation_failure_response(
            exc,
            context="outline_refinement",
        )

    try:
        FullDraftService.validate_draft(
            revision_request.project,
            revision_request.draft,
        )
    except AuthoringGenerationError:
        return jsonify({
            "message": (
                "The current draft is invalid. Regenerate it before revising "
                "the structure."
            )
        }), 400

    try:
        gateway = _authoring_gateway()
        personas = dm.list_personas_for_locale(
            revision_request.project.brief.target_locale
        )
        proposal = OutlineRevisionService(gateway).revise(
            revision_request,
            personas,
        )
    except AuthoringConflictError as exc:
        return jsonify({"message": str(exc)}), 409
    except AuthoringGenerationError as exc:
        logger.exception(
            "AI adventure structural revision failed actor_id=%s",
            current_user.student_id,
        )
        record_admin_action(
            actor_id=current_user.student_id,
            action="adventure_outline.refine",
            target="adventure:outline",
            success=False,
        )
        return jsonify({
            "message": "The AI could not produce a valid structural revision.",
            "reason": str(exc),
        }), 502
    except Exception as exc:
        logger.error(
            "AI adventure structural revision gateway failed actor_id=%s error_type=%s",
            current_user.student_id,
            type(exc).__name__,
        )
        return jsonify({
            "message": "The AI could not produce a valid structural revision.",
            "reason": (
                "The AI service failed before a structural proposal could be "
                "validated."
            ),
        }), 502

    response = proposal.model_dump(mode="json")
    enriched = authoring_result_payload(
        OutlineReady(status="outline_ready", outline=proposal.proposed_outline),
        personas,
    )
    response["persona_reuse_suggestions"] = enriched[
        "persona_reuse_suggestions"
    ]
    record_admin_action(
        actor_id=current_user.student_id,
        action="adventure_outline.refine",
        target="adventure:outline",
        success=True,
    )
    return jsonify(_with_authoring_provenance(
        response,
        workflow="creator",
        operation="apply_structural_refinement",
        prompt_identifier="creator.outline-refinement.v1",
        prompt=OUTLINE_REVISION_SYSTEM_PROMPT,
        request_payload=revision_request,
    )), 200


def _authoring_gateway():
    gateway = current_app.extensions.get("ai_authoring_gateway")
    if gateway is not None:
        return gateway
    return LangChainAuthoringGateway.create(
        model_name=current_app.config.get("AI_AUTHORING_MODEL", "gpt-4.1-mini"),
        temperature=current_app.config.get("AI_AUTHORING_TEMPERATURE", 0.3),
    )


def _validation_error_details(exc: ValidationError) -> list[dict[str, str]]:
    details = []
    for error in exc.errors():
        path = ""
        for part in error["loc"]:
            if isinstance(part, int):
                path += f"[{part}]"
            elif path:
                path += f".{part}"
            else:
                path = str(part)
        details.append({
            "path": path or "request",
            "message": error["msg"],
            "type": error["type"],
        })
    return details


def _validation_failure_response(
    exc: ValidationError,
    *,
    context: str,
):
    details = _validation_error_details(exc)
    logger.warning(
        "AI authoring request validation failed actor_id=%s context=%s errors=%s",
        current_user.student_id,
        context,
        [
            {"path": detail["path"], "type": detail["type"]}
            for detail in details
        ],
    )
    record_admin_action(
        actor_id=current_user.student_id,
        action=f"adventure_{context}.validate",
        target="adventure:draft",
        success=False,
    )
    reasons = "; ".join(
        f'{detail["path"]}: {detail["message"]}' for detail in details
    )
    return jsonify({
        "message": f"Please correct the approved project: {reasons}.",
        "errors": details,
    }), 400


def _record_localization_action(
    *,
    action: str,
    source_id: int,
    success: bool,
) -> None:
    record_admin_action(
        actor_id=current_user.student_id,
        action=action,
        target=f"adventure:{source_id}",
        success=success,
    )


def _localization_validation_failure(
    exc: ValidationError,
    *,
    action: str,
    source_id: int,
):
    details = _validation_error_details(exc)
    logger.warning(
        "Localization request validation failed actor_id=%s action=%s source_id=%s errors=%s",
        current_user.student_id,
        action,
        source_id,
        [
            {"path": detail["path"], "type": detail["type"]}
            for detail in details
        ],
    )
    _record_localization_action(
        action=action,
        source_id=source_id,
        success=False,
    )
    return jsonify({
        "code": "invalid_request",
        "message": "Please correct the localization request.",
        "errors": details,
    }), 400


def _localization_generation_failure(*, action: str, source_id: int):
    _record_localization_action(
        action=action,
        source_id=source_id,
        success=False,
    )
    return jsonify({
        "code": "localization_generation_failed",
        "message": (
            "The AI could not produce a valid localization plan. "
            "Please try again."
        ),
    }), 502


def _localization_draft_generation_failure(*, action: str, source_id: int):
    _record_localization_action(
        action=action,
        source_id=source_id,
        success=False,
    )
    return jsonify({
        "code": "localization_generation_failed",
        "message": (
            "The AI could not produce a valid localized draft. "
            "Please try again."
        ),
    }), 502


def _localization_refinement_generation_failure(
    *,
    action: str,
    source_id: int,
    reason: str,
):
    _record_localization_action(
        action=action,
        source_id=source_id,
        success=False,
    )
    return jsonify({
        "code": "localization_generation_failed",
        "message": (
            "The AI could not produce a valid localization refinement."
        ),
        "reason": reason,
    }), 502


def _localization_preparation_failure(
    error: LocalizationPreparationError,
    *,
    action: str,
    source_id: int,
):
    _record_localization_action(
        action=action,
        source_id=source_id,
        success=False,
    )
    return jsonify(error.payload()), error.status_code


@admin.route(
    "/api/adventures/<int:source_id>/localization/outline",
    methods=["POST"],
)
@admin_required(api=True, user_getter=lambda: current_user)
def generate_localization_outline(source_id: int):
    action = "adventure_localization_outline.generate"
    try:
        generation_request = LocalizationOutlineRequest.model_validate(
            request.get_json(silent=True)
        )
    except ValidationError as exc:
        return _localization_validation_failure(
            exc,
            action=action,
            source_id=source_id,
        )

    try:
        context = LocalizationPreparationService.prepare(
            source_id=source_id,
            expected_content_id=generation_request.source_content_id,
            brief=generation_request.project.brief,
        )
    except LocalizationPreparationError as exc:
        return _localization_preparation_failure(
            exc,
            action=action,
            source_id=source_id,
        )

    try:
        plan = LocalizationOutlineService(_authoring_gateway()).generate(
            generation_request,
            context,
        )
    except LocalizationGenerationError as exc:
        logger.warning(
            "Localization outline generation failed actor_id=%s source_id=%s error_type=%s",
            current_user.student_id,
            source_id,
            type(exc).__name__,
        )
        return _localization_generation_failure(
            action=action,
            source_id=source_id,
        )
    except Exception as exc:
        logger.error(
            "Localization gateway failed actor_id=%s source_id=%s error_type=%s",
            current_user.student_id,
            source_id,
            type(exc).__name__,
        )
        return _localization_generation_failure(
            action=action,
            source_id=source_id,
        )

    _record_localization_action(
        action=action,
        source_id=source_id,
        success=True,
    )
    payload = {
        "status": "plan_ready",
        "plan": plan.model_dump(mode="json"),
        "persona_reuse_suggestions": (
            localization_persona_reuse_suggestions(plan, context)
        ),
    }
    return jsonify(_with_authoring_provenance(
        payload,
        workflow="localizer",
        operation=_generation_operation(
            "generate_outline", "regenerate_outline"
        ),
        prompt_identifier="localizer.plan.v1",
        prompt=LOCALIZATION_OUTLINE_SYSTEM_PROMPT,
        request_payload=generation_request,
        source_content_id=generation_request.source_content_id,
    )), 200


@admin.route(
    "/api/adventures/<int:source_id>/localization/draft",
    methods=["POST"],
)
@admin_required(api=True, user_getter=lambda: current_user)
def generate_localization_draft(source_id: int):
    action = "adventure_localization_draft.generate"
    try:
        draft_request = LocalizationDraftRequest.model_validate(
            request.get_json(silent=True)
        )
    except ValidationError as exc:
        return _localization_validation_failure(
            exc,
            action=action,
            source_id=source_id,
        )

    try:
        context = LocalizationPreparationService.prepare(
            source_id=source_id,
            expected_content_id=draft_request.source_content_id,
            brief=draft_request.project.brief,
        )
    except LocalizationPreparationError as exc:
        return _localization_preparation_failure(
            exc,
            action=action,
            source_id=source_id,
        )

    try:
        personas = dm.list_personas_for_locale(
            draft_request.project.brief.target_locale
        )
        prepared = LocalizationFullDraftService.prepare(
            draft_request,
            context,
            personas,
        )
    except LocalizationPlanError:
        _record_localization_action(
            action=action,
            source_id=source_id,
            success=False,
        )
        return jsonify({
            "code": "invalid_request",
            "message": "Please correct the localization request.",
            "errors": [{
                "path": "project.plan",
                "message": (
                    "The current localization plan is inconsistent with "
                    "the source."
                ),
                "type": "value_error",
            }],
        }), 400
    except AuthoringConflictError:
        _record_localization_action(
            action=action,
            source_id=source_id,
            success=False,
        )
        return jsonify({
            "code": "persona_reuse_conflict",
            "message": (
                "A selected persona is no longer available. Review the "
                "persona choices and try again."
            ),
        }), 409

    try:
        draft = LocalizationFullDraftService(
            _authoring_gateway()
        ).generate(draft_request, context, prepared)
    except LocalizationGenerationError as exc:
        logger.warning(
            "Localization full draft generation failed actor_id=%s source_id=%s error_type=%s",
            current_user.student_id,
            source_id,
            type(exc).__name__,
        )
        return _localization_draft_generation_failure(
            action=action,
            source_id=source_id,
        )
    except Exception as exc:
        logger.error(
            "Localization full draft gateway failed actor_id=%s source_id=%s error_type=%s",
            current_user.student_id,
            source_id,
            type(exc).__name__,
        )
        return _localization_draft_generation_failure(
            action=action,
            source_id=source_id,
        )

    _record_localization_action(
        action=action,
        source_id=source_id,
        success=True,
    )
    payload = draft.model_dump(mode="json")
    return jsonify(_with_authoring_provenance(
        payload,
        workflow="localizer",
        operation=_generation_operation("generate_draft", "regenerate_draft"),
        prompt_identifier="localizer.full-draft.v1",
        prompt=LOCALIZATION_FULL_DRAFT_SYSTEM_PROMPT,
        request_payload=draft_request,
        source_content_id=draft_request.source_content_id,
    )), 200


@admin.route(
    "/api/adventures/<int:source_id>/localization/draft/refine",
    methods=["POST"],
)
@admin_required(api=True, user_getter=lambda: current_user)
def refine_localization_draft(source_id: int):
    action = "adventure_localization_draft.refine"
    try:
        refinement_request = (
            LocalizationDraftRefinementRequest.model_validate(
                request.get_json(silent=True)
            )
        )
    except ValidationError as exc:
        return _localization_validation_failure(
            exc,
            action=action,
            source_id=source_id,
        )

    try:
        context = LocalizationPreparationService.prepare(
            source_id=source_id,
            expected_content_id=refinement_request.source_content_id,
            brief=refinement_request.project.brief,
        )
    except LocalizationPreparationError as exc:
        return _localization_preparation_failure(
            exc,
            action=action,
            source_id=source_id,
        )

    try:
        personas = dm.list_personas_for_locale(
            refinement_request.project.brief.target_locale
        )
        prepared = LocalizationDraftRefinementService.prepare(
            refinement_request,
            context,
            personas,
        )
    except LocalizationPlanError:
        _record_localization_action(
            action=action,
            source_id=source_id,
            success=False,
        )
        return jsonify({
            "code": "invalid_request",
            "message": "Please correct the localization request.",
            "errors": [{
                "path": "project.plan",
                "message": (
                    "The current localization plan is inconsistent with "
                    "the source."
                ),
                "type": "value_error",
            }],
        }), 400
    except AuthoringConflictError:
        _record_localization_action(
            action=action,
            source_id=source_id,
            success=False,
        )
        return jsonify({
            "code": "persona_reuse_conflict",
            "message": (
                "A selected persona is no longer available. Review the "
                "persona choices and try again."
            ),
        }), 409
    except AuthoringGenerationError:
        _record_localization_action(
            action=action,
            source_id=source_id,
            success=False,
        )
        return jsonify({
            "code": "invalid_request",
            "message": "Please correct the localization request.",
            "errors": [{
                "path": "draft",
                "message": (
                    "The current localized draft is inconsistent with the "
                    "approved plan."
                ),
                "type": "value_error",
            }],
        }), 400

    try:
        proposal = LocalizationDraftRefinementService(
            _authoring_gateway()
        ).refine(refinement_request, context, prepared)
    except LocalizationGenerationError as exc:
        logger.warning(
            "Localization draft refinement failed actor_id=%s source_id=%s "
            "scope=%s error_type=%s",
            current_user.student_id,
            source_id,
            refinement_request.scope.type,
            type(exc).__name__,
        )
        return _localization_refinement_generation_failure(
            action=action,
            source_id=source_id,
            reason=str(exc),
        )
    except Exception as exc:
        logger.error(
            "Localization refinement gateway failed actor_id=%s source_id=%s "
            "scope=%s error_type=%s",
            current_user.student_id,
            source_id,
            refinement_request.scope.type,
            type(exc).__name__,
        )
        return _localization_refinement_generation_failure(
            action=action,
            source_id=source_id,
            reason="The localization model could not refine the draft",
        )

    _record_localization_action(
        action=action,
        source_id=source_id,
        success=True,
    )
    payload = proposal.model_dump(mode="json")
    return jsonify(_with_authoring_provenance(
        payload,
        workflow="localizer",
        operation="apply_section_refinement",
        prompt_identifier="localizer.section-refinement.v1",
        prompt=LOCALIZATION_DRAFT_REFINEMENT_SYSTEM_PROMPT,
        request_payload=refinement_request,
        source_content_id=refinement_request.source_content_id,
    )), 200


@admin.route(
    "/api/adventures/<int:source_id>/localization/save",
    methods=["POST"],
)
@admin_required(api=True, user_getter=lambda: current_user)
def save_localized_adventure(source_id: int):
    action = "adventure_localization.save"
    raw_payload = request.get_json(silent=True) or {}
    supplied_history = raw_payload.get("revision_history")
    save_payload = {
        key: value
        for key, value in raw_payload.items()
        if key != "revision_history"
    }
    try:
        save_request = LocalizationSaveRequest.model_validate(
            save_payload
        )
    except ValidationError as exc:
        return _localization_validation_failure(
            exc,
            action=action,
            source_id=source_id,
        )

    try:
        context = LocalizationPreparationService.prepare(
            source_id=source_id,
            expected_content_id=save_request.source_content_id,
            brief=save_request.project.brief,
        )
    except LocalizationPreparationError as exc:
        return _localization_preparation_failure(
            exc,
            action=action,
            source_id=source_id,
        )

    try:
        personas = dm.list_personas_for_locale(
            save_request.project.brief.target_locale
        )
        prepared = LocalizationFullDraftService.prepare_project(
            save_request.project,
            context,
            personas,
        )
        FullDraftService.validate_draft(
            prepared.project,
            save_request.draft,
            prepared.persona_catalog,
        )
        revision_history = (
            AuthoringRevisionHistory.model_validate(supplied_history)
            if supplied_history is not None
            else legacy_revision_history(
                workflow="localizer",
                project=save_request.project,
                draft=save_request.draft,
            )
        )
        validate_history_for_save(
            revision_history,
            project=save_request.project,
            draft=save_request.draft,
            actor_id=current_user.student_id,
            secret_key=current_app.secret_key,
            workflow="localizer",
            source_content_id=save_request.source_content_id,
        )
    except LocalizationPlanError:
        _record_localization_action(
            action=action,
            source_id=source_id,
            success=False,
        )
        return jsonify({
            "code": "invalid_request",
            "message": "Please correct the localization request.",
            "errors": [{
                "path": "project.plan",
                "message": (
                    "The current localization plan is inconsistent with "
                    "the source."
                ),
                "type": "value_error",
            }],
        }), 400
    except AuthoringConflictError:
        _record_localization_action(
            action=action,
            source_id=source_id,
            success=False,
        )
        return jsonify({
            "code": "persona_reuse_conflict",
            "message": (
                "A selected persona is no longer available. Review the "
                "persona choices and try again."
            ),
        }), 409
    except AuthoringGenerationError:
        _record_localization_action(
            action=action,
            source_id=source_id,
            success=False,
        )
        return jsonify({
            "code": "invalid_request",
            "message": "Please correct the localization request.",
            "errors": [{
                "path": "draft",
                "message": (
                    "The current localized draft is inconsistent with the "
                    "approved plan."
                ),
                "type": "value_error",
            }],
        }), 400
    except (ValidationError, AuthoringHistoryError) as exc:
        _record_localization_action(
            action=action,
            source_id=source_id,
            success=False,
        )
        return jsonify({
            "code": "invalid_revision_history",
            "message": f"The revision history is invalid: {exc}.",
        }), 400

    adventure, created, reused, message, error_kind = (
        dm.save_localized_adventure_draft(
            source_id,
            save_request,
            current_user.email,
            revision_history,
            current_user.student_id,
        )
    )
    if adventure is None:
        _record_localization_action(
            action=action,
            source_id=source_id,
            success=False,
        )
        if error_kind == "target_variant_exists":
            source = dm.get_localization_source(source_id)
            existing = (
                dm.find_adventure_family_locale_variant(
                    source.family_id,
                    save_request.project.brief.target_locale,
                )
                if source is not None
                else None
            )
            payload = {
                "code": "target_variant_exists",
                "message": f"{message} Modify or remove that edition instead.",
            }
            if existing is not None:
                payload.update({
                    "existing_adventure_id": existing.adventure_id,
                    "redirect_url": (
                        f"/admin/adventures/{existing.adventure_id}/edit"
                    ),
                })
            return jsonify(payload), 409
        if error_kind in {"conflict", "persona_reuse_conflict"}:
            return jsonify({
                "code": "persona_reuse_conflict",
                "message": message,
            }), 409
        if error_kind in {
            "source_content_mismatch",
            "source_not_published",
        }:
            return jsonify({
                "code": error_kind,
                "message": message,
            }), 409
        status_code = 404 if error_kind == "not_found" else 500
        return jsonify({
            "code": error_kind or "storage_failure",
            "message": message,
        }), status_code

    record_admin_action(
        actor_id=current_user.student_id,
        action=action,
        target=f"adventure:{adventure.adventure_id}",
        success=True,
    )
    return jsonify({
        "adventure_id": adventure.adventure_id,
        "created_personas": created,
        "reused_personas": reused,
        "redirect_url": f"/admin/adventures/{adventure.adventure_id}/edit",
        "message": message,
    }), 201


@admin.route(
    "/api/adventures/<int:source_id>/localization/outline/refine",
    methods=["POST"],
)
@admin_required(api=True, user_getter=lambda: current_user)
def refine_localization_outline(source_id: int):
    action = "adventure_localization_outline.refine"
    try:
        refinement_request = (
            LocalizationPlanRefinementRequest.model_validate(
                request.get_json(silent=True)
            )
        )
    except ValidationError as exc:
        return _localization_validation_failure(
            exc,
            action=action,
            source_id=source_id,
        )

    try:
        context = LocalizationPreparationService.prepare(
            source_id=source_id,
            expected_content_id=refinement_request.source_content_id,
            brief=refinement_request.project.brief,
        )
    except LocalizationPreparationError as exc:
        return _localization_preparation_failure(
            exc,
            action=action,
            source_id=source_id,
        )

    try:
        LocalizationPreparationService.validate_plan(
            refinement_request.project.plan,
            context,
        )
    except (LocalizationPlanError, AttributeError, TypeError):
        _record_localization_action(
            action=action,
            source_id=source_id,
            success=False,
        )
        return jsonify({
            "code": "invalid_request",
            "message": "Please correct the localization request.",
            "errors": [{
                "path": "project.plan",
                "message": (
                    "The current localization plan is inconsistent with "
                    "the source."
                ),
                "type": "value_error",
            }],
        }), 400

    try:
        proposal = LocalizationPlanRefinementService(
            _authoring_gateway()
        ).refine(refinement_request, context)
    except LocalizationGenerationError as exc:
        logger.warning(
            "Localization outline refinement failed actor_id=%s source_id=%s error_type=%s",
            current_user.student_id,
            source_id,
            type(exc).__name__,
        )
        return _localization_generation_failure(
            action=action,
            source_id=source_id,
        )
    except Exception as exc:
        logger.error(
            "Localization refinement gateway failed actor_id=%s source_id=%s error_type=%s",
            current_user.student_id,
            source_id,
            type(exc).__name__,
        )
        return _localization_generation_failure(
            action=action,
            source_id=source_id,
        )

    response = proposal.model_dump(mode="json")
    response["persona_reuse_suggestions"] = (
        localization_persona_reuse_suggestions(
            proposal.proposed_plan,
            context,
        )
    )
    _record_localization_action(
        action=action,
        source_id=source_id,
        success=True,
    )
    return jsonify(_with_authoring_provenance(
        response,
        workflow="localizer",
        operation="apply_plan_refinement",
        prompt_identifier="localizer.plan-refinement.v1",
        prompt=LOCALIZATION_REFINEMENT_SYSTEM_PROMPT,
        request_payload=refinement_request,
        source_content_id=refinement_request.source_content_id,
    )), 200


@admin.route("/api/adventures/ai/draft", methods=["POST"])
@admin_required(api=True, user_getter=lambda: current_user)
def generate_full_adventure_draft():
    try:
        project = FullDraftProject.model_validate(request.get_json(silent=True))
    except ValidationError as exc:
        return _validation_failure_response(exc, context="draft_generation")

    try:
        gateway = _authoring_gateway()
        personas = dm.list_personas_for_locale(project.brief.target_locale)
        draft = FullDraftService(gateway).generate(project, personas)
    except AuthoringConflictError as exc:
        return jsonify({"message": str(exc)}), 409
    except AuthoringGenerationError:
        logger.exception(
            "AI adventure draft generation failed actor_id=%s",
            current_user.student_id,
        )
        record_admin_action(
            actor_id=current_user.student_id,
            action="adventure_draft.generate",
            target="adventure:draft",
            success=False,
        )
        return jsonify({
            "message": "The AI could not generate a valid adventure draft. Please try again."
        }), 502
    except Exception as exc:
        logger.error(
            "AI adventure gateway initialization failed actor_id=%s error_type=%s",
            current_user.student_id,
            type(exc).__name__,
        )
        record_admin_action(
            actor_id=current_user.student_id,
            action="adventure_draft.generate",
            target="adventure:draft",
            success=False,
        )
        return jsonify({
            "message": "The AI could not generate a valid adventure draft. Please try again."
        }), 502

    record_admin_action(
        actor_id=current_user.student_id,
        action="adventure_draft.generate",
        target="adventure:draft",
        success=True,
    )
    payload = draft.model_dump(mode="json")
    return jsonify(_with_authoring_provenance(
        payload,
        workflow="creator",
        operation=_generation_operation("generate_draft", "regenerate_draft"),
        prompt_identifier="creator.full-draft.v1",
        prompt=FULL_DRAFT_SYSTEM_PROMPT,
        request_payload=project,
    )), 200


@admin.route("/api/adventures/ai/draft/refine", methods=["POST"])
@admin_required(api=True, user_getter=lambda: current_user)
def refine_full_adventure_draft():
    try:
        refinement_request = DraftRefinementRequest.model_validate(
            request.get_json(silent=True)
        )
    except ValidationError as exc:
        return _validation_failure_response(exc, context="draft_refinement")

    scope = refinement_request.scope
    try:
        FullDraftService.validate_draft(
            refinement_request.project,
            refinement_request.draft,
        )
    except AuthoringGenerationError as exc:
        logger.warning(
            "AI refinement rejected invalid current draft actor_id=%s scope=%s key=%s error_type=%s",
            current_user.student_id,
            scope.type,
            scope.key or "",
            type(exc).__name__,
        )
        return jsonify({
            "message": "The current draft is invalid. Regenerate it before requesting refinement."
        }), 400

    try:
        gateway = _authoring_gateway()
        personas = dm.list_personas_for_locale(
            refinement_request.project.brief.target_locale
        )
        proposal = DraftRefinementService(gateway).refine(
            refinement_request,
            personas,
        )
    except AuthoringConflictError as exc:
        logger.warning(
            "AI adventure refinement conflict actor_id=%s scope=%s key=%s",
            current_user.student_id,
            scope.type,
            scope.key or "",
        )
        return jsonify({"message": str(exc)}), 409
    except AuthoringGenerationError as exc:
        logger.exception(
            "AI adventure refinement failed actor_id=%s scope=%s key=%s",
            current_user.student_id,
            scope.type,
            scope.key or "",
        )
        record_admin_action(
            actor_id=current_user.student_id,
            action="adventure_draft.refine",
            target=f"adventure:draft:{scope.type}:{scope.key or 'overview'}",
            success=False,
        )
        return jsonify({
            "message": "The AI could not produce a valid refinement.",
            "reason": str(exc),
        }), 502
    except Exception as exc:
        logger.error(
            "AI adventure refinement gateway failed actor_id=%s scope=%s key=%s error_type=%s",
            current_user.student_id,
            scope.type,
            scope.key or "",
            type(exc).__name__,
        )
        return jsonify({
            "message": "The AI could not produce a valid refinement.",
            "reason": "The AI service failed before a proposal could be validated.",
        }), 502

    changed_paths = [change.path for change in proposal.changes]
    logger.info(
        "AI adventure refinement proposed actor_id=%s scope=%s key=%s changed_paths=%s",
        current_user.student_id,
        scope.type,
        scope.key or "",
        changed_paths,
    )
    record_admin_action(
        actor_id=current_user.student_id,
        action="adventure_draft.refine",
        target=f"adventure:draft:{scope.type}:{scope.key or 'overview'}",
        success=True,
    )
    payload = proposal.model_dump(mode="json")
    return jsonify(_with_authoring_provenance(
        payload,
        workflow="creator",
        operation="apply_section_refinement",
        prompt_identifier="creator.section-refinement.v1",
        prompt=REFINEMENT_SYSTEM_PROMPT,
        request_payload=refinement_request,
    )), 200


@admin.route("/api/adventures/ai/draft/save", methods=["POST"])
@admin_required(api=True, user_getter=lambda: current_user)
def save_full_adventure_draft():
    payload = request.get_json(silent=True) or {}
    try:
        project = FullDraftProject.model_validate(payload.get("project"))
        draft = FullAdventureDraft.model_validate(payload.get("draft"))
        personas = dm.list_personas_for_locale(project.brief.target_locale)
        persona_catalog = AdventureOutlineService._catalog(
            project.brief,
            personas,
        )
        FullDraftService.validate_draft(project, draft, persona_catalog)
        supplied_history = payload.get("revision_history")
        revision_history = (
            AuthoringRevisionHistory.model_validate(supplied_history)
            if supplied_history is not None
            else legacy_revision_history(
                workflow="creator",
                project=project,
                draft=draft,
            )
        )
        validate_history_for_save(
            revision_history,
            project=project,
            draft=draft,
            actor_id=current_user.student_id,
            secret_key=current_app.secret_key,
            workflow="creator",
        )
    except ValidationError as exc:
        return _validation_failure_response(exc, context="draft_save")
    except AuthoringHistoryError as exc:
        return jsonify({
            "message": f"The revision history is invalid: {exc}."
        }), 400
    except AuthoringGenerationError as exc:
        logger.warning(
            "AI adventure save boundary rejected actor_id=%s error_type=%s",
            current_user.student_id,
            type(exc).__name__,
        )
        return jsonify({"message": f"The adventure draft is invalid: {exc}."}), 400

    adventure, created, reused, message, error_kind = (
        dm.save_generated_adventure_draft(
            project,
            draft,
            current_user.email,
            revision_history,
            current_user.student_id,
        )
    )
    if adventure is None:
        record_admin_action(
            actor_id=current_user.student_id,
            action="adventure_draft.save",
            target="adventure:new",
            success=False,
        )
        return jsonify({"message": message}), ADVENTURE_WRITE_STATUS.get(error_kind, 500)

    record_admin_action(
        actor_id=current_user.student_id,
        action="adventure_draft.save",
        target=f"adventure:{adventure.adventure_id}",
        success=True,
    )
    return jsonify({
        "adventure_id": adventure.adventure_id,
        "created_personas": created,
        "reused_personas": reused,
        "redirect_url": f"/admin/adventures/{adventure.adventure_id}/edit",
        "message": message,
    }), 201


@admin.route("/api/adventures/", methods=["POST"])
@admin_required(api=True, user_getter=lambda: current_user)
def create_adventure():
    """
    After the admin filled out a form to register a new adventure in the system, this function is called to
    ensure that this adventure is checked on validity and that it is added to the database. The adventure data
    is received in the request body as JSON.
    :param :
    :return:
    """
    if is_valid_email_address(current_user.email):
        adventure_data = request.get_json(silent=True)

        adventure, message, error_kind = dm.create_adventure(
            adventure_data,
            current_user.email,
        )
        if adventure:
            record_admin_action(
                actor_id=current_user.student_id,
                action="adventure.create",
                target=f"adventure:{adventure.adventure_id}",
                success=True,
            )
            return jsonify({
                "id": adventure.adventure_id,
                "message": f"Adventure saved successfully: {message}"
            }), 201
        else:
            record_admin_action(
                actor_id=current_user.student_id,
                action="adventure.create",
                target="adventure:new",
                success=False,
            )
            return jsonify({
                "id": -1,
                "message": message,
            }), ADVENTURE_WRITE_STATUS.get(error_kind, 500)

    abort(400, description="Invalid administrator email address")


@admin.route("/api/adventures", methods=["GET"])
@admin_required(api=True, user_getter=lambda: current_user)
def list_adventures():
    target_locale = request.args.get("target_locale") or None
    statuses = set(request.args.getlist("status")) or None
    all_adventures = dm.list_admin_adventures(target_locale, statuses)
    return jsonify(all_adventures)


@admin.route("/api/adventures/<int:adventure_id>", methods=["GET"])
@admin_required(api=True, user_getter=lambda: current_user)
def fetch_adventure(adventure_id:int):
    if not isinstance(adventure_id, int):
        return jsonify({"id": -1,
                        "message": "wrong adventure_id received"
                        }), 404
    # adventure_id = int(adventure_id)
    if adventure_id < 0:
        return jsonify({"id": -1,
                "message": "wrong adventure_id received"
            }), 404
    if not dm.adventure_exists(adventure_id):
        return jsonify({"id": adventure_id,
                "message": "adventure not found"
            }), 404
    adventure = dm.get_adventure(adventure_id)
    if adventure:
        return adventure
    return jsonify({"id": -1,
                "message": "Adventure not found, or scenes might be missing"
            }), 404


@admin.route("/api/adventures/<int:adventure_id>/readiness", methods=["GET"])
@admin_required(api=True, user_getter=lambda: current_user)
def adventure_readiness(adventure_id: int):
    report = dm.get_authoring_readiness(adventure_id)
    if report is None:
        return jsonify({"message": "Adventure not found."}), 404
    return jsonify(report.as_dict())


@admin.route(
    "/api/adventures/<int:adventure_id>/submit-review",
    methods=["POST"],
)
@admin_required(api=True, user_getter=lambda: current_user)
def submit_adventure_for_review(adventure_id: int):
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"message": "A JSON request body is required."}), 400
    adventure, report, message, error_kind = dm.submit_adventure_for_review(
        adventure_id,
        content_fingerprint=payload.get("content_fingerprint"),
        warning_acceptances=payload.get("warning_acceptances"),
        administrator_id=current_user.student_id,
    )
    success = bool(adventure)
    record_admin_action(
        actor_id=current_user.student_id,
        action="adventure.submit_review",
        target=f"adventure:{adventure_id}",
        success=success,
    )
    if not success:
        body = {"message": message}
        if report is not None:
            body["readiness"] = report.as_dict()
        return jsonify(body), ADVENTURE_WRITE_STATUS.get(error_kind, 500)
    return jsonify({
        "id": adventure.adventure_id,
        "status": adventure.status,
        "message": message,
        "readiness": report.as_dict(),
    })


@admin.route("/api/adventures/<adventure_id>", methods=["PATCH"])
@admin_required(api=True, user_getter=lambda: current_user)
def act_deact_adventure(adventure_id:str):
    """
    The administrator decided to deactivate or activate an adventure
    :param adventure_id:
    :return:
    """
    if not isinstance(adventure_id, str):
        return jsonify({"id": -1,
                        "message": "wrong adventure_id received"
                        }), 404
    adventure_id = int(adventure_id)
    act_deact = request.get_json()
    if not isinstance(act_deact, dict):
        return jsonify({"id": -1,
                "message": "wrong act_deact value received"
            }), 404
    act_deact_order = act_deact.get("is_active", False)

    if not isinstance(act_deact_order, bool):
        return jsonify({"id": -1,
                "message": "wrong act_deact value received"
            }), 404

    current = dm.get_adventure(adventure_id)
    if current is None:
        return jsonify({
            "id": adventure_id,
            "message": "Adventure not found",
        }), 404
    expected_status = "review" if act_deact_order else "published"
    if current.get("status") != expected_status:
        message = (
            "Only an adventure in review can be published."
            if act_deact_order
            else "Only a published adventure can be retired."
        )
        return jsonify({"id": adventure_id, "message": message}), 409

    adventure = dm.act_deact_adventure(adventure_id, act_deact_order)
    success = bool(adventure)
    record_admin_action(
        actor_id=current_user.student_id,
        action="adventure.activation_update",
        target=f"adventure:{adventure_id}",
        success=success,
    )
    if not success:
        return jsonify({
            "id": adventure_id,
            "message": "Adventure activation was not updated",
        }), 404
    message = (
        "Adventure published. Any previously published edition in this "
        "family and locale was retired. Existing learner reservations "
        "remain attached to their exact edition."
        if act_deact_order
        else (
            "Adventure retired. It is no longer offered to new learners; "
            "existing learner reservations remain attached to this edition."
        )
    )
    return jsonify({
                "id": adventure_id,
                "message": message,
                "status": "published" if act_deact_order else "retired",
            }), 201


@admin.route("/admin/adventures/<adventure_id>/edit", methods=["GET"])
@admin_required(user_getter=lambda: current_user)
def edit_adventure(adventure_id:str):
    """
    The admin indicated that an adventure needs an update. The admin first receive a pre-filled form (GET) where-after
    the admin can make the updates. After the submit button is pressed, the form is return to the
    /api/adventures/<adventure_id> route as POST message with the request to store the provided data in the DB.
    :param adventure_id:
    :param user_id:
    :return:
    """
    if not isinstance(adventure_id, str):
        return jsonify({"id": -1,
                        "message": "wrong adventure_id received"
                        }), 404
    adventure_id = int(adventure_id)

    return render_template("admin/adventure_editor.html", adventure_id=adventure_id, student=current_user)


@admin.route("/api/adventures/<adventure_id>", methods=["PUT"])
@admin_required(api=True, user_getter=lambda: current_user)
def update_adventure(adventure_id:str):
    """
    The admin indicated that an adventure needs an update. The admin first receive a pre-filled form (GET) where-after
    the admin can make the updates. After the submit button is pressed, the form is return to this route as POST message
    with the request to store the provided data in the DB.
    :param adventure_id:
    :return:
    """

    try:
        adventure_id = int(adventure_id)
    except (TypeError, ValueError):
        return jsonify({
            "id": -1,
            "message": (
                "Adventure ID is invalid. Return to Adventure "
                "Administration and reopen the adventure."
            ),
        }), 400

    adventure_data = request.get_json(silent=True)
    adventure, message, error_kind, update_kind = dm.update_adventure(
        adventure_id,
        adventure_data,
    )
    if adventure is None:
        record_admin_action(
            actor_id=current_user.student_id,
            action="adventure.update",
            target=f"adventure:{adventure_id}",
            success=False,
        )
        return jsonify({
            "id": adventure_id,
            "message": message,
        }), ADVENTURE_WRITE_STATUS.get(error_kind, 500)

    record_admin_action(
        actor_id=current_user.student_id,
        action="adventure.update",
        target=f"adventure:{adventure_id}",
        success=True,
    )
    return jsonify({
        "id": adventure.adventure_id,
        "message": message,
        "update_kind": update_kind,
        "version_created": update_kind == "version_created",
        "version": adventure.version,
        "status": adventure.status,
        "redirect_url": f"/admin/adventures/{adventure.adventure_id}/edit",
    }), 200


@admin.route("/api/adventures/<adventure_id>", methods=["DELETE"])
@admin_required(api=True, user_getter=lambda: current_user)
def delete_adventure(adventure_id:str):
    """
    The admin indicated that an adventure needs an update. The admin first receive a pre-filled form (GET) where-after
    the admin can make the updates. After the submit button is pressed, the form is return to this route as POST message
    with the request to store the provided data in the DB.
    :param adventure_id:
    :return:
    """
    if not isinstance(adventure_id, str):
        return jsonify({"id": -1,
                        "message": "wrong adventure_id received"
                        }), 404

    adventure_id = int(adventure_id)
    deleted_adventure = dm.delete_adventure(adventure_id)
    success = deleted_adventure is not None
    record_admin_action(
        actor_id=current_user.student_id,
        action="adventure.delete",
        target=f"adventure:{adventure_id}",
        success=success,
    )
    if not success:
        return jsonify({
            "id": adventure_id,
            "message": "Adventure not found",
        }), 404
    return jsonify({"id": adventure_id,
                    "message": "Adventure deleted"
                    }), 200

    """
========================================================================================
=========****************** Persona Administration **************************===========
========================================================================================
"""
@admin.route("/admin/persona_admin", methods=["GET"])
@admin_required(user_getter=lambda: current_user)
def persona_admin():
    """
    After the admin filled out a form to register a new adventure in the system, this function is called to
    ensure that this adventure is checked on validity and that it is added to the database.

    :param adventure:
    :return:
    """
    return render_template("admin/persona_admin.html", student=current_user)

@admin.route("/admin/personas/new", methods=["GET"])
@admin_required(user_getter=lambda: current_user)
def create_persona_page():
    return render_template("admin/persona_admin.html", student=current_user)


@admin.route("/admin/personas/new", methods=["POST"])
@admin_required(api=True, user_getter=lambda: current_user)
def create_persona():
    persona_data = request.get_json()
    persona, result = dm.create_persona(persona_data)
    if persona is None:
        record_admin_action(
            actor_id=current_user.student_id,
            action="persona.create",
            target="persona:new",
            success=False,
        )
        return jsonify({"message": result}), 400

    record_admin_action(
        actor_id=current_user.student_id,
        action="persona.create",
        target=f"persona:{persona.persona_id}",
        success=True,
    )
    return jsonify({
        "id": persona.persona_id,
        "message": "Persona saved successfully"
    }), 201


@admin.route("/api/personas", methods=["GET"])
@admin_required(api=True, user_getter=lambda: current_user)
def list_personas():
    target_locale = request.args.get("target_locale")
    include_retired = request.args.get("include_retired", "").casefold() in {
        "1",
        "true",
        "yes",
    }
    all_personas = (
        dm.list_personas_for_locale(
            target_locale,
            include_retired=include_retired,
        )
        if target_locale
        else dm.get_all_personas()
    )
    serialized_personas = [persona.serialize() for persona in all_personas]
    return jsonify(serialized_personas)

@admin.route("/api/personas/<int:persona_id>", methods=["PUT"])
@admin_required(api=True, user_getter=lambda: current_user)
def update_persona(persona_id:int):
    persona_data = request.get_json()
    persona = dm.update_persona(persona_id, persona_data)
    if persona is None:
        record_admin_action(
            actor_id=current_user.student_id,
            action="persona.update",
            target=f"persona:{persona_id}",
            success=False,
        )
        abort(404, message="Persona not found")
    record_admin_action(
        actor_id=current_user.student_id,
        action="persona.update",
        target=f"persona:{persona_id}",
        success=True,
    )
    version_created = persona.persona_id != persona_id
    image_changed = bool(
        persona_data.get("image_url") or persona_data.get("remove_image")
    )
    if version_created:
        message = (
            "Published persona preserved; a new draft persona version was created. "
            "Published adventures continue using the published persona until the "
            "draft is adopted."
        )
    elif image_changed:
        message = (
            "Persona updated. Adventures using this persona already use the new "
            "portrait; no adventure update is required."
        )
    else:
        message = "Persona updated successfully"
    return jsonify({
        "id": persona.persona_id,
        "message": message,
        "update_kind": "version_created" if version_created else "updated",
        "version_created": version_created,
        "version": persona.version,
        "status": persona.status,
    }), 200


@admin.route(
    "/api/personas/<int:persona_id>/portrait/generate",
    methods=["POST"],
)
@admin_required(api=True, user_getter=lambda: current_user)
def generate_persona_portrait(persona_id: int):
    feedback, failure = _generation_feedback()
    if failure is not None:
        return failure
    persona = dm.get_persona(persona_id)
    if persona is None:
        return jsonify({
            "message": "Persona not found.",
            "code": "persona_not_found",
            "retryable": False,
        }), 404
    action = "persona_portrait.generate"
    target = f"persona:{persona_id}"
    try:
        result = _image_generation_service().generate_persona(
            persona,
            feedback=feedback,
            safety_identifier=_image_safety_identifier(),
        )
    except ImageGenerationError as error:
        return _image_generation_failure(
            error,
            action=action,
            target=target,
        )
    except Exception:
        logger.exception(
            "AI persona portrait generation failed actor_id=%s persona_id=%s",
            current_user.student_id,
            persona_id,
        )
        return _image_generation_failure(
            ImageGenerationError(
                "The image service failed unexpectedly. Please try again.",
                code="image_generation_failed",
                retryable=True,
            ),
            action=action,
            target=target,
        )
    record_admin_action(
        actor_id=current_user.student_id,
        action=action,
        target=target,
        success=True,
    )
    return jsonify(result), 200


@admin.route(
    "/api/adventures/<int:adventure_id>/poster/generate",
    methods=["POST"],
)
@admin_required(api=True, user_getter=lambda: current_user)
def generate_adventure_poster(adventure_id: int):
    feedback, failure = _generation_feedback()
    if failure is not None:
        return failure
    adventure = dm.get_adventure(adventure_id)
    if adventure is None:
        return jsonify({
            "message": "Adventure not found.",
            "code": "adventure_not_found",
            "retryable": False,
        }), 404

    personas = []
    references = []
    seen_persona_ids = set()
    scenes = sorted(
        adventure.get("scenes") or [],
        key=lambda scene: scene.get("scene_order_nr") or 0,
    )
    for scene in scenes:
        try:
            persona_id = int(scene.get("persona_id"))
        except (TypeError, ValueError):
            continue
        if persona_id in seen_persona_ids:
            continue
        seen_persona_ids.add(persona_id)
        persona = dm.get_persona(persona_id)
        if persona is None:
            continue
        personas.append(persona)
        reference = _managed_persona_reference(persona)
        if reference is not None:
            references.append(reference)

    action = "adventure_poster.generate"
    target = f"adventure:{adventure_id}"
    try:
        result = _image_generation_service().generate_adventure_poster(
            adventure,
            personas,
            reference_images=references,
            feedback=feedback,
            safety_identifier=_image_safety_identifier(),
        )
    except ImageGenerationError as error:
        return _image_generation_failure(
            error,
            action=action,
            target=target,
        )
    except Exception:
        logger.exception(
            "AI adventure poster generation failed actor_id=%s adventure_id=%s",
            current_user.student_id,
            adventure_id,
        )
        return _image_generation_failure(
            ImageGenerationError(
                "The image service failed unexpectedly. Please try again.",
                code="image_generation_failed",
                retryable=True,
            ),
            action=action,
            target=target,
        )
    record_admin_action(
        actor_id=current_user.student_id,
        action=action,
        target=target,
        success=True,
    )
    return jsonify(result), 200


@admin.route("/api/personas/<int:persona_id>", methods=["DELETE"])
@admin_required(api=True, user_getter=lambda: current_user)
def delete_persona(persona_id:int):
    persona = dm.delete_persona(persona_id)
    if persona is None:
        record_admin_action(
            actor_id=current_user.student_id,
            action="persona.delete",
            target=f"persona:{persona_id}",
            success=False,
        )
        abort(404, message="Persona not found")
    record_admin_action(
        actor_id=current_user.student_id,
        action="persona.delete",
        target=f"persona:{persona_id}",
        success=True,
    )
    return jsonify({
        "id": persona.persona_id,
        "message": "Persona updated successfully"
    }), 200

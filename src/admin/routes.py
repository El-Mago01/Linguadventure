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

import logging

from flask import Blueprint, current_app, render_template, request, abort, jsonify
from pydantic import ValidationError
from src.data_manager import DataManager as dm
from helper_functions import is_valid_email_address
from flask_login import current_user
from src.authorization import admin_required
from src.adventures.ai_creator import (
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
from src.security_audit import record_admin_action
admin = Blueprint("admin", __name__)
logger = logging.getLogger(__name__)


ADVENTURE_WRITE_STATUS = {
    "validation": 400,
    "not_found": 404,
    "conflict": 409,
    "storage": 500,
}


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
    return jsonify(authoring_result_payload(result, personas)), 200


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
    return jsonify(response), 200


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
    return jsonify(draft.model_dump(mode="json")), 200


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
    return jsonify(proposal.model_dump(mode="json")), 200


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
    except ValidationError as exc:
        return _validation_failure_response(exc, context="draft_save")
    except AuthoringGenerationError as exc:
        logger.warning(
            "AI adventure save boundary rejected actor_id=%s error_type=%s",
            current_user.student_id,
            type(exc).__name__,
        )
        return jsonify({"message": f"The adventure draft is invalid: {exc}."}), 400

    adventure, created, reused, message, error_kind = (
        dm.save_generated_adventure_draft(project, draft, current_user.email)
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

    adventure = dm.act_deact_adventure(adventure_id, act_deact_order)
    success = adventure is not None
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
    return jsonify({
                "id": adventure_id,
                "message": "Activation / deactivation was successful"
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
    adventure, message, error_kind = dm.update_adventure(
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
        "message": "Adventure updated successfully"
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
    return jsonify({
        "id": persona.persona_id,
        "message": "Persona updated successfully"
    }), 200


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

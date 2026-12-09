"""
Endpoint	                                    Frontend responsibility
GET /play/<adventure_id>/<scene_id>             render the scene_player.html
PUT /api/play_scene/<adventure_id>/<scene_id>	Submit a student turn and receive the persona's response.
GET /api/student_adventures	                    Populate the Continue Adventure section.
GET /api/all_adventures	                        Populate the Discover Adventures section.
GET /api/learning_journey	                    Populate progress and learning insights on student_home.html.
GET /api/play_scene/<adventure_id>/<scene_id>   Retrieve the scene context, persona information, vocabulary,
                                                grammar tips, and existing conversation when resuming.
"""
from typing import Any
from uuid import uuid4
import json
from werkzeug import Response
from src.support_functions import field_check, fetch_learning_journey_data
from src.play.session import get_persona_reply, State, dm
import logging

from flask import Blueprint, render_template, request, jsonify, url_for, redirect, flash, session
from flask_login import  login_required, current_user

play = Blueprint("play", __name__)


def _reset_active_attempt() -> None:
    """Discard the one temporary conversation owned by this browser session."""
    session.pop("thread_id", None)
    session.pop("thread_student_id", None)
    session.pop("thread_adventure_id", None)
    session.pop("thread_scene_id", None)
    session.pop("retake_student_id", None)
    session.pop("retake_adventure_id", None)
    session.pop("retake_scene_id", None)
    session["cycle_count"] = 0


def _ensure_active_attempt(student_id: int, adventure_id: int, scene_id: int) -> str:
    """Return a temporary LangGraph thread belonging to this exact scene."""
    expected_context = (student_id, adventure_id, scene_id)
    current_context = (
        session.get("thread_student_id"),
        session.get("thread_adventure_id"),
        session.get("thread_scene_id"),
    )
    if session.get("thread_id") and current_context != expected_context:
        _reset_active_attempt()

    if "thread_id" not in session:
        session["thread_id"] = str(uuid4())
        session["thread_student_id"] = student_id
        session["thread_adventure_id"] = adventure_id
        session["thread_scene_id"] = scene_id
        session["cycle_count"] = 0

    return session["thread_id"]


def _split_saved_list(value) -> list[str]:
    if not value:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    return [item.strip() for item in str(value).split(";") if item.strip()]


def _saved_attempt_response(
    adventure_id: int,
    scene_id: int,
    student_id: int,
    scenes: list[dict],
) -> dict:
    sessions = dm.get_all_session_data_for_scene(
        adventure_id,
        scene_id,
        student_id,
    ) or []
    latest_successful = next(
        (
            saved_session
            for saved_session in sessions
            if saved_session.get("scene_status") == "Achieved"
        ),
        None,
    )
    selected_session = latest_successful or (sessions[0] if sessions else None)
    if selected_session is None:
        return {
            "attempt_id": None,
            "attempt_number": len(sessions) + 1,
            "turns": [],
            "scene_completed": False,
            "feedback": None,
            "next_scene_id": None,
            "next_scene_unlocked": False,
        }

    saved_attempt, reason = dm.get_session_data_by_id(
        selected_session["session_id"]
    )
    if not saved_attempt:
        return {
            "attempt_id": None,
            "attempt_number": len(sessions) + 1,
            "turns": [],
            "scene_completed": False,
            "feedback": None,
            "next_scene_id": None,
            "next_scene_unlocked": False,
        }

    turns = []
    messages = sorted(
        saved_attempt.get("messages") or [],
        key=lambda message: message.get("sequence_nr", 0),
    )
    for message in messages:
        turns.extend([
            {
                "role": "student",
                "text": message.get("student_message", ""),
                "correction": message.get("correction", ""),
            },
            {
                "role": "persona",
                "text": message.get("persona_message", ""),
                "audio_url": None,
            },
        ])

    next_scene_id = None
    for index, scene in enumerate(scenes):
        if scene.get("scene_id") == scene_id and index + 1 < len(scenes):
            next_scene_id = scenes[index + 1].get("scene_id")
            break
    next_scene_unlocked = bool(
        next_scene_id
        and dm.scene_is_unlocked(adventure_id, student_id, next_scene_id)
    )
    goal_achieved = saved_attempt.get("scene_status") == "Achieved"

    return {
        "attempt_id": saved_attempt["session_id"],
        "attempt_number": saved_attempt.get("sequence_nr", 0) + 1,
        "turns": turns,
        "scene_completed": True,
        "feedback": {
            "summary": saved_attempt.get("session_achievement", ""),
            "goal_achieved": goal_achieved,
            "estimated_CEFR_level": saved_attempt.get(
                "estimated_CEFR_level", ""
            ),
            "words_used": _split_saved_list(saved_attempt.get("used_words")),
            "phrases_well": _split_saved_list(
                saved_attempt.get("used_phrases")
            ),
            # This value was not historically persisted on Session.
            "phrases_to_improve": [],
            "grammar_tips": _split_saved_list(
                saved_attempt.get("grammar_tips")
            ),
            "practice_next": saved_attempt.get("improve_next", ""),
        },
        "next_scene_id": next_scene_id,
        "next_scene_unlocked": next_scene_unlocked,
    }


@play.route("/api/all_adventures", methods=["GET"])
@login_required
def all_adventures():
    """
    Fetch all the adventures
    :return:
    """
    print("GET /api/all_adventures")
    if not current_user.is_active:
        return jsonify({"id": -1,
                        "message": "User not active."
                        }), 404
    target_language, reason = dm.get_student_language(current_user.student_id)
    if target_language is None:
        return jsonify({"id": -1,
                        "message": "Target language for the student is not set"
                        }), 404
    all_the_adventures = dm.get_all_adventures(target_language)
    print("====================================================================")
    print("Answer to the api call for /api/play_scene/<int:adventure_id>/<int:scene_id>:")
    print(json.dumps(all_the_adventures, indent=4))
    return jsonify(all_the_adventures)


@play.route("/api/student_adventures", methods=["GET"])
@login_required
def all_student_adventures():
    """
    Fetches all the full adventure data for all the adventures that are registered to this
    student and that matches the target language the student wants to learn. This includes
    some of the session data. The expected fields are:
    {
        "adventure_id": 1,
        "title": "The Lost Backpack",
        "description": "You discover that your backpack is missing...",
        "image_url": "/static/images/adventures/backpack.jpg",
        "language": "Portuguese",
        "status": "completed",
        "progress_percent": 100,
        "total_scenes": 2,
        "completed_scenes": 2,
        "completed_at": "2026-11-22T09:15:00Z",
        "estimated_level": "A2"
    }
    :return:
    """
    print("GET /api/student_adventures")
    if not current_user.is_active:

        return jsonify({"id": -1,
                        "message": "User not active."
                        }), 404

    # Get all the adventure/scene data for the current student
    # This is not yet with the session data. This will be handled
    # in the next step where per adventure the session data is fetched.
    student_adventures = dm.get_all_adventures_for_student(current_user.student_id)
    if student_adventures is None:
        return jsonify({"id": -1,
                        "message": f"No adventures found for student with student_id {current_user.student_id}"
                        }), 404
    all_adventures_for_student = []
    for index in range(len(student_adventures)):
        # Per adventure for this student, fetch the session data.
        # The session data will also include the special field required
        # for this interface (e.g. progress_percent etc.).
        if not "adventure_id" in student_adventures[index]:
            return jsonify({"id": -1,
                        "message": "User not active."
                        }), 404
        if not "scenes" in student_adventures[index]:
            return jsonify({"id": -1,
                            "message": "Adventures must have scenes. Adventure with adventure_id {} does not have scenes."
                            }), 404
        adventure_id = student_adventures[index]["adventure_id"]

        student_adventure_session_evaluation, message = dm.get_full_student_adventure_sessions_data(
            adventure_id=adventure_id,
            student_id=current_user.student_id
        )
        if not student_adventure_session_evaluation:
            return jsonify({"id": -1,
                        "message": f"No sessions found: {message}"
                        }), 404
        fields_to_check = [(
            "status", str),(
            "progress_percent", float),(
            "total_scenes", int),(
            "completed_scenes", int),(
            "estimated_CEFR_level", str
        )]
        mandatory_fields_present, message = field_check(student_adventure_session_evaluation, fields_to_check)
        if not mandatory_fields_present:
            return jsonify({"id": -1,
                            "message": f"Mandatory fields for displaying the adventure not found: {message}"
                            }), 404
        all_adventures_for_student.append(student_adventure_session_evaluation)
    print("====================================================================")
    print("Answer to the api call for /api/play_scene/<int:adventure_id>/<int:scene_id>:")
    print(f"These are the student_adventures: {json.dumps(student_adventures, indent=4)}")
    return jsonify(all_adventures_for_student)


@play.route("/start_adventure/<int:adventure_id>", methods=["GET"])
@login_required
def start_adventure(adventure_id:int):
    """
    Method	Endpoint	        Purpose
    GET	    /api/play_scene/2/3	Retrieve scene, persona, and existing conversation
    PUT	    /api/play_scene/2/3	Submit a typed or recorded message
    PUT	    /api/play_scene/2/3	Finish the scene and request feedback

    When the student selected an adventure to work on, it will receive a screen where it will be able
    to select a scene to play. Scenes might be enabled or locked. If locked, it can be played. An earlier
    session needs to be played first to unlock the current one. The data forwarded to FE includes the
    scenes and their availability (locked/unlocked) which is then displayed to the student

    The following steps are done to prepare the data to be provided to this screen:
    1. check if the student logged on and if the student is active
    2. reserve the adventure for the student by creating a new entry in the student_adventure table with an initial
       status_code, enabling the first scene on the list
    3. fetch all the available adventure data including the scenes
    4. set the values for fields "completed" and "unlocked. These fields are used for the FE to determine which
       scenes are available for the student.
    """
    print("GET: /start_adventure/<int:adventure_id>")

    if not current_user.is_active:
        flash("Can't roll the adventure. Student is not active", "login_error")
        return redirect(url_for("site_landing.login"))

    this_student_adventure, reason = dm.reserve_adventure(adventure_id, current_user.student_id)
    if this_student_adventure is None or len(this_student_adventure) < 1:
        flash(f"Can not reserve the adventure for this student. {reason}", "error")
        return redirect(url_for("site_landing.student_home"))

    if not isinstance(this_student_adventure, list):
        flash(f"Can not reserve the adventure for this student. Reason: wrong type received: {type(this_student_adventure)}")
        return redirect(url_for("site_landing.student_home"))

    student_adventure_data, result = dm.get_full_student_adventure_data(adventure_id, current_user.student_id)

    print(f"student_adventure_status: {student_adventure_data}")
    if student_adventure_data is None or len(student_adventure_data) < 1:
        flash(f"Can not retrieve the adventure status for this student. {result}", "error")
        return redirect(url_for("site_landing.student_home"))

    if "scenes" not in student_adventure_data:
        flash(f"Can not retrieve the scenes status for this student. {result}", "error")
        return redirect(url_for("site_landing.student_home"))

    scenes = student_adventure_data["scenes"]
    for index in range(len(scenes)):
        scene_id = scenes[index].get("scene_id",-1)
        if not dm.get_scene_status(adventure_id, scene_id, current_user.student_id):
            student_adventure_data["scenes"][index]["completed"] = False
            student_adventure_data["scenes"][index]["unlocked"] = False
            if index == 0:
                student_adventure_data["scenes"][index]["unlocked"] = True

    return render_template(
        "play/adventure_start.html",
        student_adventure_status=student_adventure_data
    )


@play.route("/play_scene/<int:adventure_id>/<int:scene_id>", methods=["GET"])
def play_scene(adventure_id: int, scene_id: int):
    """
    requests the scene_player.html file. This scene_player consists of 2 parts:
    1. The part where the selected scene information is shortly displayed, before the chats / audio messages are exchanged
    2. The chat domain where the student can type the chat and where the persona can respond with
       a possible correction
   This route returns a rendered scene_player.html, after which the browser shall request:
   /api/play_scene/<int:adventure_id>/<int:scene_id>
    :param adventure_id:
    :param scene_id:
    :return:
    """
    print("GET /play_scene/<int:adventure_id>/<int:scene_id>")
    if not current_user.is_active:
        flash("You need to be logged in to play a scene.", "error")
        return redirect(url_for("site_landing.login"))
    _reset_active_attempt()

    return render_template("play/scene_player.html", adventure_id=adventure_id, scene_id=scene_id)


@play.route("/api/play_scene/<int:adventure_id>/<int:scene_id>", methods=["GET"])
def scene_execution(adventure_id:int, scene_id:int):
    """
    Fetches all relevant information for the use of a scene and displays this to the adventure_start.html before
    kicking of the scene_player.

    Fields used by the player:
    Field	                Required?	        Usage
    scene.title	            Recommended	        Scene heading
    scene.intro	            Recommended	        Story introduction
    scene.goal	            Recommended	        Student's mission
    scene.vocabulary	    Optional	        Vocabulary panel
    scene.grammar	        Optional	        Grammar panel
    scene.location	        Optional	        Location.
    scene.scene_order_nr	Optional	        Scene number.
    persona.name	        Recommended	        Character name.
    persona.role	        Optional	        Character description.
    persona.portrait_url	Optional	        Character image.
    can_play	            Recommended	        Whether the student is allowed to enter
    :param adventure_id:
    :param scene_id:
    :return:
    Example:
    {
      "adventure": {
        "title": "The Lost Backpack"
      },
      "can_play": true,
      "scene": {
        "scene_id": 2,
        "scene_order_nr": 1,
        "title": "The Café",
        "location": "Rossio, Lisbon",
        "intro": "You enter a small café. Miguel is behind the counter.",
        "goal": "Discover who took your backpack.",
        "vocabulary": "mochila, mesa, perder",
        "grammar": "você viu; eu vi"
      },
      "persona": {
        "name": "Miguel",
        "role": "Café owner",
        "portrait_url": "/static/personas/miguel.png"
      }
    }
    """
    print("GET: /api/play_scene/<int:adventure_id>/<int:scene_id>/")

    if not current_user.is_active:
        return jsonify({
            "message": "You need to be logged in to play a scene"
        }), 403
    print(f"adventure_id: {adventure_id}, type: {type(adventure_id)} scene_id: {scene_id}, type: {type(scene_id)}")
    adventure_info, result = dm.get_full_student_adventure_data(adventure_id, current_user.student_id)
    if adventure_info is None or len(adventure_info) < 1:
        return jsonify({
            "message": f"Can not retrieve the scene information for this student. {result}"
        }), 403
    scenes=adventure_info["scenes"]
    if not isinstance(scenes, list) or len(scenes) < 1:
        return jsonify({
            "message": f"Can not retrieve the scene information for this adventure. {result}"
        }), 403

    # Derive the required information for the scene player
    this_scene = {}
    for scene in scenes:
        if scene.get("scene_id", -1) == scene_id:
            this_scene = scene
            break
    if this_scene is None or len(this_scene) == 0:
        return jsonify({
            "message": f"Can not retrieve the scene information for this adventure. {result}"
        }), 403
    can_play = this_scene.get("can_play", False)
    persona = dict(this_scene.get("persona") or {})
    first_name = str(persona.get("first_name") or "").strip()
    last_name = str(persona.get("last_name") or "").strip()
    if first_name and last_name:
        persona["name"] = f"{first_name} ({last_name})"
    else:
        persona["name"] = first_name or last_name
    this_scene = {**this_scene, "persona": persona}
    attempt_data = _saved_attempt_response(
        adventure_id,
        scene_id,
        current_user.student_id,
        scenes,
    )
    scene_info = {
        "adventure" : {
            "adventure_id" : adventure_id,
            "title" : adventure_info["title"]
        },
        "scene": this_scene,
        "can_play": can_play,
        "persona": persona,
        "language": adventure_info["language"],
        "adventure_completed": adventure_info.get(
            "adventure_completed", False
        ),
        **attempt_data,
    }
    print("====================================================================")
    print("Answer to the api call for /api/play_scene/<int:adventure_id>/<int:scene_id>:")
    print(json.dumps(scene_info, indent=4))
    return jsonify(scene_info), 200


@play.route(
    "/api/play_scene/<int:adventure_id>/<int:scene_id>/attempts",
    methods=["POST"],
)
def start_scene_attempt(adventure_id: int, scene_id: int):
    """Discard temporary state so the next learner turn starts fresh."""
    if not current_user.is_active:
        return jsonify({
            "message": "You need to be logged in to retake a scene."
        }), 403
    if not dm.scene_is_unlocked(
        adventure_id,
        current_user.student_id,
        scene_id,
    ):
        return jsonify({"message": "Scene is locked."}), 403

    completed_attempts = dm.get_nr_of_sessions_for_scene(
        adventure_id,
        scene_id,
        current_user.student_id,
    )
    if completed_attempts < 0:
        return jsonify({"message": "Could not prepare a new attempt."}), 404

    _reset_active_attempt()
    session["retake_student_id"] = current_user.student_id
    session["retake_adventure_id"] = adventure_id
    session["retake_scene_id"] = scene_id
    return jsonify({
        "attempt_id": None,
        "attempt_number": completed_attempts + 1,
        "persona_turn": None,
    }), 200


def check_fields_in_state(state: State)-> tuple[bool, str]:
    """
    For the received state, check if the relevant fields are present in the state in the right format.
    :param state:
    :return:
    """
    if not "messages" in state:
        return False, "Could not derive messages information."
    if not isinstance(state["messages"], list):
        return False, "Could not derive message information."
    if not state["messages"][-1].content:
        return False, "Could not derive content of message information."
    if not "corrections" in state:
        return False, "Could not derive correction information."
    if not isinstance(state["corrections"], list):
        return False, "Could not derive correction information."

    if not "scene_completed" in state:
        return False, "Could not derive information if the scene is completed."
    if not "adventure_completed" in state:
        return False, "Could not derive information if the adventure is completed."
    if not "next_scene_unlocked" in state:
        return False, "Could not derive information if the next scene is unlocked."
    return True, "all good"


@play.route("/api/play_scene/<int:adventure_id>/<int:scene_id>", methods=["PUT"])
def receive_chat(adventure_id:int, scene_id:int):
    """
    Trigger to play a scene.
    An audio or chat message received from the student in the form of:
    {
        "message" : "<the message>"
    }

    From here, the system checks if the call is ligit and if the request contains an audio or chat message.
    The call to session module is prepared and made. The outcome is formatted and forwarded to FE. See
    expected response:
    {
      "student_turn": {
        "role": "student",
        "text": "Bom dias, você vi a minha mochila?"
        "correction": Bom dia, você viu a minha mochila?"
      },
      "persona_turn": {
        "role": "persona",
        "text": "Bom dia! Sim, vi uma mochila preta.",
        "audio_url": "/static/audio/response123.mp3"
      },
      "scene_finished": false
    }
    """
    print("PUT: /api/play_scene/<int:adventure_id>/<int:scene_id>")

    if not current_user.is_active:
        return jsonify({
            "message": "You need to be logged in to play a scene."
        }), 403
    if "cycle_count" not in session:
        session["cycle_count"] = 0
    # Differentiate between text and audio input
    print(f"CYCLE_COUNT {session['cycle_count']}")
    if request.is_json:
        data = request.get_json()
        message = data.get("message","")

    elif "audio" in request.files:
        audio_file = request.files["audio"]
        message = "ola"
        # message = transcribe(audio_file)  # Your speech-to-text function

    else:
        return jsonify({"message" : "Expected a text message or audio file."})
    scene_unlocked = dm.scene_is_unlocked(adventure_id, current_user.student_id, scene_id)
    if not scene_unlocked:
        return jsonify({"message" : "Scene is locked. Unlock first previous scenes."}), 500
    expected_context = (current_user.student_id, adventure_id, scene_id)
    active_context = (
        session.get("thread_student_id"),
        session.get("thread_adventure_id"),
        session.get("thread_scene_id"),
    )
    if session.get("thread_id") and active_context != expected_context:
        _reset_active_attempt()
    if "thread_id" not in session:
        saved_sessions = dm.get_all_session_data_for_scene(
            adventure_id,
            scene_id,
            current_user.student_id,
        ) or []
        has_completed_attempt = any(
            saved_session.get("scene_status") == "Achieved"
            for saved_session in saved_sessions
        )
        retake_context = (
            session.get("retake_student_id"),
            session.get("retake_adventure_id"),
            session.get("retake_scene_id"),
        )
        if has_completed_attempt and retake_context != expected_context:
            return jsonify({
                "message": (
                    "This scene already has a completed attempt. "
                    "Start a retake first."
                )
            }), 409
    # ================================================================================================
    # get_persona_reply is the main call for this function. It gets an answer to the student's message,
    # analyzes the provided message from the students and corrects it. Then it is checked if the
    # goal of the scene is achieved, and if so, if this is the last scene for the adventure
    # If so, the adventure analyzes takes place. All the gathered feedback, insights and replies are
    # listed in state and in persona_reply.
    thread_id = _ensure_active_attempt(
        current_user.student_id,
        adventure_id,
        scene_id,
    )
    state, reason = get_persona_reply(adventure_id, scene_id, message, thread_id)
    # field_list = [()]
    if state is None:
        return jsonify({"message" : f"Could not get persona information. Reason {reason}"}), 500
    fields_ok, reply = check_fields_in_state(state)
    if not fields_ok:
        return jsonify({"message" : reply}), 500

    persona_reply = state["messages"][-1].content

    corrected_text = state["corrections"][-1].content
    all_scenes, reason = dm.get_all_scenes(adventure_id)
    if all_scenes is None or len(all_scenes) == 0:
        return jsonify({"message": f"Could not derive scene information. Reason: {reason}"}), 500

    next_scene_id = None

    for index in range(len(all_scenes)):
        if all_scenes[index] is None:
            return jsonify({"message" : f"Could not derive scene information. Reason: {reason}"}), 500
        if not "scene_id" in all_scenes[index]:
            return jsonify({"message" : f"Could not derive scene information. Reason: {reason}"}), 500
        if all_scenes[index]["scene_id"] == scene_id:
            if index == len(all_scenes)-1:
                next_scene_id = None
            else:
                if all_scenes[index] is None:
                    return jsonify({"message": f"Could not derive next scene information. Reason: {reason}"}), 500
                if not "scene_id" in all_scenes[index+1]:
                    return jsonify({"message": f"Could not derive next scene information. Reason: {reason}"}), 500
                next_scene_id = all_scenes[index+1]["scene_id"]

    session_achievement = "Unknown"
    estimated_level = "Not yet measured"
    adventure_completed = state.get("adventure_completed", False)
    next_scene_unlocked = state.get("next_scene_unlocked", False)
    scene_completed = state.get("scene_completed", False)
    phrases_successfully_used = []
    phrases_to_improve = []
    grammar_tips = []
    words_unlocked = []
    words_successfully_used = "-"
    practice_next = ""
    goal_achieved = state.get("goal_achieved", False)

    if "session_evaluation" in state:
        if "estimated_CEFR_level" in state["session_evaluation"]:
            estimated_level = state["session_evaluation"]["estimated_CEFR_level"]
        if "session_achievement" in state["session_evaluation"]:
            session_achievement = state["session_evaluation"]["session_achievement"]
        if "used_words" in state["session_evaluation"]:
            words_successfully_used = state["session_evaluation"]["used_words"] or ""
            words_successfully_used = words_successfully_used.split(";") if words_successfully_used else []
        if "words_unlocked" in state["session_evaluation"]:
            words_unlocked = state["session_evaluation"]["words_unlocked"]
        if "used_phrases" in state["session_evaluation"]:
            phrases_successfully_used = state["session_evaluation"]["used_phrases"] or ""
            phrases_successfully_used = phrases_successfully_used.split(";") if phrases_successfully_used else []
        if "areas_to_improve" in state["session_evaluation"]:
            phrases_to_improve = state["session_evaluation"]["areas_to_improve"] or ""
            phrases_to_improve = phrases_to_improve.split(";") if phrases_to_improve else []
        if "grammar_tips" in state["session_evaluation"]:
            grammar_tips = state["session_evaluation"]["grammar_tips"]
            grammar_tips = grammar_tips.split(";")
        if "missing_to_next_level" in state["session_evaluation"]:
            practice_next = state["session_evaluation"]["missing_to_next_level"] or ""

    answer = {
        # "state": state,
        "student_turn": {
            "role": "student",
            "text": message,
            'correction':  corrected_text
        },
        "persona_turn": {
            "role": "persona",
            "text": persona_reply,
            "audio_url": ""
        },
        "feedback": {
            "summary": session_achievement,
            "goal_achieved": goal_achieved,
            "estimated_CEFR_level": estimated_level,
            "words_used": words_successfully_used,
            "phrases_well": phrases_successfully_used,
            "phrases_to_improve": phrases_to_improve,
            "grammar_tips": grammar_tips,
            "practice_next": practice_next
        },
        "next_scene_id": next_scene_id,
        "next_scene_unlocked": next_scene_unlocked,
        "scene_completed": scene_completed,
        "adventure_completed" : adventure_completed,
        "attempt_id": state.get("attempt_id"),
        "attempt_number": state.get("attempt_number"),
    }
    if scene_completed:
        _reset_active_attempt()
    else:
        session["cycle_count"] = session["cycle_count"] + 1

    print("====================================================================")
    print("Answer to the api call for /api/play_scene/adventure_id/scene_id:")
    print(json.dumps(answer, indent=4))
    return jsonify(answer), 200

@play.route("/adventure_evaluation/<int:adventure_id>/", methods=["GET"])
def adventure_evaluation(adventure_id):
    """
    Enables the data collection to establish the view of the full adventure evaluation after the last
    scene was completed successfully and the goal was achieved

    :param adventure_id:
    :return:
    """
    print("GET: /adventure_evaluation/<int:adventure_id>/")

    if not current_user.is_authenticated or not current_user.is_active:
        flash("Can't evaluate the adventure. Student is not active or authenticated", "login_error")
        return redirect(url_for('login'))
    if not dm.adventure_exists(adventure_id):
        flash("Can't evaluate the adventure. The adventure identify is not known.", "error")
        return redirect(url_for("site_landing.student_home"))
    return render_template("play/adventure_evaluation.html", adventure_id=adventure_id)


def split_field(field) -> list[str] | list[Any] | Response:
    """
    The field from the DB's can contain ';' to split strings, e.g. the phrases that the student placed
    in the messages. This function split these string into parts and are returned as a list.
    :param field:
    :return:
    """
    if isinstance(field, str):
        return field.split(';')
    if field is None:
        return []
    print("Field is not a string or None")
    flash("Can't evaluate the adventure session. There are issues with the field.", "error")
    return redirect(url_for("site_landing.student_home"))

@play.route("/api/adventure_evaluation/<int:adventure_id>/", methods=["GET"])
def get_adventure_session_data(adventure_id):
    """
    Is called when the last scene of the adventure was completed.
    provides both the data of the sessions and the adventure related data, Adds some extra data and returns a tailored
    JSON file with specific data-fields that is relevant for the completed adventure.
    :param adventure_id:
    :return:
    """
    print("GET: /api/adventure_evaluation/<int:adventure_id>/")

    if not current_user.is_authenticated or not current_user.is_active:
        return jsonify({
            "message": "Can't load the adventure data. Student is not active or authenticated"
        }), 500
    if not dm.adventure_exists(adventure_id):
        return jsonify({
            "message": "Can't load the adventure data. The adventure identify is not known. "
        }), 500

    adventure_session_data, reason = dm.get_full_student_adventure_sessions_data(adventure_id, student_id=current_user.student_id)
    if adventure_session_data is None:
        return jsonify({
            "message": "Can't load the adventure data. "
                       "Could not fetch the full adventure "
                       f"frame and session data.\n{reason}"
        }), 500

    # A possible answer
    # {
    #     "adventure": {
    #         "id": adventure_id,
    #         "title": adventure_data.get("title", "No title found"),
    #         "description": adventure_data.get("description", "No description found"),
    #         "image_url": adventure_data.get("image_url", "No image url found"),
    #         "completed": completed,
    #         "completed_at": "2026-11-22T09:15:00Z",
    #         "total_scenes": len(adventure_data.get("scenes", [])),
    #         "completed_scenes": status_code.count("2"),
    #     },
    #     "evaluation": {
    #         "summary": session_evaluation_data.get("adventure_achievement", "Not available"),
    #         "estimated_level": session_evaluation_data.get("estimated_CEFR_level", "Not estimated_CEFR_level"),
    #         "goal_achieved": completed,
    #         "strengths": strengths,
    #         "areas_to_improve": areas_for_improvement,
    #         "practice_tips": practice_tips,
    #         "generated_at": "2026-11-22T09:15:00Z"
    #     },
    #     "scenes": scenes,
    # }
    print("====================================================================")
    print("Answer to the api call for /api/adventure_evaluation/<int:adventure_id>/:")
    print(adventure_session_data)
    return jsonify(adventure_session_data), 200


@play.route("/api/learning_journey", methods=["GET"], strict_slashes=False)
def learning_journey():
    """
    Calls for the data that enables an overview of all the adventures a user made. Here the student can find
    answers to questions like:
    What were the learning points of the various adventures accomplished?,
    What do I need to do to get a higher score?
    etc.
    :return:
    """
    print("GET: /api/learning_journey/")

    if not current_user.is_authenticated:
        return jsonify({"message": "User not authenticated"}), 401
    if not current_user.is_active:
        return jsonify({"message": "User is not active"}), 403

    student_adventures, reason = dm.get_all_student_adventures(student_id=current_user.student_id)
    if student_adventures is None:
        return jsonify({"message": f"Could not fetch adventures. Reason: {reason}"}), 500
    sessions, reason = dm.get_sessions_data(student_id=current_user.student_id)
    if sessions is None:
        return jsonify({"message": f"Could not fetch scene attempts. Reason: {reason}"}), 500

    learning_journey_data, reason = fetch_learning_journey_data(
        student_adventures,
        sessions,
    )
    if not learning_journey_data:
        return jsonify({"message": f"Could not fetch learning journey data. Reason {reason}"}), 500
    print("====================================================================")
    print("Answer to the api call for /api/learning_journey/:")
    print(json.dumps(learning_journey_data, indent=2), 200)
    return jsonify(learning_journey_data), 200
    # A possible repl
    # fixed_reply = {
    #     "summary": {
    #         "adventures_started": 3,
    #         "adventures_completed": 2,
    #         "scenes_completed": 5,
    #         "average_score": None
    #     },
    #     "recent_feedback": [],
    #     "learned_vocabulary": {
    #         "implemented": False
    #     },
    #     "learned_grammar": {
    #         "implemented": False
    #     }
    # }



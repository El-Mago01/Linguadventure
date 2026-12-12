from types import SimpleNamespace
from unittest.mock import patch
from contextlib import contextmanager

from flask import Flask
from langchain_core.messages import AIMessage, HumanMessage


def _scene_app():
    from src.play import routes

    app = Flask(__name__)
    app.config.update(SECRET_KEY="test-secret", TESTING=True)
    app.register_blueprint(routes.play)
    return app, routes


def _adventure_data():
    return {
        "title": "Lisbon Adventure",
        "language": "Portuguese",
        "adventure_completed": False,
        "scenes": [
            {
                "scene_id": 1,
                "scene_order_nr": 1,
                "title": "At the café",
                "can_play": True,
                "persona": {"first_name": "Miguel", "last_name": "Pereira"},
            },
            {
                "scene_id": 2,
                "scene_order_nr": 2,
                "title": "At the station",
                "can_play": True,
                "persona": {"first_name": "Sofia", "last_name": "Costa"},
            },
        ],
    }


@contextmanager
def _authorized_scene(routes):
    with (
        patch.object(
            routes.dm,
            "adventure_access_for_student",
            return_value=(True, "OK"),
        ),
        patch.object(
            routes.dm,
            "student_adventure_exists",
            return_value=True,
        ),
        patch.object(routes.dm, "scene_exists", return_value=True),
        patch.object(routes.dm, "scene_is_unlocked", return_value=True),
    ):
        yield


def test_opening_scene_discards_unfinished_conversation_state():
    app, routes = _scene_app()

    with (
        _authorized_scene(routes),
        patch.object(
            routes,
            "current_user",
            SimpleNamespace(is_active=True, student_id=7),
        ),
        patch.object(routes, "render_template", return_value="scene player"),
    ):
        with app.test_client() as client:
            with client.session_transaction() as flask_session:
                flask_session["thread_id"] = "unfinished-thread"
                flask_session["cycle_count"] = 6

            response = client.get("/play_scene/1/1")

            with client.session_transaction() as flask_session:
                assert "thread_id" not in flask_session
                assert flask_session["cycle_count"] == 0

    assert response.status_code == 200


def test_retake_resets_temporary_state_without_creating_an_attempt():
    app, routes = _scene_app()

    with (
        _authorized_scene(routes),
        patch.object(
            routes,
            "current_user",
            SimpleNamespace(is_active=True, student_id=7),
        ),
        patch.object(
            routes.dm,
            "get_nr_of_sessions_for_scene",
            return_value=2,
        ),
    ):
        with app.test_client() as client:
            with client.session_transaction() as flask_session:
                flask_session["thread_id"] = "completed-thread"
                flask_session["cycle_count"] = 4

            response = client.post("/api/play_scene/1/1/attempts")

            with client.session_transaction() as flask_session:
                assert "thread_id" not in flask_session
                assert flask_session["cycle_count"] == 0

    assert response.status_code == 200
    assert response.get_json() == {
        "attempt_id": None,
        "attempt_number": 3,
        "persona_turn": None,
    }


def test_scene_get_restores_latest_successful_attempt_read_only():
    app, routes = _scene_app()
    sessions = [
        {
            "session_id": 42,
            "sequence_nr": 2,
            "scene_status": "Needs retry",
        },
        {
            "session_id": 41,
            "sequence_nr": 1,
            "scene_status": "Achieved",
        },
    ]
    saved_attempt = {
        "session_id": 41,
        "sequence_nr": 1,
        "scene_status": "Achieved",
        "session_achievement": "Asked for directions successfully.",
        "estimated_CEFR_level": "A2",
        "used_words": "estação;perto",
        "used_phrases": "Onde fica a estação?",
        "grammar_tips": "Use onde fica for locations.",
        "improve_next": "Practice longer answers.",
        "messages": [
            {
                "sequence_nr": 0,
                "student_message": "Onde fica a estação?",
                "persona_message": "A estação fica perto daqui.",
                "correction": "Onde fica a estação?",
            }
        ],
    }

    with (
        _authorized_scene(routes),
        patch.object(
            routes,
            "current_user",
            SimpleNamespace(is_active=True, student_id=7),
        ),
        patch.object(
            routes.dm,
            "get_full_student_adventure_data",
            return_value=(_adventure_data(), "OK"),
        ),
        patch.object(
            routes.dm,
            "get_all_session_data_for_scene",
            return_value=sessions,
        ),
        patch.object(
            routes.dm,
            "get_session_data_by_id",
            return_value=(saved_attempt, "OK"),
        ),
    ):
        with app.test_client() as client:
            response = client.get("/api/play_scene/1/1")

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["attempt_id"] == 41
    assert payload["attempt_number"] == 2
    assert payload["scene_completed"] is True
    assert payload["next_scene_id"] == 2
    assert payload["next_scene_unlocked"] is True
    assert payload["turns"] == [
        {
            "role": "student",
            "text": "Onde fica a estação?",
            "correction": "Onde fica a estação?",
        },
        {
            "role": "persona",
            "text": "A estação fica perto daqui.",
            "audio_url": None,
        },
    ]
    assert payload["feedback"] == {
        "summary": "Asked for directions successfully.",
        "goal_achieved": True,
        "estimated_CEFR_level": "A2",
        "words_used": ["estação", "perto"],
        "phrases_well": ["Onde fica a estação?"],
        "phrases_to_improve": [],
        "grammar_tips": ["Use onde fica for locations."],
        "practice_next": "Practice longer answers.",
    }


def test_turn_limit_feedback_is_returned_without_saving_an_attempt():
    from src.play import session as session_module

    evaluation = SimpleNamespace(
        model_dump=lambda: {
            "session_achievement": "Practised asking for directions.",
            "estimated_CEFR_level": "A1",
            "strengths": "",
            "areas_to_improve": "Use complete questions.",
            "missing_to_next_level": "Practise question forms.",
            "used_words": "estação",
            "used_phrases": "",
            "grammar_tips": "Use onde fica.",
        }
    )
    evaluator = SimpleNamespace(invoke=lambda _messages: evaluation)
    state = {
        "messages": [
            HumanMessage(content="Estação?"),
            AIMessage(content="Pode repetir?"),
        ],
        "corrections": [],
        "scene_info": {
            "complexity": "simple",
            "target_language": "Portuguese",
            "title": "At the station",
            "goal": "Ask for directions",
            "description": "Find the station.",
        },
        "goal_achieved": False,
        "max_cycle_achieved": True,
        "scene_completed": True,
        "adventure_id": 1,
        "scene_id": 2,
        "student_id": 7,
    }

    def fail_if_saved(*_args, **_kwargs):
        raise AssertionError("turn-limit attempts must not be stored")

    with (
        patch.object(
            session_module,
            "current_user",
            SimpleNamespace(is_authenticated=True),
        ),
        patch.object(
            session_module,
            "llm",
            SimpleNamespace(
                with_structured_output=lambda *_args, **_kwargs: evaluator
            ),
        ),
        patch.object(
            session_module.dm,
            "store_session_data",
            side_effect=fail_if_saved,
        ),
    ):
        result = session_module.session_evaluator.__wrapped__(state)

    assert result == {"session_evaluation": evaluation.model_dump()}


def test_successful_evaluation_returns_the_saved_attempt_identity():
    from src.play import session as session_module

    evaluation = SimpleNamespace(
        model_dump=lambda: {
            "session_achievement": "Asked for directions.",
            "estimated_CEFR_level": "A1",
            "strengths": "",
            "areas_to_improve": "",
            "missing_to_next_level": "Practise longer answers.",
            "used_words": "estação",
            "used_phrases": "Onde fica?",
            "grammar_tips": "Use onde fica.",
        }
    )
    evaluator = SimpleNamespace(invoke=lambda _messages: evaluation)
    state = {
        "messages": [
            HumanMessage(content="Onde fica a estação?"),
            AIMessage(content="Fica perto daqui."),
        ],
        "corrections": [],
        "scene_info": {
            "complexity": "simple",
            "target_language": "Portuguese",
            "title": "At the station",
            "goal": "Ask for directions",
            "description": "Find the station.",
        },
        "goal_achieved": True,
        "max_cycle_achieved": False,
        "scene_completed": True,
        "adventure_id": 1,
        "scene_id": 2,
        "student_id": 7,
    }
    stored_attempt = SimpleNamespace(session_id=41, sequence_nr=1)

    with (
        patch.object(
            session_module,
            "current_user",
            SimpleNamespace(is_authenticated=True),
        ),
        patch.object(
            session_module,
            "llm",
            SimpleNamespace(
                with_structured_output=lambda *_args, **_kwargs: evaluator
            ),
        ),
        patch.object(
            session_module.dm,
            "store_session_data",
            return_value=(stored_attempt, "OK"),
        ),
    ):
        result = session_module.session_evaluator.__wrapped__(state)

    assert result == {
        "session_evaluation": evaluation.model_dump(),
        "attempt_id": 41,
        "attempt_number": 2,
    }


def test_first_turn_initializes_temporary_counter_without_page_get():
    app, routes = _scene_app()
    state = {
        "messages": [SimpleNamespace(content="A estação fica perto daqui.")],
        "corrections": [SimpleNamespace(content="Onde fica a estação?")],
        "scene_completed": False,
        "adventure_completed": False,
        "next_scene_unlocked": False,
        "goal_achieved": False,
    }

    with (
        _authorized_scene(routes),
        patch.object(
            routes,
            "current_user",
            SimpleNamespace(is_active=True, student_id=7),
        ),
        patch.object(routes, "get_persona_reply", return_value=(state, "OK")),
        patch.object(
            routes.dm,
            "get_all_session_data_for_scene",
            return_value=None,
        ),
        patch.object(
            routes.dm,
            "get_all_scenes",
            return_value=([{"scene_id": 1}], "OK"),
        ),
    ):
        with app.test_client() as client:
            response = client.put(
                "/api/play_scene/1/1",
                json={"message": "Onde fica a estação?"},
            )

    assert response.status_code == 200


def test_direct_turn_for_another_scene_cannot_reuse_hidden_conversation():
    app, routes = _scene_app()
    used_threads = []
    state = {
        "messages": [SimpleNamespace(content="A estação fica perto daqui.")],
        "corrections": [SimpleNamespace(content="Onde fica a estação?")],
        "scene_completed": False,
        "adventure_completed": False,
        "next_scene_unlocked": False,
        "goal_achieved": False,
    }

    def reply(_adventure_id, _scene_id, _message, thread_id):
        used_threads.append(thread_id)
        return state, "OK"

    with (
        _authorized_scene(routes),
        patch.object(
            routes,
            "current_user",
            SimpleNamespace(is_active=True, student_id=7),
        ),
        patch.object(routes, "get_persona_reply", side_effect=reply),
        patch.object(
            routes.dm,
            "get_all_session_data_for_scene",
            return_value=None,
        ),
        patch.object(
            routes.dm,
            "get_all_scenes",
            return_value=([{"scene_id": 2}], "OK"),
        ),
    ):
        with app.test_client() as client:
            with client.session_transaction() as flask_session:
                flask_session["thread_id"] = "scene-one-thread"
                flask_session["thread_student_id"] = 7
                flask_session["thread_adventure_id"] = 1
                flask_session["thread_scene_id"] = 1
                flask_session["cycle_count"] = 3

            response = client.put(
                "/api/play_scene/1/2",
                json={"message": "Onde fica a estação?"},
            )

            with client.session_transaction() as flask_session:
                assert flask_session["thread_scene_id"] == 2
                assert flask_session["cycle_count"] == 1

    assert response.status_code == 200
    assert used_threads != ["scene-one-thread"]


def test_completed_scene_requires_explicit_retake_before_another_turn():
    app, routes = _scene_app()

    def fail_if_conversation_starts(*_args, **_kwargs):
        raise AssertionError("a completed attempt must remain read-only")

    with (
        _authorized_scene(routes),
        patch.object(
            routes,
            "current_user",
            SimpleNamespace(is_active=True, student_id=7),
        ),
        patch.object(
            routes.dm,
            "get_all_session_data_for_scene",
            return_value=[{
                "session_id": 41,
                "sequence_nr": 1,
                "scene_status": "Achieved",
            }],
        ),
        patch.object(
            routes,
            "get_persona_reply",
            side_effect=fail_if_conversation_starts,
        ),
    ):
        with app.test_client() as client:
            response = client.put(
                "/api/play_scene/1/1",
                json={"message": "Let me try again."},
            )

    assert response.status_code == 409
    assert response.get_json() == {
        "message": "This scene already has a completed attempt. Start a retake first."
    }

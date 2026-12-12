from types import SimpleNamespace
from unittest.mock import patch
from contextlib import contextmanager

import pytest
from flask import Flask
from langchain_core.messages import AIMessage, HumanMessage

from src.models import Session, db
from src.play.data_manager import SessionDataManager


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


def test_scene_player_api_derives_persona_display_name():
    from src.play import routes

    app = Flask(__name__)
    app.config.update(SECRET_KEY="test-secret", TESTING=True)
    app.register_blueprint(routes.play)
    adventure_data = {
        "title": "Lisbon Adventure",
        "language": "Portuguese",
        "scenes": [
            {
                "scene_id": 1,
                "title": "At the café",
                "can_play": True,
                "persona": {
                    "persona_id": 7,
                    "first_name": "Miguel",
                    "last_name": "Pereira",
                    "nationality": "Portuguese",
                    "description": "A friendly café owner",
                    "gender": "male",
                    "age": 34,
                    "role": "Café owner",
                    "image_url": "",
                },
            }
        ],
    }

    with (
        _authorized_scene(routes),
        patch.object(
            routes,
            "current_user",
            SimpleNamespace(is_active=True, student_id=1),
        ),
        patch.object(
            routes.dm,
            "get_full_student_adventure_data",
            return_value=(adventure_data, "OK"),
        ),
        patch.object(
            routes.dm,
            "get_all_session_data_for_scene",
            return_value=None,
        ),
    ):
        with app.test_client() as client:
            response = client.get("/api/play_scene/1/1")

    assert response.status_code == 200
    persona = response.get_json()["persona"]
    assert persona["name"] == "Miguel (Pereira)"
    assert persona["first_name"] == "Miguel"
    assert persona["last_name"] == "Pereira"


def test_scene_player_api_exposes_canonical_adventure_locale():
    from src.play import routes

    app = Flask(__name__)
    app.config.update(SECRET_KEY="test-secret", TESTING=True)
    app.register_blueprint(routes.play)
    adventure_data = {
        "title": "Lisbon Adventure",
        "language": "Portuguese",
        "target_locale": "pt-PT",
        "scenes": [
            {
                "scene_id": 1,
                "title": "At the café",
                "language": "No objective for this scene",
                "learning_focus": "No objective for this scene",
                "can_play": True,
                "persona": {},
            }
        ],
    }

    with (
        _authorized_scene(routes),
        patch.object(
            routes,
            "current_user",
            SimpleNamespace(is_active=True, student_id=1),
        ),
        patch.object(
            routes.dm,
            "get_full_student_adventure_data",
            return_value=(adventure_data, "OK"),
        ),
        patch.object(
            routes.dm,
            "get_all_session_data_for_scene",
            return_value=None,
        ),
    ):
        with app.test_client() as client:
            response = client.get("/api/play_scene/1/1")

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["language_code"] == "pt-PT"
    assert payload["adventure"]["target_locale"] == "pt-PT"


def test_store_session_data_preserves_evaluated_words_and_phrases():
    app = Flask(__name__)
    app.config.update(
        SQLALCHEMY_DATABASE_URI="sqlite://",
        TESTING=True,
    )
    db.init_app(app)

    with app.app_context():
        db.create_all()
        session_data = {
            "messages": [
                AIMessage(content="Scene introduction"),
                HumanMessage(content="Onde fica a estação?"),
                AIMessage(content="A estação fica perto daqui."),
            ],
            "corrections": [
                AIMessage(content=""),
                AIMessage(content=""),
                AIMessage(content="Onde fica a estação?"),
            ],
            "session_evaluation": {
                "session_achievement": "Asked for directions.",
                "estimated_CEFR_level": "A1",
                "used_words": "estação;perto",
                "used_phrases": "Onde fica a estação?",
                "grammar_tips": "Use onde fica for locations.",
                "missing_to_next_level": "Use more complete sentences.",
            },
            "goal_achieved": True,
        }

        with patch.object(
            SessionDataManager,
            "get_nr_of_sessions_for_scene",
            return_value=0,
        ):
            stored_session, reason = SessionDataManager.store_session_data(
                adventure_id=1,
                scene_id=1,
                student_id=1,
                session_data=session_data,
            )

        assert reason == "OK"
        persisted_session = db.session.get(Session, stored_session.session_id)
        assert persisted_session.used_words == "estação;perto"
        assert persisted_session.used_phrases == "Onde fica a estação?"

        db.session.remove()
        db.drop_all()


@pytest.mark.parametrize(
    ("used_words", "used_phrases", "expected_words", "expected_phrases"),
    [
        (
            "estação;perto",
            "Onde fica a estação?;A estação fica perto?",
            ["estação", "perto"],
            ["Onde fica a estação?", "A estação fica perto?"],
        ),
        (None, None, [], []),
    ],
    ids=["evaluated-examples", "no-examples"],
)
def test_scene_completion_returns_evaluated_words_and_phrases(
    used_words,
    used_phrases,
    expected_words,
    expected_phrases,
):
    from src.play import routes

    app = Flask(__name__)
    app.config.update(SECRET_KEY="test-secret", TESTING=True)
    app.register_blueprint(routes.play)
    state = {
        "messages": [SimpleNamespace(content="A estação fica perto daqui.")],
        "corrections": [SimpleNamespace(content="Onde fica a estação?")],
        "scene_completed": True,
        "adventure_completed": False,
        "next_scene_unlocked": True,
        "goal_achieved": True,
        "attempt_id": 41,
        "attempt_number": 2,
        "session_evaluation": {
            "session_achievement": "Asked for directions.",
            "estimated_CEFR_level": "A1",
            "used_words": used_words,
            "used_phrases": used_phrases,
            "areas_to_improve": "Use the polite form;Add por favor",
            "missing_to_next_level": "Practice complete polite requests.",
        },
    }

    with (
        _authorized_scene(routes),
        patch.object(
            routes,
            "current_user",
            SimpleNamespace(is_active=True, student_id=1),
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
            with client.session_transaction() as flask_session:
                flask_session["cycle_count"] = 0
            response = client.put(
                "/api/play_scene/1/1",
                json={"message": "Onde fica a estação?"},
            )

    assert response.status_code == 200
    feedback = response.get_json()["feedback"]
    assert response.get_json()["attempt_id"] == 41
    assert response.get_json()["attempt_number"] == 2
    assert feedback["estimated_CEFR_level"] == "A1"
    assert feedback["words_used"] == expected_words
    assert feedback["phrases_well"] == expected_phrases
    assert feedback["phrases_to_improve"] == [
        "Use the polite form",
        "Add por favor",
    ]
    assert feedback["practice_next"] == "Practice complete polite requests."

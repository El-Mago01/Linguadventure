from types import SimpleNamespace
from unittest.mock import patch

import pytest
from flask import Flask
from langchain_core.messages import AIMessage, HumanMessage

from src.adventures.data_manager import AdventureDataManager
from src.errors import StudentStorageError
from src.models import Adventure, Persona, Student, db
from src.site_landing.data_manager import StudentDataManager


def _scene_payload(persona_id: int) -> dict:
    return {
        "title": "At the café",
        "persona_id": persona_id,
        "steps": "Ask for help.",
    }


def test_adventure_complexity_is_serialized_without_legacy_level():
    adventure = Adventure(
        title="Lost in Lisbon",
        complexity="moderate",
        minutes=15,
    )

    serialized = adventure.serialize()

    assert serialized["complexity"] == "moderate"
    assert "level" not in serialized


@pytest.mark.parametrize("complexity", ["expert", "Moderate"])
def test_adventure_validation_rejects_noncanonical_complexity(complexity):
    app = Flask(__name__)
    app.config.update(SQLALCHEMY_DATABASE_URI="sqlite://", TESTING=True)
    db.init_app(app)

    with app.app_context():
        db.create_all()
        persona = Persona(
            first_name="Sofia",
            last_name="Silva",
            nationality="Portuguese",
            description="Helpful café owner",
            gender="female",
            age=35,
            role="Café owner",
            target_locale="pt-PT",
            status="published",
        )
        db.session.add(persona)
        db.session.commit()

        valid, reason = AdventureDataManager.validate_adventure_payload(
            {
                "title": "Lost in Lisbon",
                "target_locale": "pt-PT",
                "complexity": complexity,
                "scenes": [_scene_payload(persona.persona_id)],
            },
            require_overview_fields=True,
        )

        assert valid is False
        assert "Simple, Moderate, or Complex" in reason

        db.session.remove()
        db.drop_all()


def test_persona_prompt_uses_learner_level_but_not_adventure_complexity():
    from src.play.session import actor_setup

    prompt = actor_setup(
        {
            "target_language": "Portuguese",
            "complexity": "complex",
            "persona": {
                "first_name": "Sofia",
                "last_name": "Silva",
                "role": "Café owner",
                "gender": "female",
                "description": "helpful",
            },
            "goal": "Ask for directions",
            "steps": "Ask and answer one question.",
            "exit": "Directions were understood.",
        },
        learner_level="B1",
    )

    assert "B1" in prompt
    assert "complex" not in prompt.lower()


def test_persona_prompt_starts_simple_when_learner_level_is_unknown():
    from src.play.session import actor_setup

    prompt = actor_setup(
        {
            "target_language": "Portuguese",
            "persona": {
                "first_name": "Sofia",
                "last_name": "Silva",
                "role": "Café owner",
                "gender": "female",
                "description": "helpful",
            },
            "goal": "Ask for directions",
            "steps": "Ask and answer one question.",
            "exit": "Directions were understood.",
        },
        learner_level="not-a-level",
    )

    assert "clear, simple language" in prompt.lower()
    assert "adapt" in prompt.lower()


def test_scene_evaluator_is_blind_and_preserves_transcript_order():
    from src.play import session as session_module

    captured = {}
    evaluation = SimpleNamespace(
        model_dump=lambda: {
            "session_achievement": "Asked for directions.",
            "estimated_CEFR_level": "A2",
            "strengths": "Clear question",
            "areas_to_improve": "Longer answer",
            "missing_to_next_level": "Connect ideas",
            "used_words": "estação",
            "used_phrases": "Onde fica?",
            "grammar_tips": "Use complete questions",
        }
    )

    class Evaluator:
        def invoke(self, messages):
            captured["messages"] = messages
            return evaluation

    state = {
        "messages": [
            HumanMessage(content="first learner turn"),
            AIMessage(content="first persona turn"),
            HumanMessage(content="second learner turn"),
            AIMessage(content="second persona turn"),
        ],
        "corrections": [],
        "scene_info": {
            "level": "PRIVATE-CEFR-MARKER",
            "complexity": "PRIVATE-COMPLEXITY-MARKER",
            "target_language": "Portuguese",
            "title": "At the station",
            "goal": "Ask for directions",
            "description": "Find the station.",
        },
        "goal_achieved": False,
        "max_cycle_achieved": True,
    }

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
                with_structured_output=lambda *_args, **_kwargs: Evaluator()
            ),
        ),
    ):
        session_module.session_evaluator.__wrapped__(state)

    contents = [message.content for message in captured["messages"]]
    combined = "\n".join(contents)
    assert "PRIVATE-CEFR-MARKER" not in combined
    assert "PRIVATE-COMPLEXITY-MARKER" not in combined
    assert contents[1:] == [
        "first learner turn",
        "first persona turn",
        "second learner turn",
        "second persona turn",
    ]


def test_adventure_evaluator_excludes_profile_complexity_and_prior_estimates():
    from src.play import session as session_module

    captured = {}
    evaluation = SimpleNamespace(
        model_dump=lambda: {
            "adventure_achievement": "Completed the journey.",
            "estimated_CEFR_level": "B1",
            "strengths": "Clear questions",
            "areas_to_improve": "Longer answers",
            "missing_to_next_level": "Connect ideas",
            "practice_tips": "Ask follow-up questions",
        }
    )

    class Evaluator:
        def invoke(self, messages):
            captured["messages"] = messages
            return evaluation

    fetched = {
        "target_language": "Portuguese",
        "title": "Lost in Lisbon",
        "objectives": "Ask for directions",
        "current_level": "PRIVATE-STUDENT-LEVEL",
        "complexity": "PRIVATE-ADVENTURE-COMPLEXITY",
        "estimated_CEFR_level": "PRIVATE-OVERALL-ESTIMATE",
        "scenes": [
            {
                "title": "At the station",
                "goal": "Ask for directions",
                "estimated_CEFR_level": "PRIVATE-SCENE-ESTIMATE",
                "correction": "PRIVATE-CORRECTION",
                "messages": [
                    {
                        "student_message": "Onde fica a estação?",
                        "persona_message": "Fica perto daqui.",
                        "correction": "PRIVATE-TURN-CORRECTION",
                    }
                ],
            }
        ],
    }
    state = {
        "adventure_id": 4,
        "student_id": 9,
        "session_evaluation": {"estimated_CEFR_level": "A2"},
        "scene_info": {
            "level": "PRIVATE-SCENE-INFO-LEVEL",
            "complexity": "PRIVATE-SCENE-INFO-COMPLEXITY",
            "target_language": "Portuguese",
            "title": "Lost in Lisbon",
            "goal": "Find the hotel",
            "description": "Return safely.",
        },
        "goal_achieved": True,
        "adventure_completed": True,
    }

    with (
        patch.object(
            session_module,
            "current_user",
            SimpleNamespace(is_authenticated=True),
        ),
        patch.object(session_module, "fetch_sessions_data", return_value=(fetched, "")),
        patch.object(
            session_module,
            "llm",
            SimpleNamespace(
                with_structured_output=lambda *_args, **_kwargs: Evaluator()
            ),
        ),
        patch.object(
            session_module.dm,
            "store_adventure_evaluation",
            return_value=True,
        ),
    ):
        session_module.adventure_evaluator.__wrapped__(state)

    combined = "\n".join(message.content for message in captured["messages"])
    for private_value in (
        "PRIVATE-STUDENT-LEVEL",
        "PRIVATE-ADVENTURE-COMPLEXITY",
        "PRIVATE-OVERALL-ESTIMATE",
        "PRIVATE-SCENE-ESTIMATE",
        "PRIVATE-CORRECTION",
        "PRIVATE-TURN-CORRECTION",
        "PRIVATE-SCENE-INFO-LEVEL",
        "PRIVATE-SCENE-INFO-COMPLEXITY",
    ):
        assert private_value not in combined
    assert "Onde fica a estação?" in combined
    assert "Fica perto daqui." in combined


def test_student_level_validation_accepts_blank_or_cefr_and_rejects_other_values():
    app = Flask(__name__)
    app.config.update(SQLALCHEMY_DATABASE_URI="sqlite://", TESTING=True)
    db.init_app(app)

    with app.app_context():
        db.create_all()
        with pytest.raises(StudentStorageError, match="Current level"):
            StudentDataManager.add_student(
                {
                    "first_name": "Test",
                    "last_name": "Learner",
                    "email": "invalid-level@example.com",
                    "password_hash": "test-hash",
                    "target_language": "pt-PT",
                    "original_language": "English",
                    "current_level": "expert",
                }
            )

        student = Student(
            first_name="Test",
            last_name="Learner",
            email="valid-level@example.com",
            password_hash="test-hash",
            target_language="pt-PT",
            original_language="English",
            current_level="A2",
        )
        db.session.add(student)
        db.session.commit()

        updated, reason = StudentDataManager.update_student(
            student.student_id,
            {"current_level": "expert"},
        )

        assert updated is None
        assert "Current level" in reason
        assert db.session.get(Student, student.student_id).current_level == "A2"

        updated, reason = StudentDataManager.update_student(
            student.student_id,
            {"current_level": ""},
        )

        assert reason == "OK"
        assert updated[0].current_level == ""

        db.session.remove()
        db.drop_all()


def test_new_conversation_passes_profile_level_only_to_persona_prompt():
    from src.play import session as session_module

    app = Flask(__name__)
    app.config.update(SECRET_KEY="test-secret", TESTING=True)
    captured = {}

    class Graph:
        @staticmethod
        def get_state(_config):
            return SimpleNamespace(values={})

        @staticmethod
        def invoke(input_state, config=None):
            captured["input_state"] = input_state
            return {**input_state, "scene_completed": False}

    adventure_data = {
        "target_language": "Portuguese",
        "title": "Lost in Lisbon",
        "complexity": "complex",
        "description": "Find the station.",
        "current_level": "B1",
        "scenes": [
            {
                "scene_id": 3,
                "persona": {
                    "first_name": "Sofia",
                    "last_name": "Silva",
                    "role": "Café owner",
                    "gender": "female",
                    "description": "helpful",
                },
                "situation": "At a café",
                "goal": "Ask for directions",
                "steps": "Ask and answer one question.",
                "exit": "Directions were understood.",
                "ending": "The learner leaves.",
            }
        ],
    }

    with app.test_request_context("/"):
        with (
            patch.object(
                session_module,
                "current_user",
                SimpleNamespace(student_id=9),
            ),
            patch.object(
                session_module.dm,
                "get_full_student_adventure_data",
                return_value=(adventure_data, "Student adventure data retrieval successful"),
            ),
            patch.object(session_module, "graph", Graph()),
            patch.object(session_module, "build_config", return_value={}),
            patch.object(session_module.langfuse, "flush", return_value=None),
        ):
            result, reason = session_module.get_persona_reply.__wrapped__(
                adventure_id=4,
                scene_id=3,
                student_message="Olá",
                thread_id="thread-1",
            )

    assert reason == "OK"
    assert result["scene_completed"] is False
    system_prompt = captured["input_state"]["messages"][0].content
    assert "B1" in system_prompt
    assert "complex" not in system_prompt.lower()
    assert "current_level" not in captured["input_state"]["scene_info"]

from unittest.mock import patch

import pytest
from flask import Flask

from src.adventures.data_manager import AdventureDataManager
from src.models import Adventure, Student, Student_Adventure, db
from src.play.data_manager import SessionDataManager


@pytest.fixture
def completed_adventure():
    app = Flask(__name__)
    app.config.update(
        SQLALCHEMY_DATABASE_URI="sqlite://",
        TESTING=True,
    )
    db.init_app(app)

    with app.app_context():
        db.create_all()
        student = Student(
            first_name="Ada",
            last_name="Lovelace",
            email="ada@example.com",
            password_hash="test-hash",
        )
        adventure = Adventure(
            title="A Day in Lisbon",
            complexity="moderate",
            description="Practice Portuguese in everyday situations.",
            image_url="",
        )
        db.session.add_all([student, adventure])
        db.session.flush()
        registration = Student_Adventure(
            adventure_id=adventure.adventure_id,
            student_id=student.student_id,
            status_code="22",
            status="ongoing",
            total_scenes=2,
            completed_scenes=1,
        )
        db.session.add(registration)
        db.session.commit()

        yield adventure, student, registration

        db.session.remove()
        db.drop_all()


def evaluation_payload():
    return {
        "adventure_achievement": "Completed every role-play successfully.",
        "estimated_CEFR_level": "A2",
        "strengths": "Clear questions;Relevant vocabulary",
        "areas_to_improve": "Verb conjugation;Longer answers",
        "practice_tips": "Practice asking follow-up questions.",
        "missing_to_next_level": "Connect sentences with linking words.",
    }


def test_adventure_evaluation_round_trip_includes_all_model_fields(
    completed_adventure,
):
    adventure, student, _ = completed_adventure

    stored = AdventureDataManager.store_adventure_evaluation(
        {
            "adventure_id": adventure.adventure_id,
            "student_id": student.student_id,
            "adventure_completed": True,
        },
        evaluation_payload(),
    )

    assert stored is True
    registration = db.session.get(
        Student_Adventure,
        (adventure.adventure_id, student.student_id),
    )
    serialized = registration.serialize()
    assert serialized["practice_tips"] == "Practice asking follow-up questions."
    assert serialized["missing_to_next_level"] == (
        "Connect sentences with linking words."
    )


def test_storing_evaluation_does_not_add_unmapped_phrase_field(
    completed_adventure,
):
    adventure, student, registration = completed_adventure

    AdventureDataManager.store_adventure_evaluation(
        {
            "adventure_id": adventure.adventure_id,
            "student_id": student.student_id,
            "adventure_completed": True,
        },
        evaluation_payload(),
    )

    assert not hasattr(registration, "phrases_successfully_used")


def test_optional_evaluation_fields_are_stored_as_empty_strings(
    completed_adventure,
):
    adventure, student, _ = completed_adventure
    evaluation = evaluation_payload()
    evaluation.update(
        strengths=None,
        areas_to_improve=None,
        practice_tips=None,
        missing_to_next_level=None,
    )

    AdventureDataManager.store_adventure_evaluation(
        {
            "adventure_id": adventure.adventure_id,
            "student_id": student.student_id,
            "adventure_completed": True,
        },
        evaluation,
    )

    registration = db.session.get(
        Student_Adventure,
        (adventure.adventure_id, student.student_id),
    )
    assert registration.strengths == ""
    assert registration.areas_to_improve == ""
    assert registration.practice_tips == ""
    assert registration.missing_to_next_level == ""


def test_adventure_evaluation_response_nests_all_overall_feedback():
    student_adventure = {
        "adventure_id": 4,
        "student_id": 9,
        "current_scene_id": 2,
        "status_code": "22",
        "adventure_achievement": "Completed every role-play successfully.",
        "estimated_CEFR_level": "A2",
        "strengths": "Clear questions;Relevant vocabulary",
        "areas_to_improve": "Verb conjugation;Longer answers",
        "practice_tips": "Practice asking follow-up questions.",
        "missing_to_next_level": "Connect sentences with linking words.",
        "status": "completed",
        "progress_percent": 100.0,
        "total_scenes": 2,
        "completed_scenes": 2,
        "adventure_completed": True,
        "title": "A Day in Lisbon",
        "description": "Practice Portuguese in everyday situations.",
        "image_url": "",
        "scenes": [{"scene_id": 1}, {"scene_id": 2}],
    }

    with (
        patch.object(AdventureDataManager, "adventure_exists", return_value=True),
        patch.object(
            AdventureDataManager,
            "student_adventure_exists",
            return_value=True,
        ),
        patch.object(
            AdventureDataManager,
            "get_full_student_adventure_data",
            return_value=(student_adventure, "OK"),
        ),
        patch.object(
            SessionDataManager,
            "get_session_data",
            return_value=({"scenes": []}, "OK"),
        ),
    ):
        result, reason = SessionDataManager.get_full_student_adventure_sessions_data(
            adventure_id=4,
            student_id=9,
        )

    assert reason == "Ok"
    assert result["evaluation"] == {
        "summary": "Completed every role-play successfully.",
        "estimated_CEFR_level": "A2",
        "strengths": "Clear questions;Relevant vocabulary",
        "areas_to_improve": "Verb conjugation;Longer answers",
        "practice_tips": "Practice asking follow-up questions.",
        "missing_to_next_level": "Connect sentences with linking words.",
    }
    assert result["adventure"]["completed_at"] is None

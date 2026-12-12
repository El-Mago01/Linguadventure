import pytest
from flask import Flask

from src.adventures.data_manager import AdventureDataManager
from src.models import Adventure, Scene, Student, Student_Adventure, db
from src.support_functions import calculate_progress_percent


@pytest.fixture
def progress_data():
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
            target_language="Portuguese",
        )
        adventure = Adventure(
            title="Lisbon Journey",
            language="Portuguese",
            complexity="moderate",
            is_active=True,
        )
        db.session.add_all([student, adventure])
        db.session.flush()

        scenes = [
            Scene(
                adventure_id=adventure.adventure_id,
                scene_order_nr=order,
                title=f"Scene {order}",
            )
            for order in range(1, 4)
        ]
        db.session.add_all(scenes)
        db.session.flush()
        student_adventure = Student_Adventure(
            adventure_id=adventure.adventure_id,
            student_id=student.student_id,
            status_code="100",
            status="Not started",
            progress_percent=0.0,
            completed_scenes=0,
            total_scenes=3,
            current_scene_id=scenes[0].scene_id,
        )
        db.session.add(student_adventure)
        db.session.commit()

        yield student, adventure, scenes, student_adventure

        db.session.remove()
        db.drop_all()


def test_calculate_progress_percent_counts_completed_scenes():
    assert calculate_progress_percent("2100") == 25.0
    assert calculate_progress_percent("2222") == 100.0


def test_completing_scene_updates_intermediate_adventure_progress(progress_data):
    student, adventure, scenes, student_adventure = progress_data

    updated, reason = AdventureDataManager.complete_and_unlock_scene(
        adventure.adventure_id,
        scenes[0].scene_id,
        student.student_id,
    )

    assert updated is True, reason
    db.session.refresh(student_adventure)
    assert student_adventure.status_code == "210"
    assert student_adventure.progress_percent == pytest.approx(100 / 3)
    assert student_adventure.completed_scenes == 1
    assert student_adventure.status == "ongoing"
    assert student_adventure.current_scene_id == scenes[1].scene_id


def test_completing_final_scene_updates_completed_adventure_progress(progress_data):
    student, adventure, scenes, student_adventure = progress_data
    student_adventure.status_code = "220"
    student_adventure.status = "ongoing"
    student_adventure.progress_percent = 100 * 2 / 3
    student_adventure.completed_scenes = 2
    student_adventure.current_scene_id = scenes[2].scene_id
    db.session.commit()

    updated, reason = AdventureDataManager.complete_and_unlock_scene(
        adventure.adventure_id,
        scenes[2].scene_id,
        student.student_id,
    )

    assert updated is True, reason
    db.session.refresh(student_adventure)
    assert student_adventure.status_code == "222"
    assert student_adventure.progress_percent == 100.0
    assert student_adventure.completed_scenes == 3
    assert student_adventure.status == "completed"
    assert student_adventure.current_scene_id == scenes[2].scene_id


def test_retaking_completed_scene_does_not_reduce_adventure_progress(progress_data):
    student, adventure, scenes, student_adventure = progress_data
    student_adventure.status_code = "222"
    student_adventure.status = "completed"
    student_adventure.progress_percent = 100.0
    student_adventure.completed_scenes = 3
    student_adventure.current_scene_id = scenes[2].scene_id
    db.session.commit()

    updated, reason = AdventureDataManager.complete_and_unlock_scene(
        adventure.adventure_id,
        scenes[0].scene_id,
        student.student_id,
    )

    assert updated is True, reason
    db.session.refresh(student_adventure)
    assert student_adventure.status_code == "222"
    assert student_adventure.progress_percent == 100.0
    assert student_adventure.completed_scenes == 3
    assert student_adventure.status == "completed"
    assert student_adventure.current_scene_id == scenes[0].scene_id

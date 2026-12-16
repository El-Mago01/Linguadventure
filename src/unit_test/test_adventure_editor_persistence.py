import pytest
from flask import Flask
from sqlalchemy.exc import OperationalError
from unittest.mock import patch

from src.adventures.data_manager import AdventureDataManager
from src.models import Adventure, Persona, Scene, db


@pytest.fixture
def adventure_editor_data():
    app = Flask(__name__)
    app.config.update(
        SQLALCHEMY_DATABASE_URI="sqlite://",
        TESTING=True,
    )
    db.init_app(app)

    with app.app_context():
        db.create_all()
        personas = [
            Persona(
                first_name="Sofia",
                last_name="Silva",
                nationality="Portuguese",
                description="A café owner",
                gender="female",
                age=35,
                role="Café owner",
                image_url="",
            ),
            Persona(
                first_name="Miguel",
                last_name="Costa",
                nationality="Portuguese",
                description="A station employee",
                gender="male",
                age=42,
                role="Station employee",
                image_url="",
            ),
        ]
        db.session.add_all(personas)
        db.session.flush()

        adventure = Adventure(
            title="Old Lisbon Adventure",
            creator="admin@example.com",
            language="Portuguese",
            complexity="simple",
            minutes=10,
            setting="Lisbon",
            image_url="/static/images/adventures/existing.jpg",
            status="draft",
        )
        db.session.add(adventure)
        db.session.flush()
        scenes = [
            Scene(
                adventure_id=adventure.adventure_id,
                persona_id=personas[0].persona_id,
                scene_order_nr=1,
                title="Old café",
                steps="Ask for coffee.",
                intro="Old café intro",
                must_not="Old café restriction",
            ),
            Scene(
                adventure_id=adventure.adventure_id,
                persona_id=personas[0].persona_id,
                scene_order_nr=2,
                title="Old station",
                steps="Ask for a train.",
                intro="Old station intro",
                must_not="Old station restriction",
            ),
        ]
        db.session.add_all(scenes)
        db.session.commit()

        yield adventure, scenes, personas

        db.session.remove()
        db.drop_all()


def scene_payload(title, persona_id, **overrides):
    payload = {
        "title": title,
        "persona_id": persona_id,
        "steps": f"Steps for {title}",
        "situation": f"Situation for {title}",
        "goal": f"Goal for {title}",
        "location": "Lisbon",
        "intro": f"Intro for {title}",
        "vocabulary": "olá;obrigado",
        "grammar": "Present tense",
        "must": "Stay helpful",
        "must_not": f"Restriction for {title}",
        "exit": "Goal achieved",
        "ending": "Até logo",
    }
    payload.update(overrides)
    return payload


def test_create_adventure_saves_minutes_and_scene_must_not(adventure_editor_data):
    _, _, personas = adventure_editor_data
    payload = {
        "title": "New Lisbon Adventure",
        "language": "Portuguese",
        "complexity": "moderate",
        "minutes": 25,
        "setting": "Porto",
        "poster_visual_direction": "Warm cinematic travel photography",
        "scenes": [scene_payload("The market", personas[0].persona_id)],
    }

    created, reason, error_kind = AdventureDataManager.create_adventure(
# =======
#     created, reason = AdventureDataManager.create_adventure(
# >>>>>>> refs/remotes/origin/main
        payload,
        creator="admin@example.com",
    )

    assert created is not None, reason
# <<<<<<< HEAD
    assert error_kind is None
# =======
# >>>>>>> refs/remotes/origin/main
    db.session.refresh(created)
    stored_scene = db.session.execute(
        db.select(Scene).where(Scene.adventure_id == created.adventure_id)
    ).scalars().one()
    assert created.minutes == 25
    assert created.serialize()["poster_visual_direction"] == (
        "Warm cinematic travel photography"
    )
    assert stored_scene.must_not == "Restriction for The market"


def test_update_adventure_reconciles_all_adventure_and_scene_fields(
    adventure_editor_data,
):
    adventure, scenes, personas = adventure_editor_data
    retained_scene = scenes[1]
    removed_scene_id = scenes[0].scene_id
    payload = {
        "title": "Updated Lisbon Adventure",
        "language": "Portuguese",
        "complexity": "complex",
        "minutes": 30,
        "setting": "Porto",
        "scenes": [
            scene_payload(
                "Updated station",
                personas[1].persona_id,
                scene_id=retained_scene.scene_id,
                intro="The corrected station intro",
            ),
            scene_payload("New hotel", personas[0].persona_id),
        ],
    }

# <<<<<<< HEAD
    updated, reason, error_kind, update_kind = AdventureDataManager.update_adventure(
        adventure.adventure_id,
        payload,
    )

    assert updated is not None, reason
    assert error_kind is None
    assert update_kind == "updated"
# =======
#     updated = AdventureDataManager.update_adventure(adventure.adventure_id, payload)
#
#     assert updated is not None
# >>>>>>> refs/remotes/origin/main
    db.session.refresh(adventure)
    stored_scenes = db.session.execute(
        db.select(Scene)
        .where(Scene.adventure_id == adventure.adventure_id)
        .order_by(Scene.scene_order_nr)
    ).scalars().all()
    assert adventure.complexity == "complex"
    assert adventure.setting == "Porto"
    assert adventure.minutes == 30
    assert adventure.image_url == "/static/images/adventures/existing.jpg"
    assert len(stored_scenes) == 2
    assert db.session.get(Scene, removed_scene_id) is None
    assert stored_scenes[0].scene_id == retained_scene.scene_id
    assert stored_scenes[0].scene_order_nr == 1
    assert stored_scenes[0].intro == "The corrected station intro"
    assert stored_scenes[0].persona_id == personas[1].persona_id
    assert stored_scenes[0].must_not == "Restriction for Updated station"
    assert stored_scenes[1].scene_order_nr == 2
    assert stored_scenes[1].title == "New hotel"
    assert stored_scenes[1].scene_id is not None


def test_unchanged_published_adventure_does_not_create_a_draft_version(
    adventure_editor_data,
):
    adventure, scenes, _personas = adventure_editor_data
    adventure.status = "published"
    db.session.commit()
    payload = {
        "title": adventure.title,
        "creator": adventure.creator,
        "target_locale": adventure.target_locale,
        "authoring_locale": adventure.authoring_locale,
        "complexity": adventure.complexity,
        "minutes": str(adventure.minutes),
        "setting": adventure.setting,
        "description": adventure.description or "",
        "intro": adventure.intro or "",
        "objectives": adventure.objectives or "",
        "storyOutline": adventure.story_outline or "",
        "cliffhanger": adventure.cliff_hanger or "",
        "poster_visual_direction": adventure.poster_visual_direction or "",
        "scenes": [scene.serialize() for scene in scenes],
    }

    updated, reason, error_kind, update_kind = (
        AdventureDataManager.update_adventure(adventure.adventure_id, payload)
    )

    assert updated.adventure_id == adventure.adventure_id
    assert reason == "No changes to save"
    assert error_kind is None
    assert update_kind == "unchanged"
    assert db.session.scalar(
        db.select(db.func.count()).select_from(Adventure)
    ) == 1
    assert db.session.scalar(
        db.select(db.func.count()).select_from(Scene)
    ) == 2


def test_update_adventure_removes_poster_only_when_explicitly_requested(
    adventure_editor_data,
):
    adventure, scenes, personas = adventure_editor_data
    payload = {
        "image_url": None,
        "scenes": [
            scene_payload(
                scene.title,
                personas[0].persona_id,
                scene_id=scene.scene_id,
            )
            for scene in scenes
        ],
    }

# <<<<<<< HEAD
    updated, reason, error_kind, update_kind = AdventureDataManager.update_adventure(
        adventure.adventure_id,
        payload,
    )

    assert updated is not None, reason
    assert error_kind is None
    assert update_kind == "updated"
# =======
#     updated = AdventureDataManager.update_adventure(adventure.adventure_id, payload)
#
#     assert updated is not None
# >>>>>>> refs/remotes/origin/main
    db.session.refresh(adventure)
    assert adventure.image_url == ""


def test_failed_update_rolls_back_adventure_and_scene_changes(adventure_editor_data):
    adventure, scenes, personas = adventure_editor_data
    payload = {
        "complexity": "complex",
        "setting": "Coimbra",
        "scenes": [
            scene_payload(
                "Changed before failure",
                personas[1].persona_id,
                scene_id=scenes[0].scene_id,
            ),
            scene_payload("Invalid new scene", personas[0].persona_id, steps=""),
        ],
    }

# <<<<<<< HEAD
    updated, reason, error_kind, update_kind = AdventureDataManager.update_adventure(
        adventure.adventure_id,
        payload,
    )

    assert updated is None
    assert error_kind == "validation"
    assert update_kind is None
    assert reason == (
        "Please correct the following before saving: "
        "Scene 2: enter the conversation steps."
    )
# =======
#     updated = AdventureDataManager.update_adventure(adventure.adventure_id, payload)
#
#     assert updated is None
# >>>>>>> refs/remotes/origin/main
    db.session.expire_all()
    stored_adventure = db.session.get(Adventure, adventure.adventure_id)
    stored_scene = db.session.get(Scene, scenes[0].scene_id)
    assert stored_adventure.complexity == "simple"
    assert stored_adventure.setting == "Lisbon"
    assert stored_scene.title == "Old café"
    assert stored_scene.persona_id == personas[0].persona_id


def test_failed_create_does_not_leave_partial_adventure(adventure_editor_data):
    _, _, personas = adventure_editor_data
    adventure_count_before = db.session.scalar(
        db.select(db.func.count()).select_from(Adventure)
    )
    payload = {
        "title": "Invalid adventure",
        "scenes": [scene_payload("Invalid scene", personas[0].persona_id, steps="")],
    }

    created, _reason, error_kind = AdventureDataManager.create_adventure(
    # created, _ = AdventureDataManager.create_adventure(

        payload,
        creator="admin@example.com",
    )

    assert created is None
    assert error_kind == "validation"
    db.session.expire_all()
    adventure_count_after = db.session.scalar(
        db.select(db.func.count()).select_from(Adventure)
    )
    assert adventure_count_after == adventure_count_before


def test_database_failure_rolls_back_the_whole_adventure_update(
    adventure_editor_data,
):
    adventure, scenes, personas = adventure_editor_data
    payload = {
        "complexity": "complex",
        "setting": "Braga",
        "scenes": [
            scene_payload(
                "Changed café",
                personas[1].persona_id,
                scene_id=scenes[0].scene_id,
            ),
            scene_payload(
                "Changed station",
                personas[1].persona_id,
                scene_id=scenes[1].scene_id,
            ),
        ],
    }

    with patch.object(
        db.session,
        "commit",
        side_effect=OperationalError("COMMIT", {}, Exception("database failure")),
    ):

        updated, reason, error_kind, update_kind = AdventureDataManager.update_adventure(
            adventure.adventure_id,
            payload,
        )

    assert updated is None
    assert error_kind == "storage"
    assert update_kind is None
    assert reason == (
        "The adventure could not be saved because of a storage error. "
        "Try again. If it continues, contact support."
    )
    # updated = AdventureDataManager.update_adventure(adventure.adventure_id, payload)

    # assert updated is None

    db.session.expire_all()
    stored_adventure = db.session.get(Adventure, adventure.adventure_id)
    stored_scenes = db.session.execute(
        db.select(Scene)
        .where(Scene.adventure_id == adventure.adventure_id)
        .order_by(Scene.scene_order_nr)
    ).scalars().all()
    assert stored_adventure.complexity == "simple"
    assert stored_adventure.setting == "Lisbon"
    assert [scene.title for scene in stored_scenes] == ["Old café", "Old station"]

def test_update_reports_every_required_field_that_needs_attention(
    adventure_editor_data,
):
    adventure, _scenes, _personas = adventure_editor_data
    payload = {
        "title": "",
        "language": "",
        "complexity": "",
        "minutes": "0",
        "scenes": [{"title": "", "persona_id": "", "steps": ""}],
    }

    result = AdventureDataManager.update_adventure(
        adventure.adventure_id,
        payload,
    )

    assert result == (
        None,
        "Please correct the following before saving: "
        "Adventure title is required; Target language is required; "
        "Adventure complexity is required; Approximate minutes must be between 1 and 120; "
        "Scene 1: select a persona; Scene 1: enter a scene title; "
        "Scene 1: enter the conversation steps.",
        "validation",
        None,
    )


def test_update_reports_when_adventure_no_longer_exists(adventure_editor_data):
    _adventure, _scenes, personas = adventure_editor_data
    payload = {
        "title": "Updated adventure",
        "language": "Portuguese",
        "complexity": "moderate",
        "scenes": [scene_payload("Scene", personas[0].persona_id)],
    }

    result = AdventureDataManager.update_adventure(9999, payload)

    assert result == (
        None,
        "Adventure 9999 no longer exists. Return to Adventure Administration and reopen it.",
        "not_found",
        None,
    )


def test_update_reports_stale_scene_id(adventure_editor_data):
    adventure, _scenes, personas = adventure_editor_data
    payload = {
        "title": "Updated adventure",
        "language": "Portuguese",
        "complexity": "moderate",
        "scenes": [
            scene_payload(
                "Scene",
                personas[0].persona_id,
                scene_id=9999,
            )
        ],
    }

    result = AdventureDataManager.update_adventure(
        adventure.adventure_id,
        payload,
    )

    assert result == (
        None,
        "Scene 1 no longer belongs to this adventure. Reload the editor and apply your changes again.",
        "conflict",
        None,
    )


from uuid import UUID, uuid4

import pytest
from flask import Flask
from sqlalchemy.exc import IntegrityError

from src import models
from src.adventures.data_manager import AdventureDataManager, PersonaDataManager


@pytest.fixture
def locale_database():
    app = Flask(__name__)
    app.config.update(SQLALCHEMY_DATABASE_URI="sqlite://", TESTING=True)
    models.db.init_app(app)

    with app.app_context():
        models.db.create_all()
        yield
        models.db.session.remove()
        models.db.drop_all()


def test_localized_variants_persist_portable_identity_and_lineage(locale_database):
    assert hasattr(models, "AdventureFamily")
    assert hasattr(models, "PersonaFamily")

    adventure_family = models.AdventureFamily()
    persona_family = models.PersonaFamily()
    external_source_id = uuid4()
    persona = models.Persona(
        family=persona_family,
        content_id=uuid4(),
        source_content_id=external_source_id,
        slug="miguel-pereira",
        target_locale="pt-PT",
        version=1,
        status="draft",
        first_name="Miguel",
        last_name="Pereira",
        description="A helpful café owner",
        gender="male",
        age=42,
        role="Café owner",
    )
    adventure = models.Adventure(
        family=adventure_family,
        content_id=uuid4(),
        slug="lost-backpack",
        target_locale="pt-PT",
        authoring_locale="en-GB",
        version=1,
        status="review",
        title="Lost Backpack",
        complexity="moderate",
        minutes=15,
    )
    models.db.session.add_all([persona, adventure])
    models.db.session.commit()

    serialized = adventure.serialize()
    assert UUID(serialized["content_id"]) == adventure.content_id
    assert UUID(serialized["family_id"]) == adventure_family.family_id
    assert serialized["target_locale"] == "pt-PT"
    assert serialized["authoring_locale"] == "en-GB"
    assert serialized["version"] == 1
    assert serialized["status"] == "review"
    assert serialized["language"] == "Portuguese"
    assert serialized["is_active"] is False
    assert persona.source_content_id == external_source_id


def test_family_locale_and_version_identify_only_one_variant(locale_database):
    assert hasattr(models, "AdventureFamily")
    family = models.AdventureFamily()
    first = models.Adventure(
        family=family,
        slug="lost-backpack",
        target_locale="pt-PT",
        version=1,
        status="draft",
        title="First",
        complexity="simple",
        minutes=10,
    )
    duplicate = models.Adventure(
        family=family,
        slug="lost-backpack-copy",
        target_locale="pt-PT",
        version=1,
        status="draft",
        title="Duplicate",
        complexity="simple",
        minutes=10,
    )
    models.db.session.add_all([first, duplicate])

    with pytest.raises(IntegrityError):
        models.db.session.commit()


@pytest.mark.parametrize(
    ("field", "value"),
    [("target_locale", "pt-BR"), ("status", "active"), ("version", 0)],
)
def test_database_rejects_invalid_variant_metadata(locale_database, field, value):
    assert hasattr(models, "AdventureFamily")
    values = {
        "family": models.AdventureFamily(),
        "slug": "lost-backpack",
        "target_locale": "pt-PT",
        "version": 1,
        "status": "draft",
        "title": "Lost Backpack",
        "complexity": "simple",
        "minutes": 10,
    }
    values[field] = value
    models.db.session.add(models.Adventure(**values))

    with pytest.raises(IntegrityError):
        models.db.session.commit()


def test_scene_keys_and_order_are_unique_inside_an_adventure(locale_database):
    assert hasattr(models, "AdventureFamily")
    persona = models.Persona(
        first_name="Miguel",
        last_name="Pereira",
        description="Helpful",
        gender="male",
        age=42,
        role="Café owner",
        target_locale="pt-PT",
    )
    adventure = models.Adventure(
        family=models.AdventureFamily(),
        slug="lost-backpack",
        target_locale="pt-PT",
        version=1,
        status="draft",
        title="Lost Backpack",
        complexity="simple",
        minutes=10,
    )
    models.db.session.add_all([persona, adventure])
    models.db.session.flush()
    models.db.session.add_all(
        [
            models.Scene(
                adventure_id=adventure.adventure_id,
                persona_id=persona.persona_id,
                scene_key="cafe",
                scene_order_nr=1,
                title="Café",
                steps="Ask for help",
            ),
            models.Scene(
                adventure_id=adventure.adventure_id,
                persona_id=persona.persona_id,
                scene_key="cafe",
                scene_order_nr=2,
                title="Station",
                steps="Follow the clue",
            ),
        ]
    )

    with pytest.raises(IntegrityError):
        models.db.session.commit()


def test_legacy_adventure_payload_is_normalized_to_locale_persistence(
    locale_database,
):
    persona = models.Persona(
        first_name="Miguel",
        last_name="Pereira",
        description="Helpful",
        gender="male",
        age=42,
        role="Café owner",
    )
    models.db.session.add(persona)
    models.db.session.commit()

    created, reason, error_kind = AdventureDataManager.create_adventure(
        {
            "title": "Lost Backpack",
            "language": "Portuguese",
            "complexity": "simple",
            "minutes": 10,
            "scenes": [
                {
                    "title": "The Café",
                    "persona_id": persona.persona_id,
                    "steps": "Ask for help",
                    "language": "Questions and descriptions",
                }
            ],
        },
        creator="admin@example.com",
    )

    assert created is not None, reason
    assert error_kind is None
    assert created.target_locale == "pt-PT"
    assert created.authoring_locale == "en-GB"
    assert created.status == "draft"
    assert created.version == 1
    scene = models.db.session.scalar(
        models.db.select(models.Scene).where(
            models.Scene.adventure_id == created.adventure_id
        )
    )
    assert scene.scene_key == "scene-1-the-cafe"
    assert scene.learning_focus == "Questions and descriptions"


def test_updating_published_adventure_creates_new_draft_version(locale_database):
    persona = models.Persona(
        first_name="Miguel",
        last_name="Pereira",
        description="Helpful",
        gender="male",
        age=42,
        role="Café owner",
    )
    original = models.Adventure(
        title="Original title",
        target_locale="pt-PT",
        complexity="simple",
        minutes=10,
        status="published",
    )
    models.db.session.add_all([persona, original])
    models.db.session.flush()
    original_scene = models.Scene(
        adventure_id=original.adventure_id,
        persona_id=persona.persona_id,
        scene_key="cafe",
        scene_order_nr=1,
        title="Café",
        steps="Ask for help",
    )
    models.db.session.add(original_scene)
    models.db.session.commit()

    updated, reason, error_kind, update_kind = AdventureDataManager.update_adventure(
        original.adventure_id,
        {
            "title": "Revised title",
            "language": "Portuguese",
            "complexity": "moderate",
            "minutes": 15,
            "scenes": [
                {
                    "scene_id": original_scene.scene_id,
                    "title": "Revised café",
                    "persona_id": persona.persona_id,
                    "steps": "Ask again",
                }
            ],
        },
    )

    assert updated is not None, reason
    assert error_kind is None
    assert update_kind == "version_created"
    assert updated.adventure_id != original.adventure_id
    assert updated.content_id != original.content_id
    assert updated.family_id == original.family_id
    assert updated.version == 2
    assert updated.status == "draft"
    assert updated.title == "Revised title"
    assert models.db.session.get(models.Adventure, original.adventure_id).title == (
        "Original title"
    )
    revised_scene = models.db.session.scalar(
        models.db.select(models.Scene).where(
            models.Scene.adventure_id == updated.adventure_id
        )
    )
    assert revised_scene.scene_id != original_scene.scene_id
    assert revised_scene.title == "Revised café"


def test_updating_published_persona_creates_new_draft_version(locale_database):
    original = models.Persona(
        first_name="Miguel",
        last_name="Pereira",
        description="Helpful",
        gender="male",
        age=42,
        role="Café owner",
        status="published",
    )
    models.db.session.add(original)
    models.db.session.commit()

    updated = PersonaDataManager.update_persona(
        original.persona_id,
        {
            "first_name": "Miguel",
            "last_name": "Pereira",
            "description": "Helpful and patient",
            "gender": "male",
            "age": 43,
            "role": "Restaurant owner",
        },
    )

    assert updated is not None
    assert updated.persona_id != original.persona_id
    assert updated.content_id != original.content_id
    assert updated.family_id == original.family_id
    assert updated.version == 2
    assert updated.status == "draft"
    stored_original = models.db.session.get(models.Persona, original.persona_id)
    assert stored_original.role == "Café owner"
    assert stored_original.age == 42


def test_deleting_published_content_retires_it_instead(locale_database):
    persona = models.Persona(
        first_name="Miguel",
        last_name="Pereira",
        description="Helpful",
        gender="male",
        age=42,
        role="Café owner",
        status="published",
    )
    adventure = models.Adventure(
        title="Lost Backpack",
        complexity="simple",
        minutes=10,
        status="published",
    )
    models.db.session.add_all([persona, adventure])
    models.db.session.commit()

    retired_adventure = AdventureDataManager.delete_adventure(
        adventure.adventure_id
    )
    retired_persona = PersonaDataManager.delete_persona(persona.persona_id)

    assert retired_adventure.status == "retired"
    assert retired_persona.status == "retired"
    assert models.db.session.get(models.Adventure, adventure.adventure_id) is not None
    assert models.db.session.get(models.Persona, persona.persona_id) is not None


def test_referenced_draft_persona_cannot_be_deleted(locale_database):
    persona = models.Persona(
        first_name="Miguel",
        last_name="Pereira",
        description="Helpful",
        gender="male",
        age=42,
        role="Café owner",
    )
    adventure = models.Adventure(
        title="Lost Backpack",
        complexity="simple",
        minutes=10,
    )
    models.db.session.add_all([persona, adventure])
    models.db.session.flush()
    models.db.session.add(
        models.Scene(
            adventure_id=adventure.adventure_id,
            persona_id=persona.persona_id,
            scene_key="cafe",
            scene_order_nr=1,
            title="Café",
            steps="Ask for help",
        )
    )
    models.db.session.commit()

    assert PersonaDataManager.delete_persona(persona.persona_id) is None
    assert models.db.session.get(models.Persona, persona.persona_id) is not None


def test_legacy_activation_endpoint_enforces_review_before_publish(locale_database):
    adventure = models.Adventure(
        title="Lost Backpack",
        complexity="simple",
        minutes=10,
        status="draft",
    )
    models.db.session.add(adventure)
    models.db.session.commit()

    assert AdventureDataManager.act_deact_adventure(
        adventure.adventure_id, True
    ) is False
    assert adventure.status == "draft"
    adventure.status = "review"
    models.db.session.commit()
    assert AdventureDataManager.act_deact_adventure(
        adventure.adventure_id, True
    ) is True
    assert adventure.status == "published"
    assert AdventureDataManager.act_deact_adventure(
        adventure.adventure_id, False
    ) is True
    assert adventure.status == "retired"


def test_publishing_new_version_retires_only_the_previous_family_locale_edition(
    locale_database,
):
    family = models.AdventureFamily()
    published_v1 = models.Adventure(
        family=family,
        title="Published Portuguese v1",
        target_locale="pt-PT",
        version=1,
        status="published",
        complexity="simple",
        minutes=10,
    )
    draft_v2 = models.Adventure(
        family=family,
        title="Draft Portuguese v2",
        target_locale="pt-PT",
        version=2,
        status="review",
        complexity="simple",
        minutes=10,
    )
    published_italian = models.Adventure(
        family=family,
        title="Published Italian v1",
        target_locale="it-IT",
        version=1,
        status="published",
        complexity="simple",
        minutes=10,
    )
    unrelated_published = models.Adventure(
        title="Other Portuguese adventure",
        target_locale="pt-PT",
        version=1,
        status="published",
        complexity="simple",
        minutes=10,
    )
    models.db.session.add_all([
        published_v1,
        draft_v2,
        published_italian,
        unrelated_published,
    ])
    models.db.session.commit()

    assert AdventureDataManager.act_deact_adventure(
        draft_v2.adventure_id,
        True,
    ) is True

    assert draft_v2.status == "published"
    assert published_v1.status == "retired"
    assert published_italian.status == "published"
    assert unrelated_published.status == "published"


def test_publishing_replacement_moves_unstarted_reservation_to_new_edition(
    locale_database,
):
    family = models.AdventureFamily()
    persona = models.Persona(
        first_name="Juan",
        last_name="Santos",
        description="Helpful",
        gender="male",
        age=40,
        role="Guide",
        target_locale="fil-PH",
        status="published",
    )
    learner = models.Student(
        first_name="Test",
        last_name="Learner",
        email="edition-update@example.com",
        password_hash="test-hash",
        target_language="fil-PH",
        is_active=True,
    )
    published_v1 = models.Adventure(
        family=family,
        title="Batac v1",
        target_locale="fil-PH",
        version=1,
        status="published",
        complexity="simple",
        minutes=10,
    )
    draft_v2 = models.Adventure(
        family=family,
        title="Batac v2",
        target_locale="fil-PH",
        version=2,
        status="review",
        complexity="simple",
        minutes=10,
    )
    models.db.session.add_all([
        persona,
        learner,
        published_v1,
        draft_v2,
    ])
    models.db.session.flush()
    for adventure in (published_v1, draft_v2):
        models.db.session.add_all([
            models.Scene(
                adventure_id=adventure.adventure_id,
                persona_id=persona.persona_id,
                scene_order_nr=1,
                title="Welcome",
                steps="Greet the guide",
            ),
            models.Scene(
                adventure_id=adventure.adventure_id,
                persona_id=persona.persona_id,
                scene_order_nr=2,
                title="Market",
                steps="Buy fruit",
            ),
        ])
    models.db.session.add(
        models.Student_Adventure(
            student_id=learner.student_id,
            adventure_id=published_v1.adventure_id,
            status_code="10",
            status="Not started",
            progress_percent=0.0,
            total_scenes=2,
            completed_scenes=0,
            adventure_completed=False,
        )
    )
    models.db.session.commit()

    assert AdventureDataManager.act_deact_adventure(
        draft_v2.adventure_id,
        True,
    ) is True

    old_reservation = models.db.session.get(
        models.Student_Adventure,
        (published_v1.adventure_id, learner.student_id),
    )
    replacement = models.db.session.get(
        models.Student_Adventure,
        (draft_v2.adventure_id, learner.student_id),
    )
    assert old_reservation is None
    assert replacement is not None
    assert replacement.status_code == "10"
    assert replacement.status == "Not started"
    assert replacement.progress_percent == 0.0
    assert replacement.total_scenes == 2


def test_persona_update_without_locale_preserves_existing_locale(locale_database):
    persona = models.Persona(
        first_name="Giulia",
        last_name="Rossi",
        description="Helpful",
        gender="female",
        age=35,
        role="Barista",
        target_locale="it-IT",
    )
    models.db.session.add(persona)
    models.db.session.commit()

    updated = PersonaDataManager.update_persona(
        persona.persona_id,
        {
            "first_name": "Giulia",
            "last_name": "Rossi",
            "description": "Helpful and patient",
            "gender": "female",
            "age": 35,
            "role": "Barista",
        },
    )

    assert updated is not None
    assert updated.target_locale == "it-IT"


def test_adventure_with_learner_progress_cannot_be_deleted(locale_database):
    student = models.Student(
        first_name="Test",
        last_name="Learner",
        email="learner@example.com",
        password_hash="test-hash",
    )
    adventure = models.Adventure(
        title="Lost Backpack",
        complexity="simple",
        minutes=10,
    )
    models.db.session.add_all([student, adventure])
    models.db.session.flush()
    models.db.session.add(
        models.Student_Adventure(
            student_id=student.student_id,
            adventure_id=adventure.adventure_id,
        )
    )
    models.db.session.commit()

    assert AdventureDataManager.delete_adventure(adventure.adventure_id) is None
    assert models.db.session.get(models.Adventure, adventure.adventure_id) is not None

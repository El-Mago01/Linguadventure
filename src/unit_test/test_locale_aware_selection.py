from types import SimpleNamespace

import pytest
from flask import Flask

from src import models
from src.adventures.data_manager import AdventureDataManager, PersonaDataManager
from src.adventures import locale_registry
from src.authorization import scene_access_failure
from src.errors import StudentStorageError
from src.site_landing.data_manager import StudentDataManager


@pytest.fixture
def locale_selection_database():
    app = Flask(__name__)
    app.config.update(SQLALCHEMY_DATABASE_URI="sqlite://", TESTING=True)
    models.db.init_app(app)

    with app.app_context():
        models.db.create_all()
        yield app
        models.db.session.remove()
        models.db.drop_all()


def _persona(locale: str, *, status: str = "draft", name: str = "Persona"):
    return models.Persona(
        first_name=name,
        last_name="Example",
        description="Helpful",
        gender="other",
        age=35,
        role="Guide",
        target_locale=locale,
        status=status,
    )


def _adventure(
    locale: str,
    persona: models.Persona,
    *,
    status: str,
    title: str,
):
    adventure = models.Adventure(
        title=title,
        target_locale=locale,
        complexity="simple",
        minutes=10,
        status=status,
    )
    models.db.session.add(adventure)
    models.db.session.flush()
    models.db.session.add(
        models.Scene(
            adventure_id=adventure.adventure_id,
            persona_id=persona.persona_id,
            scene_order_nr=1,
            title=f"{title} scene",
            steps="Talk to the guide",
        )
    )
    return adventure


def _student(locale: str = "pt-PT"):
    return models.Student(
        first_name="Test",
        last_name="Learner",
        email=f"learner-{locale}@example.com",
        password_hash="test-hash",
        target_language=locale,
        original_language="en-GB",
        is_active=True,
    )


def test_content_locale_catalog_exposes_canonical_codes_and_labels():
    options_factory = getattr(locale_registry, "content_locale_options", lambda: [])
    options = options_factory()

    assert {option["code"] for option in options} == {
        "de-DE",
        "en-GB",
        "es-ES",
        "fil-PH",
        "it-IT",
        "nl-NL",
        "pl-PL",
        "pt-PT",
    }
    assert {"code": "pt-PT", "label": "Portuguese (Portugal)"} in options
    assert {"code": "fil-PH", "label": "Filipino (Philippines)"} in options


def test_filipino_target_language_uses_the_canonical_philippines_locale(
    locale_selection_database,
):
    created = StudentDataManager.add_student(
        {
            "first_name": "Test",
            "last_name": "Learner",
            "email": "filipino@example.com",
            "password_hash": "test-hash",
            "target_language": "Filipino",
            "original_language": "English",
        }
    )

    assert created.target_language == "fil-PH"
    assert StudentDataManager.get_student_target_locale(created.student_id) == (
        "fil-PH",
        "OK",
    )


def test_locale_columns_can_store_the_filipino_locale():
    assert models.Adventure.target_locale.type.length >= len("fil-PH")
    assert models.Adventure.authoring_locale.type.length >= len("fil-PH")
    assert models.Persona.target_locale.type.length >= len("fil-PH")


def test_student_target_language_is_stored_and_read_as_a_canonical_locale(
    locale_selection_database,
):
    created = StudentDataManager.add_student(
        {
            "first_name": "Test",
            "last_name": "Learner",
            "email": "canonical@example.com",
            "password_hash": "test-hash",
            "target_language": "Portuguese",
            "original_language": "English",
        }
    )

    assert created.target_language == "pt-PT"
    assert created.original_language == "English"
    assert StudentDataManager.get_student_target_locale(created.student_id) == (
        "pt-PT",
        "OK",
    )

    updated, reason = StudentDataManager.update_student(
        created.student_id,
        {"target_language": "Italian"},
    )

    assert reason == "OK"
    assert updated[0].target_language == "it-IT"


def test_student_rejects_an_unsupported_target_locale(locale_selection_database):
    with pytest.raises(StudentStorageError, match="Unsupported target language"):
        StudentDataManager.add_student(
            {
                "first_name": "Test",
                "last_name": "Learner",
                "email": "unsupported@example.com",
                "password_hash": "test-hash",
                "target_language": "Klingon",
                "original_language": "English",
            }
        )


def test_admin_and_learner_adventure_lists_apply_different_locale_rules(
    locale_selection_database,
):
    portuguese_persona = _persona("pt-PT", status="published", name="Miguel")
    italian_persona = _persona("it-IT", status="published", name="Giulia")
    models.db.session.add_all([portuguese_persona, italian_persona])
    models.db.session.flush()
    published_pt = _adventure(
        "pt-PT", portuguese_persona, status="published", title="Published PT"
    )
    _adventure("pt-PT", portuguese_persona, status="draft", title="Draft PT")
    _adventure("it-IT", italian_persona, status="published", title="Published IT")
    models.db.session.commit()

    list_admin = getattr(
        AdventureDataManager, "list_admin_adventures", lambda _locale: []
    )
    list_published = getattr(
        AdventureDataManager, "list_published_adventures", lambda _locale: []
    )
    admin_titles = {
        item["title"]
        for item in list_admin("pt-PT")
    }
    learner_titles = {
        item["title"]
        for item in list_published("Portuguese")
    }

    assert admin_titles == {"Published PT", "Draft PT"}
    assert learner_titles == {"Published PT"}
    assert published_pt.adventure_id in {
        item["adventure_id"]
        for item in list_published("pt-PT")
    }


def test_continue_uses_current_locale_keeps_progress_and_all_history_is_preserved(
    locale_selection_database,
):
    portuguese_persona = _persona("pt-PT", status="published", name="Miguel")
    italian_persona = _persona("it-IT", status="published", name="Giulia")
    learner = _student("pt-PT")
    models.db.session.add_all([portuguese_persona, italian_persona, learner])
    models.db.session.flush()
    retired_pt = _adventure(
        "pt-PT", portuguese_persona, status="retired", title="Retired PT"
    )
    published_pt_v2 = models.Adventure(
        family=retired_pt.family,
        title="Published PT v2",
        target_locale="pt-PT",
        version=2,
        status="published",
        complexity="simple",
        minutes=10,
    )
    models.db.session.add(published_pt_v2)
    models.db.session.flush()
    models.db.session.add(
        models.Scene(
            adventure_id=published_pt_v2.adventure_id,
            persona_id=portuguese_persona.persona_id,
            scene_order_nr=1,
            title="Published PT v2 scene",
            steps="Talk to the guide",
        )
    )
    published_it = _adventure(
        "it-IT", italian_persona, status="published", title="Published IT"
    )
    models.db.session.flush()
    models.db.session.add_all(
        [
            models.Student_Adventure(
                student_id=learner.student_id,
                adventure_id=retired_pt.adventure_id,
                status_code="10",
                status="In progress",
                progress_percent=50,
                total_scenes=2,
                completed_scenes=1,
            ),
            models.Student_Adventure(
                student_id=learner.student_id,
                adventure_id=published_it.adventure_id,
                status_code="1",
                status="Not started",
                progress_percent=0,
                total_scenes=1,
                completed_scenes=0,
            ),
        ]
    )
    models.db.session.commit()

    current_locale = AdventureDataManager.get_all_adventures_for_student(
        learner.student_id
    )
    all_history, reason = AdventureDataManager.get_all_student_adventures(
        learner.student_id
    )

    assert [item["title"] for item in current_locale] == ["Retired PT"]
    assert current_locale[0]["status"] == "In progress"
    assert current_locale[0]["content_status"] == "retired"
    assert current_locale[0]["progress_percent"] == 50
    assert reason == "OK"
    assert {item["title"] for item in all_history} == {
        "Retired PT",
        "Published IT",
    }


def test_continue_replaces_unstarted_retired_reservation_with_published_edition(
    locale_selection_database,
):
    persona = _persona("fil-PH", status="published", name="Juan")
    learner = _student("fil-PH")
    models.db.session.add_all([persona, learner])
    models.db.session.flush()
    retired_v1 = _adventure(
        "fil-PH", persona, status="retired", title="Batac v1"
    )
    published_v2 = models.Adventure(
        family=retired_v1.family,
        title="Batac v2",
        target_locale="fil-PH",
        version=2,
        status="published",
        complexity="simple",
        minutes=10,
    )
    models.db.session.add(published_v2)
    models.db.session.flush()
    models.db.session.add(
        models.Scene(
            adventure_id=published_v2.adventure_id,
            persona_id=persona.persona_id,
            scene_order_nr=1,
            title="Batac v2 scene",
            steps="Talk to the guide",
        )
    )
    models.db.session.add(
        models.Student_Adventure(
            student_id=learner.student_id,
            adventure_id=retired_v1.adventure_id,
            status_code="1",
            status="Not started",
            progress_percent=0.0,
            total_scenes=1,
            completed_scenes=0,
            adventure_completed=False,
        )
    )
    models.db.session.commit()

    current_locale = AdventureDataManager.get_all_adventures_for_student(
        learner.student_id
    )

    assert [item["adventure_id"] for item in current_locale] == [
        published_v2.adventure_id
    ]
    assert current_locale[0]["content_status"] == "published"
    assert models.db.session.get(
        models.Student_Adventure,
        (retired_v1.adventure_id, learner.student_id),
    ) is None
    assert models.db.session.get(
        models.Student_Adventure,
        (published_v2.adventure_id, learner.student_id),
    ) is not None


def test_full_learner_adventure_keeps_progress_and_content_status_separate(
    locale_selection_database,
):
    persona = _persona("pt-PT", status="published", name="Miguel")
    learner = _student("pt-PT")
    models.db.session.add_all([persona, learner])
    models.db.session.flush()
    adventure = _adventure(
        "pt-PT", persona, status="retired", title="Retired story"
    )
    models.db.session.flush()
    models.db.session.add(
        models.Student_Adventure(
            student_id=learner.student_id,
            adventure_id=adventure.adventure_id,
            status_code="1",
            status="In progress",
            total_scenes=1,
        )
    )
    models.db.session.commit()

    result, reason = AdventureDataManager.get_full_student_adventure_data(
        adventure.adventure_id,
        learner.student_id,
    )

    assert reason == "Student adventure data retrieval successful"
    assert result["status"] == "In progress"
    assert result["content_status"] == "retired"


def test_persona_catalog_is_locale_scoped_and_excludes_retired_variants(
    locale_selection_database,
):
    models.db.session.add_all(
        [
            _persona("pt-PT", status="draft", name="Miguel"),
            _persona("pt-PT", status="retired", name="Old Miguel"),
            _persona("it-IT", status="published", name="Giulia"),
        ]
    )
    models.db.session.commit()

    list_personas = getattr(
        PersonaDataManager, "list_personas_for_locale", lambda _locale: []
    )
    personas = list_personas("Portuguese")

    assert [persona.first_name for persona in personas] == ["Miguel"]


def test_adventure_validation_rejects_persona_from_another_locale(
    locale_selection_database,
):
    italian_persona = _persona("it-IT", name="Giulia")
    models.db.session.add(italian_persona)
    models.db.session.commit()

    valid, reason = AdventureDataManager.validate_adventure_payload(
        {
            "title": "Lost Backpack",
            "target_locale": "pt-PT",
            "complexity": "simple",
            "scenes": [
                {
                    "title": "Café",
                    "persona_id": italian_persona.persona_id,
                    "steps": "Ask for help",
                }
            ],
        },
        require_overview_fields=True,
    )

    assert valid is False
    assert "same target language" in reason


def test_reservation_requires_a_published_adventure_in_the_current_locale(
    locale_selection_database,
):
    italian_persona = _persona("it-IT", status="published", name="Giulia")
    learner = _student("pt-PT")
    models.db.session.add_all([italian_persona, learner])
    models.db.session.flush()
    italian_adventure = _adventure(
        "it-IT", italian_persona, status="published", title="Italian story"
    )
    models.db.session.commit()

    reserved, reason = AdventureDataManager.reserve_adventure(
        italian_adventure.adventure_id,
        learner.student_id,
    )

    assert reserved is None
    assert "does not match" in reason


def test_reservation_accepts_canonical_current_locale(locale_selection_database):
    persona = _persona("pt-PT", status="published", name="Miguel")
    learner = _student("pt-PT")
    models.db.session.add_all([persona, learner])
    models.db.session.flush()
    adventure = _adventure(
        "pt-PT", persona, status="published", title="Portuguese story"
    )
    models.db.session.commit()

    reserved, reason = AdventureDataManager.reserve_adventure(
        adventure.adventure_id,
        learner.student_id,
    )

    assert reserved is not None, reason
    assert reserved[0]["adventure_id"] == adventure.adventure_id


def test_reservation_rejects_draft_in_current_locale(locale_selection_database):
    persona = _persona("pt-PT", name="Miguel")
    learner = _student("pt-PT")
    models.db.session.add_all([persona, learner])
    models.db.session.flush()
    adventure = _adventure(
        "pt-PT", persona, status="draft", title="Unpublished story"
    )
    models.db.session.commit()

    reserved, reason = AdventureDataManager.reserve_adventure(
        adventure.adventure_id,
        learner.student_id,
    )

    assert reserved is None
    assert reason == "Adventure is not published"


def test_existing_reservation_can_continue_after_edition_is_retired(
    locale_selection_database,
):
    persona = _persona("pt-PT", status="published", name="Miguel")
    learner = _student("pt-PT")
    models.db.session.add_all([persona, learner])
    models.db.session.flush()
    adventure = _adventure(
        "pt-PT", persona, status="retired", title="Retired story"
    )
    models.db.session.flush()
    models.db.session.add(
        models.Student_Adventure(
            student_id=learner.student_id,
            adventure_id=adventure.adventure_id,
            status_code="1",
            status="In progress",
            total_scenes=1,
        )
    )
    models.db.session.commit()

    reserved, reason = AdventureDataManager.reserve_adventure(
        adventure.adventure_id,
        learner.student_id,
    )

    assert reserved is not None, reason
    assert reserved[0]["adventure_id"] == adventure.adventure_id
    assert reason == "Student has already reserved this adventure"


def test_reserved_retired_adventure_scene_remains_playable(
    locale_selection_database,
):
    persona = _persona("pt-PT", status="published", name="Miguel")
    learner = _student("pt-PT")
    models.db.session.add_all([persona, learner])
    models.db.session.flush()
    adventure = _adventure(
        "pt-PT", persona, status="retired", title="Started story"
    )
    models.db.session.flush()
    scene = models.db.session.execute(
        models.db.select(models.Scene).where(
            models.Scene.adventure_id == adventure.adventure_id
        )
    ).scalar_one()
    models.db.session.add(
        models.Student_Adventure(
            student_id=learner.student_id,
            adventure_id=adventure.adventure_id,
            status_code="1",
            status="In progress",
            total_scenes=1,
        )
    )
    models.db.session.commit()

    assert AdventureDataManager.scene_is_unlocked(
        adventure.adventure_id,
        learner.student_id,
        scene.scene_id,
    ) is True


def test_direct_scene_access_is_hidden_when_adventure_locale_is_not_current():
    app = Flask(__name__)
    learner = SimpleNamespace(student_id=7)

    class FakeDataManager:
        @staticmethod
        def adventure_access_for_student(
            adventure_id,
            student_id,
            *,
            require_reservation,
        ):
            return False, "Adventure target locale does not match learner locale"

        @staticmethod
        def student_adventure_exists(adventure_id, student_id):
            return True

        @staticmethod
        def scene_exists(adventure_id, scene_id):
            return True

        @staticmethod
        def scene_is_unlocked(adventure_id, student_id, scene_id):
            return True

    with app.app_context():
        failure = scene_access_failure(
            FakeDataManager,
            learner,
            3,
            4,
            api=True,
        )

    assert failure is not None
    assert failure[1] == 404
    assert failure[0].get_json() == {"message": "Scene not found"}


def test_adventure_access_requires_current_locale_and_exact_reservation(
    locale_selection_database,
):
    persona = _persona("pt-PT", status="published", name="Miguel")
    learner = _student("pt-PT")
    models.db.session.add_all([persona, learner])
    models.db.session.flush()
    adventure = _adventure(
        "pt-PT", persona, status="retired", title="Started story"
    )
    models.db.session.flush()
    models.db.session.add(
        models.Student_Adventure(
            student_id=learner.student_id,
            adventure_id=adventure.adventure_id,
            status_code="1",
        )
    )
    models.db.session.commit()
    access_check = getattr(
        AdventureDataManager,
        "adventure_access_for_student",
        lambda *_args, **_kwargs: (False, "Not implemented"),
    )

    allowed, reason = access_check(
        adventure.adventure_id,
        learner.student_id,
        require_reservation=True,
    )

    assert allowed is True, reason

    learner.target_language = "it-IT"
    models.db.session.commit()
    allowed, reason = access_check(
        adventure.adventure_id,
        learner.student_id,
        require_reservation=True,
    )

    assert allowed is False
    assert "locale" in reason


def test_creating_persona_requires_an_explicit_target_locale(
    locale_selection_database,
):
    created, reason = PersonaDataManager.create_persona(
        {
            "first_name": "Miguel",
            "last_name": "Pereira",
            "description": "Helpful",
            "gender": "male",
            "age": 42,
            "role": "Café owner",
        }
    )

    assert created is None
    assert reason == "target locale is required"


def test_existing_persona_locale_cannot_be_changed(locale_selection_database):
    persona = _persona("pt-PT", name="Miguel")
    models.db.session.add(persona)
    models.db.session.commit()

    updated = PersonaDataManager.update_persona(
        persona.persona_id,
        {
            "target_locale": "it-IT",
            "first_name": "Miguel",
            "last_name": "Pereira",
            "description": "Helpful",
            "gender": "male",
            "age": 42,
            "role": "Café owner",
        },
    )

    assert updated is None
    assert models.db.session.get(models.Persona, persona.persona_id).target_locale == (
        "pt-PT"
    )


def test_existing_adventure_locale_cannot_be_changed(locale_selection_database):
    portuguese_persona = _persona("pt-PT", name="Miguel")
    italian_persona = _persona("it-IT", name="Giulia")
    models.db.session.add_all([portuguese_persona, italian_persona])
    models.db.session.flush()
    adventure = _adventure(
        "pt-PT", portuguese_persona, status="draft", title="Lost Backpack"
    )
    models.db.session.commit()

    updated, reason, error_kind, update_kind = AdventureDataManager.update_adventure(
        adventure.adventure_id,
        {
            "title": "Lost Backpack",
            "target_locale": "it-IT",
            "complexity": "simple",
            "scenes": [
                {
                    "title": "Café",
                    "persona_id": italian_persona.persona_id,
                    "steps": "Ask for help",
                }
            ],
        },
    )

    assert updated is None
    assert error_kind == "validation"
    assert update_kind is None
    assert reason == "The target locale of an existing adventure cannot be changed."

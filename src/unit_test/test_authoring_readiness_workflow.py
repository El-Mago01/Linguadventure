from pathlib import Path

import pytest
from flask import Flask
from werkzeug.security import generate_password_hash

from src.admin import routes as admin_routes
from src.models import Adventure, Persona, Scene, Student, db, login_manager


PROJECT_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def readiness_app():
    app = Flask(__name__, template_folder=str(PROJECT_ROOT / "templates"))
    app.config.update(
        SECRET_KEY="test-secret",
        SQLALCHEMY_DATABASE_URI="sqlite://",
        TESTING=True,
        SESSION_PROTECTION=None,
    )
    db.init_app(app)
    login_manager.init_app(app)
    app.register_blueprint(admin_routes.admin)

    with app.app_context():
        db.create_all()
        admin = Student(
            first_name="App",
            last_name="Admin",
            email="admin@example.com",
            password_hash=generate_password_hash("admin-password"),
            is_admin=True,
            is_active=True,
        )
        persona = Persona(
            first_name="Ines",
            last_name="Costa",
            nationality="Portuguese",
            description="A helpful shopkeeper",
            gender="female",
            age=36,
            role="Shopkeeper",
            portrait_description="A friendly shopkeeper behind the counter.",
            image_url="/static/images/personas/ines.jpg",
            target_locale="pt-PT",
        )
        adventure = Adventure(
            title="The Lost Parcel",
            creator="admin@example.com",
            target_locale="pt-PT",
            authoring_locale="en-GB",
            status="draft",
            complexity="moderate",
            minutes=15,
            setting="Lisbon",
            description="Find a parcel delivered to the wrong address.",
            intro="A neighbour asks the learner for help.",
            objectives="Ask for directions and describe a parcel.",
            story_outline="Visit the shop and return the parcel.",
            cliff_hanger="The parcel is returned to its owner.",
            poster_visual_direction="A warm Lisbon street.",
            image_url="/static/images/adventures/parcel.jpg",
        )
        db.session.add_all([admin, persona, adventure])
        db.session.flush()
        db.session.add(Scene(
            adventure_id=adventure.adventure_id,
            persona_id=persona.persona_id,
            scene_key="parcel-shop",
            scene_order_nr=1,
            title="At the parcel shop",
            situation="The learner asks whether the parcel was left here.",
            goal="Find the parcel.",
            steps="Greet the shopkeeper and describe the parcel.",
            location="A parcel shop in Lisbon",
            intro="The learner enters the parcel shop.",
            learning_focus="Questions and descriptions",
            vocabulary="parcel; address; neighbour",
            grammar="Polite questions",
            must="Confirm that the parcel is at the shop.",
            must_not="Do not ask the learner to pay.",
            exit="The parcel is identified.",
            ending="Ines hands the learner the parcel and says goodbye.",
        ))
        db.session.commit()
        ids = {
            "admin": admin.student_id,
            "adventure": adventure.adventure_id,
        }

    yield app, ids

    with app.app_context():
        db.session.remove()
        db.drop_all()


def _log_in(client, student_id):
    with client.session_transaction() as session:
        session["_user_id"] = str(student_id)
        session["_fresh"] = True


def _readiness(client, adventure_id):
    response = client.get(f"/api/adventures/{adventure_id}/readiness")
    assert response.status_code == 200, response.get_data(as_text=True)
    return response.get_json()


def _acceptances(report):
    return {
        check["code"]: f"Administrator reviewed {check['title'].lower()}."
        for check in report["checks"]
        if check["status"] == "warning"
    }


def test_admin_can_inspect_and_submit_a_current_ready_draft(readiness_app):
    from src.models import AdventureReadinessReview

    app, ids = readiness_app
    with app.test_client() as client:
        _log_in(client, ids["admin"])
        report = _readiness(client, ids["adventure"])
        response = client.post(
            f"/api/adventures/{ids['adventure']}/submit-review",
            json={
                "content_fingerprint": report["content_fingerprint"],
                "warning_acceptances": _acceptances(report),
            },
        )

    assert response.status_code == 200
    assert response.get_json()["status"] == "review"
    with app.app_context():
        adventure = db.session.get(Adventure, ids["adventure"])
        evidence = db.session.execute(
            db.select(AdventureReadinessReview)
        ).scalar_one()
        assert adventure.status == "review"
        assert evidence.adventure_id == adventure.adventure_id
        assert evidence.content_fingerprint == report["content_fingerprint"]
        assert evidence.warning_acceptances_json == _acceptances(report)
        assert evidence.administrator_id == ids["admin"]


def test_submission_rejects_stale_report_and_missing_warning_reason(readiness_app):
    app, ids = readiness_app
    with app.test_client() as client:
        _log_in(client, ids["admin"])
        report = _readiness(client, ids["adventure"])
        missing_reason = client.post(
            f"/api/adventures/{ids['adventure']}/submit-review",
            json={
                "content_fingerprint": report["content_fingerprint"],
                "warning_acceptances": {},
            },
        )
        stale = client.post(
            f"/api/adventures/{ids['adventure']}/submit-review",
            json={
                "content_fingerprint": "0" * 64,
                "warning_acceptances": _acceptances(report),
            },
        )

    assert missing_reason.status_code == 400
    assert "written acceptance" in missing_reason.get_json()["message"]
    assert stale.status_code == 409
    assert "changed" in stale.get_json()["message"]
    with app.app_context():
        assert db.session.get(Adventure, ids["adventure"]).status == "draft"


def test_blocking_readiness_errors_prevent_submission(readiness_app):
    app, ids = readiness_app
    with app.app_context():
        adventure = db.session.get(Adventure, ids["adventure"])
        adventure.description = ""
        db.session.commit()

    with app.test_client() as client:
        _log_in(client, ids["admin"])
        report = _readiness(client, ids["adventure"])
        response = client.post(
            f"/api/adventures/{ids['adventure']}/submit-review",
            json={
                "content_fingerprint": report["content_fingerprint"],
                "warning_acceptances": _acceptances(report),
            },
        )

    assert report["ready_for_review"] is False
    assert response.status_code == 409
    assert "blocking" in response.get_json()["message"].lower()


def test_editing_review_content_returns_the_adventure_to_draft(readiness_app):
    from src.adventures.data_manager import AdventureDataManager

    app, ids = readiness_app
    with app.app_context():
        adventure = db.session.get(Adventure, ids["adventure"])
        adventure.status = "review"
        db.session.commit()
        payload = AdventureDataManager.get_adventure(ids["adventure"])
        payload["description"] = "A clearer description of the parcel problem."
        payload.pop("image_url", None)

        updated, _, error_kind, update_kind = AdventureDataManager.update_adventure(
            ids["adventure"], payload
        )

        assert error_kind is None
        assert update_kind == "updated"
        assert updated.status == "draft"


def test_only_review_adventures_can_be_published(readiness_app):
    from src.adventures.data_manager import AdventureDataManager

    app, ids = readiness_app
    with app.app_context():
        adventure = db.session.get(Adventure, ids["adventure"])

        assert AdventureDataManager.act_deact_adventure(
            adventure.adventure_id, True
        ) is False
        assert adventure.status == "draft"

        adventure.status = "review"
        db.session.commit()
        assert AdventureDataManager.act_deact_adventure(
            adventure.adventure_id, True
        ) is True
        assert adventure.status == "published"


def test_new_adventure_cannot_bypass_review_with_legacy_active_flag(
    readiness_app,
):
    from src.adventures.data_manager import AdventureDataManager

    app, _ids = readiness_app
    with app.app_context():
        persona = db.session.execute(db.select(Persona)).scalar_one()
        created, message, error_kind = AdventureDataManager.create_adventure(
            {
                "title": "A New Draft",
                "target_locale": "pt-PT",
                "complexity": "simple",
                "minutes": 10,
                "is_active": True,
                "status": "published",
                "scenes": [{
                    "persona_id": persona.persona_id,
                    "title": "Welcome",
                    "steps": "Greet the learner.",
                }],
            },
            creator="admin@example.com",
        )

        assert created is not None, message
        assert error_kind is None
        assert created.status == "draft"


def test_deleting_the_submitting_admin_keeps_readiness_evidence(readiness_app):
    from src.adventures.data_manager import AdventureDataManager
    from src.models import AdventureReadinessReview
    from src.site_landing.data_manager import StudentDataManager

    app, ids = readiness_app
    with app.app_context():
        report = AdventureDataManager.get_authoring_readiness(ids["adventure"])
        acceptances = {
            item.code: "Reviewed by the content administrator."
            for item in report.warnings
        }
        submitted, _, _, error_kind = (
            AdventureDataManager.submit_adventure_for_review(
                ids["adventure"],
                content_fingerprint=report.content_fingerprint,
                warning_acceptances=acceptances,
                administrator_id=ids["admin"],
            )
        )
        assert submitted is not None
        assert error_kind is None

        deleted, _message = StudentDataManager.delete_student(ids["admin"])

        assert deleted is not None
        evidence = db.session.execute(
            db.select(AdventureReadinessReview)
        ).scalar_one()
        assert evidence.administrator_id is None

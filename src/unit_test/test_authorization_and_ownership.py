import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from flask import Flask
from werkzeug.security import generate_password_hash

from src.admin import routes as admin_routes
from src.adventures import adventures
from src.models import Student, db, login_manager
from src.play import routes as play_routes
from src.wrapup import wrapup


PROJECT_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def admin_app():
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
        learner = Student(
            first_name="Regular",
            last_name="Learner",
            email="learner@example.com",
            password_hash=generate_password_hash("learner-password"),
            is_admin=False,
            is_active=True,
        )
        administrator = Student(
            first_name="App",
            last_name="Admin",
            email="admin@example.com",
            password_hash=generate_password_hash("admin-password"),
            is_admin=True,
            is_active=True,
        )
        inactive_admin = Student(
            first_name="Inactive",
            last_name="Admin",
            email="inactive-admin@example.com",
            password_hash=generate_password_hash("inactive-password"),
            is_admin=True,
            is_active=False,
        )
        db.session.add_all([learner, administrator, inactive_admin])
        db.session.commit()
        ids = {
            "learner": learner.student_id,
            "admin": administrator.student_id,
            "inactive_admin": inactive_admin.student_id,
        }

    yield app, ids

    with app.app_context():
        db.session.remove()
        db.drop_all()


def _log_in(client, student_id):
    with client.session_transaction() as flask_session:
        flask_session["_user_id"] = str(student_id)
        flask_session["_fresh"] = True


def test_admin_api_has_consistent_role_responses(admin_app, monkeypatch):
    app, ids = admin_app
    monkeypatch.setattr(admin_routes.dm, "get_all_adventures", lambda: [])

    with app.test_client() as client:
        anonymous = client.get("/api/adventures")
    with app.test_client() as client:
        _log_in(client, ids["learner"])
        learner = client.get("/api/adventures")
    with app.test_client() as client:
        _log_in(client, ids["inactive_admin"])
        inactive = client.get("/api/adventures")
    with app.test_client() as client:
        _log_in(client, ids["admin"])
        administrator = client.get("/api/adventures")

    assert anonymous.status_code == 401
    assert anonymous.get_json() == {"message": "Authentication required"}
    assert learner.status_code == 403
    assert learner.get_json() == {"message": "Administrator access required"}
    assert inactive.status_code == 403
    assert inactive.get_json() == {"message": "Account is inactive"}
    assert administrator.status_code == 200
    assert administrator.get_json() == []


def test_persona_admin_is_admin_only_get_route(admin_app):
    app, ids = admin_app

    with app.test_client() as client:
        _log_in(client, ids["learner"])
        learner = client.get("/admin/persona_admin")
    with app.test_client() as client:
        _log_in(client, ids["admin"])
        administrator = client.get("/admin/persona_admin")
        old_post = client.post(
            "/admin/persona_admin",
            data={"email": "learner@example.com"},
        )

    assert learner.status_code == 403
    assert administrator.status_code == 200
    assert old_post.status_code == 405


def test_persona_creation_api_has_json_auth_failures(admin_app):
    app, ids = admin_app

    with app.test_client() as client:
        anonymous = client.post("/admin/personas/new", json={})
    with app.test_client() as client:
        _log_in(client, ids["learner"])
        learner = client.post("/admin/personas/new", json={})

    assert anonymous.status_code == 401
    assert anonymous.get_json() == {"message": "Authentication required"}
    assert learner.status_code == 403
    assert learner.get_json() == {"message": "Administrator access required"}


def test_successful_admin_mutation_writes_structured_audit_event(
    admin_app,
    monkeypatch,
    caplog,
):
    app, ids = admin_app
    saved = SimpleNamespace(adventure_id=17)
    monkeypatch.setattr(
        admin_routes.dm,
        "create_adventure",
        lambda _payload, _email: (saved, "OK", None),
# =======
#         lambda _payload, _email: (saved, "OK"),
# >>>>>>> refs/remotes/origin/main
    )

    with app.test_client() as client, caplog.at_level(
        "INFO", logger="security.audit"
    ):
        _log_in(client, ids["admin"])
        response = client.post("/api/adventures/", json={"title": "Test"})

    assert response.status_code == 201
    audit_record = next(
        record for record in caplog.records if record.name == "security.audit"
    )
    event = json.loads(audit_record.message)
    assert event == {
        "action": "adventure.create",
        "actor_id": ids["admin"],
        "success": True,
        "target": "adventure:17",
    }


# <<<<<<< HEAD
def test_adventure_update_returns_actionable_validation_message(
    admin_app,
    monkeypatch,
):
    app, ids = admin_app
    message = "Scene 2: select a persona."
    monkeypatch.setattr(
        admin_routes.dm,
        "update_adventure",
        lambda _adventure_id, _payload: (None, message, "validation", None),
    )

    with app.test_client() as client:
        _log_in(client, ids["admin"])
        response = client.put("/api/adventures/12", json={"scenes": []})

    assert response.status_code == 400
    assert response.get_json() == {"id": 12, "message": message}


def test_adventure_update_reports_a_new_draft_version(admin_app, monkeypatch):
    app, ids = admin_app
    updated = SimpleNamespace(adventure_id=13, version=2, status="draft")
    monkeypatch.setattr(
        admin_routes.dm,
        "update_adventure",
        lambda _adventure_id, _payload: (
            updated,
            "Published adventure preserved; a new draft version was created",
            None,
            "version_created",
        ),
    )

    with app.test_client() as client:
        _log_in(client, ids["admin"])
        response = client.put("/api/adventures/12", json={"scenes": []})

    assert response.status_code == 200
    assert response.get_json() == {
        "id": 13,
        "message": (
            "Published adventure preserved; a new draft version was created"
        ),
        "redirect_url": "/admin/adventures/13/edit",
        "status": "draft",
        "update_kind": "version_created",
        "version": 2,
        "version_created": True,
    }


# =======
# >>>>>>> refs/remotes/origin/main
def _play_app():
    app = Flask(__name__)
    app.config.update(SECRET_KEY="test-secret", TESTING=True)
    app.register_blueprint(play_routes.play)
    return app


def test_anonymous_scene_api_returns_401():
    app = _play_app()
    anonymous = SimpleNamespace(
        is_authenticated=False,
        is_anonymous=True,
        is_active=False,
    )

    with patch.object(play_routes, "current_user", anonymous):
        with app.test_client() as client:
            response = client.get("/api/play_scene/1/1")

    assert response.status_code == 401
    assert response.get_json() == {"message": "Authentication required"}


def test_unreserved_scene_is_hidden_from_learner():
    app = _play_app()
    learner = SimpleNamespace(
        is_authenticated=True,
        is_anonymous=False,
        is_active=True,
        student_id=7,
    )

    with (
        patch.object(play_routes, "current_user", learner),
        patch.object(
            play_routes.dm,
            "student_adventure_exists",
            return_value=False,
        ),
        patch.object(
            play_routes.dm,
            "adventure_access_for_student",
            return_value=(True, "OK"),
        ),
        patch.object(play_routes, "render_template", return_value="scene player"),
    ):
        with app.test_client() as client:
            response = client.get("/play_scene/1/1")

    assert response.status_code == 404


def test_locked_scene_api_returns_403():
    app = _play_app()
    learner = SimpleNamespace(
        is_authenticated=True,
        is_anonymous=False,
        is_active=True,
        student_id=7,
    )

    with (
        patch.object(play_routes, "current_user", learner),
        patch.object(
            play_routes.dm,
            "student_adventure_exists",
            return_value=True,
        ),
        patch.object(
            play_routes.dm,
            "adventure_access_for_student",
            return_value=(True, "OK"),
        ),
        patch.object(play_routes.dm, "scene_exists", return_value=True),
        patch.object(play_routes.dm, "scene_is_unlocked", return_value=False),
        patch.object(
            play_routes.dm,
            "get_full_student_adventure_data",
            return_value=(
                {
                    "title": "Test adventure",
                    "language": "Portuguese",
                    "scenes": [
                        {
                            "scene_id": 2,
                            "can_play": False,
                            "persona": {},
                        }
                    ],
                },
                "OK",
            ),
        ),
        patch.object(
            play_routes.dm,
            "get_all_session_data_for_scene",
            return_value=[],
        ),
    ):
        with app.test_client() as client:
            response = client.get("/api/play_scene/1/2")

    assert response.status_code == 403
    assert response.get_json() == {"message": "Scene is locked"}


@pytest.mark.parametrize("completed", [False, None])
def test_evaluation_requires_current_learners_completed_adventure(completed):
    app = _play_app()
    learner = SimpleNamespace(
        is_authenticated=True,
        is_anonymous=False,
        is_active=True,
        student_id=7,
    )
    student_adventure = (
        {"adventure_completed": completed}
        if completed is not None
        else None
    )

    with (
        patch.object(play_routes, "current_user", learner),
        patch.object(
            play_routes.dm,
            "get_student_adventure",
            return_value=(student_adventure, "not available"),
        ),
        patch.object(play_routes.dm, "adventure_exists", return_value=True),
        patch.object(
            play_routes.dm,
            "get_full_student_adventure_sessions_data",
            return_value=({"evaluation": {}}, "OK"),
        ),
    ):
        with app.test_client() as client:
            response = client.get("/api/adventure_evaluation/1/")

    assert response.status_code == 404
    assert response.get_json() == {"message": "Evaluation not found"}


def test_legacy_user_id_routes_are_not_registered():
    app = Flask(__name__)
    app.config["TESTING"] = True
    app.register_blueprint(adventures)
    app.register_blueprint(wrapup)

    with app.test_client() as client:
        all_adventures = client.get("/show_all_adventures/7/adventures")
        one_adventure = client.get("/show_adventure/7/2")
        wrapup_response = client.post("/7/2/3/4")

    assert all_adventures.status_code == 404
    assert one_adventure.status_code == 404
    assert wrapup_response.status_code == 404

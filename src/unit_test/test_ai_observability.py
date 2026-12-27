from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from flask import Flask
from werkzeug.security import generate_password_hash

from src.admin import routes as admin_routes
from src.site_landing import routes as site_routes
from src.models import (
    Adventure,
    AuthoringRevision,
    Student,
    db,
    login_manager,
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_report_explains_model_purposes_coverage_and_measurement_limits():
    from src.ai_observability import build_ai_observability_report

    report = build_ai_observability_report(
        {
            "AI_CONVERSATION_MODEL": "conversation-model",
            "AI_AUTHORING_MODEL": "authoring-model",
            "AI_IMAGE_MODEL": "image-model",
            "LANGFUSE_CONFIGURED": True,
            "LANGFUSE_TRACING_ENABLED": True,
            "LANGFUSE_BASE_URL_PUBLIC": "https://observe.example.test",
        },
        {
            "total_accepted_revisions": 3,
            "groups": [{
                "model_name": "authoring-model",
                "workflow": "creator",
                "operation": "generate_draft",
                "accepted_revisions": 3,
                "last_accepted_at": "2026-12-27T12:00:00+00:00",
            }],
        },
    )

    assert report["langfuse"] == {
        "configured": True,
        "tracing_enabled": True,
        "status": "enabled",
        "base_url": "https://observe.example.test",
    }
    assert [item["model"] for item in report["models"]] == [
        "conversation-model",
        "authoring-model",
        "image-model",
    ]
    assert [item["feature"] for item in report["models"]] == [
        "Scene conversation and evaluation",
        "Adventure creation and localization",
        "Persona portraits and adventure posters",
    ]
    assert report["accepted_authoring"]["total_accepted_revisions"] == 3
    assert "browser" in report["browser_speech_note"].lower()
    assert any("token" in item.lower() for item in report["limitations"])
    assert any("image" in item.lower() for item in report["limitations"])

    unsafe = build_ai_observability_report(
        {
            "LANGFUSE_CONFIGURED": True,
            "LANGFUSE_TRACING_ENABLED": True,
            "LANGFUSE_BASE_URL_PUBLIC": (
                "https://user:secret@observe.example.test/?token=private"
            ),
        },
        {"total_accepted_revisions": 0, "groups": []},
    )
    assert unsafe["langfuse"]["base_url"] == ""


def test_app_exposes_safe_ai_observability_configuration(monkeypatch):
    monkeypatch.setenv(
        "OPENAI_CONVERSATION_MODEL", "openai:gpt-conversation-from-env"
    )
    monkeypatch.setenv("OPENAI_AUTHORING_MODEL", "gpt-authoring-from-env")
    monkeypatch.setenv("OPENAI_IMAGE_MODEL", "gpt-image-from-env")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "public-test-key")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "secret-test-key")
    monkeypatch.setenv("LANGFUSE_BASE_URL", "https://observe.example.test/")
    monkeypatch.setenv("LANGFUSE_TRACING_ENABLED", "false")

    from src.app import create_app

    app = create_app(
        "sqlite://",
        config={"SECRET_KEY": "test-secret", "TESTING": True},
    )

    assert app.config["AI_CONVERSATION_MODEL"] == (
        "openai:gpt-conversation-from-env"
    )
    assert app.config["AI_AUTHORING_MODEL"] == "gpt-authoring-from-env"
    assert app.config["AI_IMAGE_MODEL"] == "gpt-image-from-env"
    assert app.config["LANGFUSE_CONFIGURED"] is True
    assert app.config["LANGFUSE_TRACING_ENABLED"] is False
    assert app.config["LANGFUSE_BASE_URL_PUBLIC"] == (
        "https://observe.example.test/"
    )
    assert "LANGFUSE_PUBLIC_KEY" not in app.config
    assert "LANGFUSE_SECRET_KEY" not in app.config


def test_scene_trace_metadata_identifies_model_and_feature(monkeypatch):
    from src.play import session as session_module

    handler = object()
    monkeypatch.setattr(session_module, "CallbackHandler", lambda: handler)

    config = session_module.build_config(
        thread_id="thread-abc",
        student_id=42,
        adventure_id=7,
        scene_id=11,
        target_language="Portuguese",
    )

    assert config["callbacks"] == [handler]
    assert config["tags"] == ["linguadventure", "scene-player"]
    assert config["metadata"] == {
        "langfuse_trace_name": "linguadventure.scene_turn",
        "langfuse_user_id": "student-42",
        "langfuse_session_id": "thread-abc",
        "adventure_id": 7,
        "scene_id": 11,
        "target_language": "Portuguese",
        "feature": "scene_player",
        "model_name": session_module.CONVERSATION_MODEL_NAME,
        "model_purpose": "conversation_and_evaluation",
    }


@pytest.fixture
def observability_app():
    app = Flask(__name__, template_folder=str(PROJECT_ROOT / "templates"))
    app.config.update(
        SECRET_KEY="test-secret",
        SQLALCHEMY_DATABASE_URI="sqlite://",
        TESTING=True,
        SESSION_PROTECTION=None,
        AI_CONVERSATION_MODEL="conversation-test-model",
        AI_AUTHORING_MODEL="authoring-test-model",
        AI_IMAGE_MODEL="image-test-model",
        LANGFUSE_CONFIGURED=False,
        LANGFUSE_TRACING_ENABLED=False,
        LANGFUSE_BASE_URL_PUBLIC="",
    )
    db.init_app(app)
    login_manager.init_app(app)
    app.register_blueprint(admin_routes.admin)
    app.register_blueprint(site_routes.site_landing)

    with app.app_context():
        db.create_all()
        administrator = Student(
            first_name="App",
            last_name="Admin",
            email="observability-admin@example.com",
            password_hash=generate_password_hash("admin-password"),
            is_admin=True,
            is_active=True,
        )
        learner = Student(
            first_name="Regular",
            last_name="Learner",
            email="observability-learner@example.com",
            password_hash=generate_password_hash("learner-password"),
            is_admin=False,
            is_active=True,
        )
        adventure = Adventure(
            title="Observed adventure",
            complexity="simple",
            minutes=10,
            status="draft",
        )
        db.session.add_all([administrator, learner, adventure])
        db.session.flush()
        now = datetime.now(UTC)
        db.session.add_all([
            AuthoringRevision(
                adventure_id=adventure.adventure_id,
                revision_number=1,
                workflow="creator",
                stage="outline",
                operation="generate_outline",
                snapshot_json={"project": {}, "draft": None},
                change_json=["project"],
                summary="Generated outline",
                created_at=now - timedelta(minutes=5),
                content_fingerprint="a" * 64,
                provenance_available=True,
                model_name="authoring-test-model",
            ),
            AuthoringRevision(
                adventure_id=adventure.adventure_id,
                revision_number=2,
                workflow="creator",
                stage="draft",
                operation="generate_draft",
                snapshot_json={"project": {}, "draft": {}},
                change_json=["draft"],
                summary="Generated draft",
                created_at=now,
                content_fingerprint="b" * 64,
                provenance_available=True,
                model_name="authoring-test-model",
            ),
        ])
        db.session.commit()
        ids = {
            "admin": administrator.student_id,
            "learner": learner.student_id,
        }

    yield app, ids

    with app.app_context():
        db.session.remove()
        db.drop_all()


def _log_in(client, student_id):
    with client.session_transaction() as session:
        session["_user_id"] = str(student_id)
        session["_fresh"] = True


def test_authoring_usage_summary_groups_accepted_revisions(observability_app):
    from src.adventures.data_manager import AdventureDataManager

    app, _ids = observability_app
    with app.app_context():
        summary = AdventureDataManager.get_ai_authoring_usage_summary()

    assert summary["total_accepted_revisions"] == 2
    assert [
        {key: group[key] for key in (
            "model_name", "workflow", "operation", "accepted_revisions"
        )}
        for group in summary["groups"]
    ] == [
        {
            "model_name": "authoring-test-model",
            "workflow": "creator",
            "operation": "generate_draft",
            "accepted_revisions": 1,
        },
        {
            "model_name": "authoring-test-model",
            "workflow": "creator",
            "operation": "generate_outline",
            "accepted_revisions": 1,
        },
    ]
    assert all(group["last_accepted_at"] for group in summary["groups"])


def test_ai_observability_page_is_admin_only_and_explains_local_counts(
    observability_app,
):
    app, ids = observability_app

    with app.test_client() as client:
        _log_in(client, ids["learner"])
        learner = client.get("/admin/ai-observability")
    with app.test_client() as client:
        _log_in(client, ids["admin"])
        administrator = client.get("/admin/ai-observability")
        library = client.get("/admin/adventure_admin/")

    assert learner.status_code == 403
    assert administrator.status_code == 200
    page = administrator.get_data(as_text=True)
    assert "AI models and usage" in page
    assert "conversation-test-model" in page
    assert "authoring-test-model" in page
    assert "image-test-model" in page
    assert "2 accepted revisions" in page
    assert "not a total of all authoring calls" in page
    assert "Langfuse tracing is not active" in page
    assert "Generate Draft" in page
    assert "Speech input is handled by the learner’s browser" in page
    assert (
        "does not test whether the Langfuse service is currently reachable"
        in page
    )
    assert library.status_code == 200
    assert "/admin/ai-observability" in library.get_data(as_text=True)

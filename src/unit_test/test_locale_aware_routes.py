from types import SimpleNamespace
from unittest.mock import patch

import pytest
from flask import Flask

from src.admin import routes as admin_routes
from src.play import routes as play_routes
from src.site_landing import routes as site_routes


@pytest.fixture
def locale_route_app():
    app = Flask(__name__)
    app.config.update(SECRET_KEY="test-secret", TESTING=True)
    app.register_blueprint(admin_routes.admin)
    app.register_blueprint(play_routes.play)
    app.register_blueprint(site_routes.site_landing)
    return app


def _admin_user():
    return SimpleNamespace(
        student_id=1,
        email="admin@example.com",
        is_authenticated=True,
        is_active=True,
        is_admin=True,
    )


def _learner_user():
    return SimpleNamespace(
        student_id=2,
        email="learner@example.com",
        is_authenticated=True,
        is_active=True,
        is_admin=False,
    )


def test_content_locale_api_is_available_to_registration(locale_route_app):
    with locale_route_app.test_client() as client:
        response = client.get("/api/content-locales")

    assert response.status_code == 200
    assert {item["code"] for item in response.get_json()} == {
        "de-DE",
        "en-GB",
        "es-ES",
        "fil-PH",
        "it-IT",
        "nl-NL",
        "pl-PL",
        "pt-PT",
    }


def test_admin_adventure_api_forwards_locale_and_lifecycle_filters(
    locale_route_app,
    monkeypatch,
):
    received = {}

    def list_admin(target_locale, statuses):
        received.update(target_locale=target_locale, statuses=statuses)
        return [{"title": "Italian draft"}]

    monkeypatch.setattr(
        admin_routes.dm,
        "list_admin_adventures",
        list_admin,
        raising=False,
    )
    monkeypatch.setattr(admin_routes.dm, "get_all_adventures", lambda: [])

    with patch.object(admin_routes, "current_user", _admin_user()):
        with locale_route_app.test_client() as client:
            response = client.get(
                "/api/adventures?target_locale=it-IT&status=draft&status=review"
            )

    assert response.status_code == 200
    assert response.get_json() == [{"title": "Italian draft"}]
    assert received == {
        "target_locale": "it-IT",
        "statuses": {"draft", "review"},
    }


def test_admin_persona_api_returns_only_requested_locale(
    locale_route_app,
    monkeypatch,
):
    persona = SimpleNamespace(serialize=lambda: {"target_locale": "pt-PT"})
    received = {}

    def list_personas(target_locale, *, include_retired):
        received.update(
            target_locale=target_locale,
            include_retired=include_retired,
        )
        return [persona]

    monkeypatch.setattr(
        admin_routes.dm,
        "list_personas_for_locale",
        list_personas,
        raising=False,
    )
    monkeypatch.setattr(admin_routes.dm, "get_all_personas", lambda: [])

    with patch.object(admin_routes, "current_user", _admin_user()):
        with locale_route_app.test_client() as client:
            response = client.get("/api/personas?target_locale=pt-PT")

    assert response.status_code == 200
    assert response.get_json() == [{"target_locale": "pt-PT"}]
    assert received == {
        "target_locale": "pt-PT",
        "include_retired": False,
    }


def test_learner_discovery_uses_published_current_locale_query(
    locale_route_app,
    monkeypatch,
):
    received = []
    monkeypatch.setattr(
        play_routes.dm,
        "get_student_target_locale",
        lambda student_id: ("pt-PT", "OK"),
        raising=False,
    )
    monkeypatch.setattr(
        play_routes.dm,
        "get_student_language",
        lambda student_id: ("Portuguese", "OK"),
    )
    monkeypatch.setattr(
        play_routes.dm,
        "get_all_adventures",
        lambda locale: [],
    )
    monkeypatch.setattr(
        play_routes.dm,
        "list_published_adventures",
        lambda locale: received.append(locale) or [{"status": "published"}],
        raising=False,
    )

    with patch.object(play_routes, "current_user", _learner_user()):
        with locale_route_app.test_client() as client:
            response = client.get("/api/all_adventures")

    assert response.status_code == 200
    assert response.get_json() == [{"status": "published"}]
    assert received == ["pt-PT"]

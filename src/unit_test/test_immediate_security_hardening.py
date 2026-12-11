import os
from pathlib import Path
import runpy

import pytest
import dotenv
from flask import Flask
from werkzeug.security import generate_password_hash

from src import helper_functions
from src.models import Student, db, login_manager
from src.site_landing import routes


PROJECT_ROOT = Path(__file__).resolve().parents[2]
APP_PATH = PROJECT_ROOT / "src" / "app.py"


def _write_temporary_admin_file(tmp_path, contents):
    admin_file = tmp_path / ".admin"
    admin_file.write_text(contents, encoding="utf-8")
    source_directory = tmp_path / "src"
    source_directory.mkdir()
    return admin_file, source_directory


def test_registration_admin_check_rejects_an_unlisted_email(tmp_path, monkeypatch):
    admin_file, source_directory = _write_temporary_admin_file(
        tmp_path,
        "approved@example.com\n",
    )
    monkeypatch.setattr(
        helper_functions,
        "ADMIN_FILE_PATH",
        admin_file,
        raising=False,
    )
    monkeypatch.chdir(source_directory)

    assert helper_functions.check_admin_user(
        "student@example.com",
        at_registration=True,
    ) is False


def test_admin_check_normalizes_the_allowlist_and_candidate(tmp_path, monkeypatch):
    admin_file, source_directory = _write_temporary_admin_file(
        tmp_path,
        "  approved@example.com  \n",
    )
    monkeypatch.setattr(
        helper_functions,
        "ADMIN_FILE_PATH",
        admin_file,
        raising=False,
    )
    monkeypatch.chdir(source_directory)

    assert helper_functions.check_admin_user(
        " APPROVED@EXAMPLE.COM ",
        at_registration=True,
    ) is True


@pytest.fixture
def profile_app():
    app = Flask(
        __name__,
        template_folder=str(PROJECT_ROOT / "templates"),
    )
    app.config.update(
        SECRET_KEY="test-only-secret",
        SQLALCHEMY_DATABASE_URI="sqlite://",
        TESTING=False,
        PROPAGATE_EXCEPTIONS=False,
    )
    db.init_app(app)
    login_manager.init_app(app)
    app.register_blueprint(routes.site_landing)

    with app.app_context():
        db.create_all()
        first_student = Student(
            first_name="First",
            last_name="Learner",
            email="first@example.com",
            password_hash=generate_password_hash("first-password"),
            original_language="English",
            target_language="Portuguese",
            is_active=True,
        )
        second_student = Student(
            first_name="Second",
            last_name="Learner",
            email="second@example.com",
            password_hash=generate_password_hash("second-password"),
            original_language="English",
            target_language="Portuguese",
            is_active=True,
        )
        inactive_student = Student(
            first_name="Inactive",
            last_name="Learner",
            email="inactive@example.com",
            password_hash=generate_password_hash("inactive-password"),
            original_language="English",
            target_language="Portuguese",
            is_active=False,
        )
        db.session.add_all([first_student, second_student, inactive_student])
        db.session.commit()
        student_ids = {
            "first": first_student.student_id,
            "second": second_student.student_id,
            "inactive": inactive_student.student_id,
        }

        yield app, student_ids

        db.session.remove()
        db.drop_all()


def _log_in(client, student_id):
    with client.session_transaction() as flask_session:
        flask_session["_user_id"] = str(student_id)
        flask_session["_fresh"] = True


@pytest.mark.parametrize("path", ["/student_home", "/view_profile/"])
def test_anonymous_browser_profile_pages_redirect_to_login(profile_app, path):
    app, _student_ids = profile_app

    with app.test_client() as client:
        response = client.get(path)

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/")


@pytest.mark.parametrize("method", ["get", "put", "delete"])
def test_anonymous_profile_api_returns_json_401(profile_app, method):
    app, _student_ids = profile_app

    with app.test_client() as client:
        response = getattr(client, method)(
            "/api/student_profile_data/",
            json={} if method == "put" else None,
        )

    assert response.status_code == 401
    assert response.get_json() == {"message": "Authentication required"}


def test_profile_api_uses_only_the_authenticated_student(profile_app):
    app, student_ids = profile_app

    with app.test_client() as client:
        _log_in(client, student_ids["first"])
        profile_response = client.get("/api/student_profile_data/")
        update_response = client.put(
            "/api/student_profile_data/",
            json={"first_name": "Updated"},
        )

    assert profile_response.status_code == 200
    assert profile_response.get_json()["email"] == "first@example.com"
    assert update_response.status_code == 204
    with app.app_context():
        assert db.session.get(Student, student_ids["first"]).first_name == "Updated"
        assert db.session.get(Student, student_ids["second"]).first_name == "Second"


def test_inactive_student_cannot_use_profile_api(profile_app):
    app, student_ids = profile_app

    with app.test_client() as client:
        _log_in(client, student_ids["inactive"])
        response = client.get("/api/student_profile_data/")

    assert response.status_code == 403
    assert response.get_json() == {"message": "Account is inactive"}


def test_profile_deletion_logs_out_only_the_current_student(profile_app):
    app, student_ids = profile_app

    with app.test_client() as client:
        _log_in(client, student_ids["first"])
        response = client.delete(
            "/api/student_profile_data/",
            json={"password": "first-password"},
        )
        with client.session_transaction() as flask_session:
            assert "_user_id" not in flask_session

    assert response.status_code == 204
    with app.app_context():
        assert db.session.get(Student, student_ids["first"]) is None
        assert db.session.get(Student, student_ids["second"]) is not None


@pytest.mark.parametrize("payload", [{}, {"password": "wrong-password"}])
def test_profile_deletion_requires_the_current_password(profile_app, payload):
    app, student_ids = profile_app

    with app.test_client() as client:
        _log_in(client, student_ids["first"])
        response = client.delete("/api/student_profile_data/", json=payload)

    assert response.status_code == 403
    assert response.get_json() == {"message": "Current password is incorrect"}
    with app.app_context():
        assert db.session.get(Student, student_ids["first"]) is not None


def test_allowlisted_email_registration_still_creates_a_learner(
    profile_app,
    tmp_path,
    monkeypatch,
):
    app, _student_ids = profile_app
    admin_file, _source_directory = _write_temporary_admin_file(
        tmp_path,
        "new-admin@example.com\n",
    )
    monkeypatch.setattr(helper_functions, "ADMIN_FILE_PATH", admin_file)
    monkeypatch.setattr(routes, "render_template", lambda *_args, **_kwargs: "page")

    with app.test_client() as client:
        response = client.post(
            "/register",
            data={
                "email": "new-admin@example.com",
                "password": "registration-password",
                "first_name": "New",
                "last_name": "Learner",
                "original_language": "English",
                "target_language": "Portuguese",
            },
        )

    assert response.status_code == 200
    with app.app_context():
        registered = db.session.execute(
            db.select(Student).where(Student.email == "new-admin@example.com")
        ).scalar_one()
        assert registered.is_admin is False


def test_legacy_id_based_profile_routes_are_not_registered(profile_app):
    app, student_ids = profile_app

    with app.test_client() as client:
        update_response = client.post(
            f"/update_profile/{student_ids['second']}",
        )
        delete_response = client.delete(
            f"/delete_user/{student_ids['second']}/",
        )

    assert update_response.status_code == 404
    assert delete_response.status_code == 404


def _execute_app_module(
    monkeypatch,
    run_name="security_config_test",
    promotion_callback=None,
    create_all_callback=None,
):
    monkeypatch.delenv("FLASK_SECRET_KEY", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "openai-only-secret")

    def load_test_environment(*_args, **_kwargs):
        os.environ["FLASK_SECRET_KEY"] = "flask-only-secret"
        return True

    monkeypatch.setattr(dotenv, "load_dotenv", load_test_environment)
    monkeypatch.setattr(db, "create_all", create_all_callback or (lambda: None))
    monkeypatch.setattr(
        helper_functions,
        "promote_admin_users",
        promotion_callback or (lambda: None),
    )
    return runpy.run_path(str(APP_PATH), run_name=run_name)


def test_importing_app_module_does_not_create_database_tables(monkeypatch):
    def fail_if_called():
        raise AssertionError("importing the app module must not create tables")

    _execute_app_module(monkeypatch, create_all_callback=fail_if_called)


def test_app_startup_does_not_promote_allowlisted_accounts(monkeypatch):
    def fail_if_called():
        raise AssertionError("application startup must not promote administrators")

    _execute_app_module(monkeypatch, promotion_callback=fail_if_called)


def test_promote_admin_cli_is_the_explicit_promotion_path(monkeypatch):
    namespace = _execute_app_module(monkeypatch)
    app = namespace["create_app"](
        "sqlite://",
        config={"TESTING": True, "SECRET_KEY": "test-only-secret"},
    )
    with app.app_context():
        db.metadata.create_all(db.engine)
        student = Student(
            first_name="Future",
            last_name="Admin",
            email="future-admin@example.com",
            password_hash=generate_password_hash("admin-password"),
            is_admin=False,
        )
        db.session.add(student)
        db.session.commit()

    result = app.test_cli_runner().invoke(
        args=["promote-admin", "future-admin@example.com"]
    )

    assert result.exit_code == 0
    with app.app_context():
        promoted = db.session.execute(
            db.select(Student).where(
                Student.email == "future-admin@example.com"
            )
        ).scalar_one()
        assert promoted.is_admin is True


def test_default_app_uses_only_the_flask_secret(monkeypatch):
    namespace = _execute_app_module(monkeypatch)

    assert namespace["app"].secret_key == "flask-only-secret"
    assert namespace["app"].secret_key != "openai-only-secret"


def test_app_factory_accepts_isolated_test_configuration(monkeypatch):
    namespace = _execute_app_module(monkeypatch)

    app = namespace["create_app"](
        "sqlite://",
        config={"TESTING": True, "SECRET_KEY": "test-only-secret"},
    )

    assert app.testing is True
    assert app.secret_key == "test-only-secret"


def test_app_factory_rejects_a_missing_flask_secret(monkeypatch):
    namespace = _execute_app_module(monkeypatch)

    with pytest.raises(RuntimeError, match="FLASK_SECRET_KEY is required"):
        namespace["create_app"](
            "sqlite://",
            config={"SECRET_KEY": None},
        )


def test_app_factory_rejects_reusing_the_openai_secret(monkeypatch):
    namespace = _execute_app_module(monkeypatch)

    with pytest.raises(
        RuntimeError,
        match="FLASK_SECRET_KEY and OPENAI_API_KEY must be different",
    ):
        namespace["create_app"](
            "sqlite://",
            config={"SECRET_KEY": "openai-only-secret"},
        )


def test_direct_startup_is_local_and_non_debug(monkeypatch):
    captured_options = {}

    def record_run(_app, **options):
        captured_options.update(options)

    monkeypatch.setattr(Flask, "run", record_run)
    _execute_app_module(monkeypatch, run_name="__main__")

    assert captured_options == {
        "host": "127.0.0.1",
        "port": 5000,
        "debug": False,
        "use_reloader": False,
    }

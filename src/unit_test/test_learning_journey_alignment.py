import datetime
from types import SimpleNamespace

from flask import Blueprint, Flask
from sqlalchemy import create_engine, inspect, text

from src.models import Session, db
from src.support_functions import (
    fetch_learning_journey_data,
    highest_CEFR_result,
)


def _attempt(
    session_id,
    adventure_id,
    scene_id,
    completed_at,
    *,
    level="A2",
    words="",
    phrases="",
    grammar="",
    improve_next="",
    achievement="Completed the scene.",
    status="Achieved",
    sequence_nr=0,
):
    return SimpleNamespace(
        session_id=session_id,
        adventure_id=adventure_id,
        scene_id=scene_id,
        completed_at=completed_at,
        estimated_CEFR_level=level,
        used_words=words,
        used_phrases=phrases,
        grammar_tips=grammar,
        improve_next=improve_next,
        session_achievement=achievement,
        scene_status=status,
        sequence_nr=sequence_nr,
    )


def _adventures():
    return [
        {
            "adventure_id": 1,
            "title": "Lisbon Adventure",
            "status": "ongoing",
            "adventure_completed": False,
            "completed_scenes": 1,
            "scenes": [
                {"scene_id": 11, "title": "At the café"},
                {"scene_id": 12, "title": "At the station"},
            ],
        },
        {
            "adventure_id": 2,
            "title": "Porto Adventure",
            "status": "completed",
            "adventure_completed": True,
            "completed_scenes": 2,
            "scenes": [
                {"scene_id": 21, "title": "At the market"},
            ],
        },
        {
            "adventure_id": 3,
            "title": "Reserved Adventure",
            "status": "Not started",
            "adventure_completed": False,
            "completed_scenes": 0,
            "scenes": [{"scene_id": 31, "title": "Arrival"}],
        },
    ]


def test_learning_journey_uses_latest_successful_attempt_per_scene():
    utc = datetime.UTC
    attempts = [
        _attempt(
            1,
            1,
            11,
            datetime.datetime(2026, 12, 1, 10, 0, tzinfo=utc),
            words="café",
            phrases="Quero café",
            grammar="Use queria for polite requests",
            improve_next="Add por favor",
            achievement="Ordered a drink.",
            sequence_nr=0,
        ),
        _attempt(
            2,
            1,
            11,
            datetime.datetime(2026, 12, 3, 10, 0, tzinfo=utc),
            level="B1",
            words="café;obrigado;café",
            phrases="Quanto custa?;Obrigado",
            grammar="Use queria for polite requests;Practise accents",
            improve_next="Add por favor",
            achievement="Ordered and asked for the price.",
            sequence_nr=1,
        ),
        _attempt(
            3,
            2,
            21,
            datetime.datetime(2026, 12, 2, 9, 0, tzinfo=utc),
            level="A2",
            words="mercado;obrigado",
            phrases="Onde fica o mercado?",
            grammar="Practise question word order",
            improve_next="Use a complete question",
            achievement="Found the market.",
        ),
        _attempt(
            4,
            1,
            12,
            datetime.datetime(2026, 12, 4, 9, 0, tzinfo=utc),
            status="Needs retry",
            level="C2",
            words="ignored",
        ),
        _attempt(
            5,
            99,
            999,
            datetime.datetime(2026, 12, 5, 9, 0, tzinfo=utc),
            words="malformed",
        ),
    ]

    result, reason = fetch_learning_journey_data(_adventures(), attempts)

    assert reason == "OK"
    assert result["summary"] == {
        "adventures_started": 2,
        "adventures_completed": 1,
        "scenes_completed": 3,
        "highest_estimated_CEFR_level": "B1",
    }
    assert result["recent_feedback"] == [
        {
            "adventure_id": 1,
            "adventure_title": "Lisbon Adventure",
            "scene_id": 11,
            "scene_title": "At the café",
            "attempt_id": 2,
            "attempt_number": 2,
            "summary": "Ordered and asked for the price.",
            "estimated_CEFR_level": "B1",
            "strengths": ["Quanto custa?", "Obrigado", "café", "obrigado"],
            "improvements": [
                "Add por favor",
                "Use queria for polite requests",
                "Practise accents",
            ],
            "completed_at": "2026-12-03T10:00:00Z",
            "score": None,
        },
        {
            "adventure_id": 2,
            "adventure_title": "Porto Adventure",
            "scene_id": 21,
            "scene_title": "At the market",
            "attempt_id": 3,
            "attempt_number": 1,
            "summary": "Found the market.",
            "estimated_CEFR_level": "A2",
            "strengths": ["Onde fica o mercado?", "mercado", "obrigado"],
            "improvements": [
                "Use a complete question",
                "Practise question word order",
            ],
            "completed_at": "2026-12-02T09:00:00Z",
            "score": None,
        },
    ]
    assert result["learned_vocabulary"] == {
        "implemented": True,
        "total_words": 3,
        "items": ["café", "obrigado", "mercado"],
    }
    assert result["learned_grammar"] == {
        "implemented": True,
        "total_topics": 3,
        "items": [
            "Use queria for polite requests",
            "Practise accents",
            "Practise question word order",
        ],
    }


def test_learning_journey_returns_an_empty_valid_contract():
    result, reason = fetch_learning_journey_data([], [])

    assert reason == "OK"
    assert result == {
        "summary": {
            "adventures_started": 0,
            "adventures_completed": 0,
            "scenes_completed": 0,
            "highest_estimated_CEFR_level": "Not measured",
        },
        "recent_feedback": [],
        "learned_vocabulary": {
            "implemented": True,
            "total_words": 0,
            "items": [],
        },
        "learned_grammar": {
            "implemented": True,
            "total_topics": 0,
            "items": [],
        },
    }


def test_cefr_order_places_b1_above_a2_and_c1_above_b2():
    assert highest_CEFR_result(["A2", "B1"]) == "B1"
    assert highest_CEFR_result(["B2", "C1"]) == "C1"
    assert highest_CEFR_result(["Not measured", "invalid"]) == "Not measured"


def test_new_session_schema_contains_completion_timestamp():
    app = Flask(__name__)
    app.config.update(SQLALCHEMY_DATABASE_URI="sqlite://", TESTING=True)
    db.init_app(app)

    with app.app_context():
        db.create_all()
        columns = {
            column["name"] for column in inspect(db.engine).get_columns("session")
        }

        assert "completed_at" in columns
        attempt = Session(
            adventure_id=1,
            scene_id=1,
            student_id=1,
            sequence_nr=0,
        )
        db.session.add(attempt)
        db.session.flush()
        assert attempt.completed_at is not None

        db.session.remove()
        db.drop_all()


def test_existing_session_table_migration_is_idempotent():
    from src.migrations.add_session_completed_at import upgrade

    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE session (session_id INTEGER PRIMARY KEY)"
        ))

    assert upgrade(engine) is True
    assert upgrade(engine) is False
    columns = {
        column["name"] for column in inspect(engine).get_columns("session")
    }
    assert "completed_at" in columns


def test_learning_journey_api_returns_empty_data_without_redirect():
    from src.play import routes

    app = Flask(__name__)
    app.config.update(SECRET_KEY="test-secret", TESTING=True)
    app.register_blueprint(routes.play)

    with (
        __import__("unittest.mock").mock.patch.object(
            routes,
            "current_user",
            SimpleNamespace(
                is_authenticated=True,
                is_active=True,
                student_id=7,
            ),
        ),
        __import__("unittest.mock").mock.patch.object(
            routes.dm,
            "get_all_student_adventures",
            return_value=([], "No adventures stored in database."),
        ),
        __import__("unittest.mock").mock.patch.object(
            routes.dm,
            "get_sessions_data",
            return_value=([], "OK"),
        ),
    ):
        with app.test_client() as client:
            response = client.get("/api/learning_journey")

    assert response.status_code == 200
    assert response.get_json()["summary"]["adventures_started"] == 0


def test_learning_journey_api_rejects_anonymous_user():
    from src.play import routes

    app = Flask(__name__)
    app.config.update(SECRET_KEY="test-secret", TESTING=True)
    app.register_blueprint(routes.play)

    with __import__("unittest.mock").mock.patch.object(
        routes,
        "current_user",
        SimpleNamespace(is_authenticated=False, is_active=False),
    ):
        with app.test_client() as client:
            response = client.get("/api/learning_journey")

    assert response.status_code == 401


def test_learning_journey_page_redirects_to_student_home_section():
    from src.learning.routes import learning

    app = Flask(__name__)
    app.config.update(SECRET_KEY="test-secret", TESTING=True)
    site_landing = Blueprint("site_landing", __name__)

    @site_landing.route("/student_home")
    def student_home():
        return "home"

    app.register_blueprint(site_landing)
    app.register_blueprint(learning)

    with app.test_client() as client:
        response = client.get("/learning_journey")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/student_home#journey")

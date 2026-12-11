import pytest

from src.app import create_app
from src.models import db

@pytest.fixture
def test_app():
    print("\n>>> ENTERING TEST_APP")
    print("DB inside conftest:", id(db))
    app = create_app(
        database_uri="sqlite://",
        config={
            "TESTING": True,
            "SECRET_KEY": "test-secret-not-for-production",
        },
    )

    with app.app_context():

        db.create_all()

        yield app, db

        db.session.remove()
        db.drop_all()

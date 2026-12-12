import os
from pathlib import Path
import logging
import subprocess
import sys
import tempfile
import unittest

from flask import Flask


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
sys.path[:0] = [str(PROJECT_ROOT), str(SRC_ROOT)]


class DataManagerImportTests(unittest.TestCase):
    def test_domain_data_managers_can_be_imported(self):
        environment = os.environ.copy()
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        environment["PYTHONPATH"] = os.pathsep.join(
            [str(PROJECT_ROOT), str(PROJECT_ROOT / "src")]
        )

        with tempfile.TemporaryDirectory() as working_directory:
            result = subprocess.run(
                [sys.executable, "-c", "import src.adventures.data_manager"],
                cwd=working_directory,
                env=environment,
                capture_output=True,
                text=True,
                check=False,
            )

        self.assertEqual(result.returncode, 0, result.stderr)


class AdventureIntroRoundTripTests(unittest.TestCase):
    def setUp(self):
        logging.basicConfig(handlers=[logging.NullHandler()], force=True)

        from src.adventures.data_manager import AdventureDataManager
        from src.models import Persona, db

        self.adventure_data_manager = AdventureDataManager
        self.db = db
        self.app = Flask(__name__)
        self.app.config.update(
            SQLALCHEMY_DATABASE_URI="sqlite://",
            TESTING=True,
        )
        self.db.init_app(self.app)
        self.app_context = self.app.app_context()
        self.app_context.push()
        self.db.create_all()

        persona = Persona(
            first_name="Sofia",
            last_name="Silva",
            nationality="Portuguese",
            description="A helpful café owner",
            gender="female",
            age=35,
            role="Café owner",
            image_url="",
        )
        self.db.session.add(persona)
        self.db.session.commit()
        self.persona_id = persona.persona_id

    def tearDown(self):
        self.db.session.remove()
        self.db.drop_all()
        self.app_context.pop()

    def create_adventure(self, intro):
        adventure_data = {
            "title": "The Missing Backpack",
            "language": "Portuguese",
            "complexity": "simple",
            "scenes": [
                {
                    "title": "The Café",
                    "persona_id": self.persona_id,
                    "steps": "Ask about the missing backpack.",
                }
            ],
        }
        if intro is not None:
            adventure_data["intro"] = intro

        return self.adventure_data_manager.create_adventure(
            adventure_data,
            creator="admin@example.com",
        )

    def test_create_and_fetch_preserves_adventure_intro(self):
        expected_intro = "You arrive in Lisbon and discover that your backpack is missing."

# <<<<<<< HEAD
        adventure, reason, error_kind = self.create_adventure(expected_intro)

        self.assertIsNotNone(adventure, reason)
        self.assertIsNone(error_kind)
# =======
#         adventure, reason = self.create_adventure(expected_intro)
#
#         self.assertIsNotNone(adventure, reason)
# >>>>>>> refs/remotes/origin/main
        fetched = self.adventure_data_manager.get_adventure(adventure.adventure_id)
        self.assertEqual(fetched.get("intro"), expected_intro)

    def test_create_without_intro_returns_empty_intro(self):
# <<<<<<< HEAD
        adventure, reason, error_kind = self.create_adventure(None)

        self.assertIsNotNone(adventure, reason)
        self.assertIsNone(error_kind)
# =======
#         adventure, reason = self.create_adventure(None)
#
#         self.assertIsNotNone(adventure, reason)
# >>>>>>> refs/remotes/origin/main
        fetched = self.adventure_data_manager.get_adventure(adventure.adventure_id)
        self.assertEqual(fetched.get("intro"), "")


if __name__ == "__main__":
    unittest.main()

"""
This module handles all user requests. It outsourced all the data handling to the data_manager,
which creates an abstraction layer for the app-module. It does this by providing an interface tailored for
the storage of the data or fetching of movie related data externally by movie_data_fetcher-module.
The service requests will come from the app-module. The data_manager takes care of the fulfillment
of these requests by using the partners models and movie_data_fetcher.

Important clarification. The jargon in this application distinguishes 3 types of 'users':
1. USER: An entity that is not yet registered, or did not yet logged-on to the system
2. STUDENT: An entity that has a valid profile stored in the system and logged-on
3. ADMIN: An entity that has a valid profile which has "is_admin" set as True, and logged-on
"""
import os
import logging
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATABASE_URI = (
    f"sqlite:///{(PROJECT_ROOT / 'data' / 'linguadventure.sqlite').as_posix()}"
)
load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=False)

configured_log_file = Path(
    os.getenv("LINGUADVENTURE_LOG_FILE", str(PROJECT_ROOT / "app.log"))
).expanduser()
if not configured_log_file.is_absolute():
    configured_log_file = PROJECT_ROOT / configured_log_file
configured_log_file.parent.mkdir(parents=True, exist_ok=True)
LOG_FILE_PATH = configured_log_file.resolve()
logging.basicConfig(
    filename=LOG_FILE_PATH,
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    datefmt="%d-%b-%y %H:%M:%S",
)

from src.data_manager import DataManager, db, login_manager
from src.site_landing.routes import site_landing
from src.adventures import adventures
from src.admin import admin
# from site_landing import admin
from src.play.routes import play
from src.learning import learning
from src.wrapup import wrapup
from src.errors import register_error_handlers
from src.admin_cli import promote_admin_command
from src.operations.application_backup_cli import application_backup_cli


dm = DataManager()


def _environment_flag(name: str, *, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().casefold() not in {"0", "false", "no", "off"}


def create_app(database_uri=None, config=None):
    """
    This turns the app creation into an app-factory. E.g. For testing you'd like to use a different database
    then for a production environment. Therefor, using create_app("sqlite:///test_db.db") will create a specific
    db for testing only, separated from the default production environment.
    :param database_uri:
    :return:
    """
    this_app = Flask(__name__, template_folder="../templates", static_folder="../static")
    this_app.config.from_mapping(
        SQLALCHEMY_DATABASE_URI=(
            database_uri or DEFAULT_DATABASE_URI
        ),
        SECRET_KEY=os.getenv("FLASK_SECRET_KEY"),
        LOG_FILE=str(LOG_FILE_PATH),
        MAX_CONTENT_LENGTH=64 * 1024 * 1024,
        DEBUG=False,
        AI_CONVERSATION_MODEL=os.getenv(
            "OPENAI_CONVERSATION_MODEL", "gpt-4.1-mini"
        ),
        AI_AUTHORING_MODEL=os.getenv(
            "OPENAI_AUTHORING_MODEL", "gpt-4.1-mini"
        ),
        AI_IMAGE_MODEL=os.getenv("OPENAI_IMAGE_MODEL", "gpt-image-2.6-flare"),
        AI_IMAGE_QUALITY=os.getenv("OPENAI_IMAGE_QUALITY", "medium"),
        AI_IMAGE_MODERATION=os.getenv("OPENAI_IMAGE_MODERATION", "auto"),
        LANGFUSE_CONFIGURED=all(
            os.getenv(name)
            for name in (
                "LANGFUSE_PUBLIC_KEY",
                "LANGFUSE_SECRET_KEY",
                "LANGFUSE_BASE_URL",
            )
        ),
        LANGFUSE_TRACING_ENABLED=_environment_flag(
            "LANGFUSE_TRACING_ENABLED", default=True
        ),
        LANGFUSE_BASE_URL_PUBLIC=os.getenv("LANGFUSE_BASE_URL", ""),
    )
    if config:
        this_app.config.update(config)

    flask_secret = this_app.config.get("SECRET_KEY")
    if not flask_secret:
        raise RuntimeError("FLASK_SECRET_KEY is required")
    openai_secret = os.getenv("OPENAI_API_KEY")
    if openai_secret and flask_secret == openai_secret:
        raise RuntimeError(
            "FLASK_SECRET_KEY and OPENAI_API_KEY must be different"
        )

    db.init_app(this_app)
    login_manager.init_app(this_app)
    # Blueprints
    this_app.register_blueprint(site_landing)
    # this_app.register_blueprint(site_landing, url_prefix="/user")

    this_app.register_blueprint(adventures)
    this_app.register_blueprint(play)
    this_app.register_blueprint(wrapup)
    this_app.register_blueprint(learning)
    this_app.register_blueprint(admin)
    this_app.cli.add_command(promote_admin_command)
    this_app.cli.add_command(application_backup_cli)

    register_error_handlers(this_app)
    return this_app

app = create_app()
basedir = os.path.abspath(os.path.dirname(__file__))

if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False,
        use_reloader=False,
    )


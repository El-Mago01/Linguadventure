from flask import Blueprint

wrapup = Blueprint("wrapup", __name__)

# Scene and adventure evaluation is handled by authenticated routes in
# ``src.play.routes``. The former ID-based wrap-up endpoint is retired.

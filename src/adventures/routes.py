from flask import Blueprint

adventures = Blueprint("adventures", __name__)

# The former routes accepted a student ID in the URL without authentication.
# Current learner flows live in ``src.play.routes`` and derive identity from the
# authenticated session, so this blueprint intentionally exposes no routes.


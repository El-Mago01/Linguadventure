"""Reusable authentication, role, and learner-resource access checks."""

from functools import wraps
from typing import Callable

from flask import abort, flash, jsonify, redirect, session, url_for
from flask_login import current_user as flask_login_current_user, logout_user


def _is_authenticated(user) -> bool:
    if getattr(user, "student_id", None) is not None:
        return True
    authenticated = getattr(user, "is_authenticated", None)
    if authenticated is not None:
        return bool(authenticated)
    return False


def _current_user(user_getter: Callable | None):
    return user_getter() if user_getter else flask_login_current_user


def _authentication_failure(api: bool):
    if api:
        return jsonify({"message": "Authentication required"}), 401
    return redirect(url_for("site_landing.index"))


def _inactive_failure(api: bool):
    logout_user()
    session.clear()
    if api:
        return jsonify({"message": "Account is inactive"}), 403
    flash("This account is inactive.", "login_error")
    return redirect(url_for("site_landing.index"))


def active_student_required(
    *,
    api: bool = False,
    user_getter: Callable | None = None,
):
    """Require an authenticated, active student for a route."""

    def decorator(view):
        @wraps(view)
        def protected_view(*args, **kwargs):
            user = _current_user(user_getter)
            if not _is_authenticated(user):
                return _authentication_failure(api)
            if not getattr(user, "is_active", False):
                return _inactive_failure(api)
            return view(*args, **kwargs)

        return protected_view

    return decorator


def admin_required(
    *,
    api: bool = False,
    user_getter: Callable | None = None,
):
    """Require an authenticated, active administrator for a route."""

    def decorator(view):
        @wraps(view)
        def protected_view(*args, **kwargs):
            user = _current_user(user_getter)
            if not _is_authenticated(user):
                return _authentication_failure(api)
            if not getattr(user, "is_active", False):
                return _inactive_failure(api)
            if not getattr(user, "is_admin", False):
                if api:
                    return jsonify({
                        "message": "Administrator access required"
                    }), 403
                abort(403, description="Administrator access required")
            return view(*args, **kwargs)

        return protected_view

    return decorator


def scene_access_failure(
    data_manager,
    user,
    adventure_id: int,
    scene_id: int,
    *,
    api: bool,
):
    """Return an HTTP failure when a learner cannot access a scene."""
    student_id = user.student_id
    adventure_allowed, _reason = (
        data_manager.adventure_access_for_student(
            adventure_id,
            student_id,
            require_reservation=True,
        )
    )
    if (
        not adventure_allowed
        or not data_manager.student_adventure_exists(adventure_id, student_id)
        or not data_manager.scene_exists(adventure_id, scene_id)
    ):
        if api:
            return jsonify({"message": "Scene not found"}), 404
        abort(404, description="Scene not found")
    if not data_manager.scene_is_unlocked(
        adventure_id,
        student_id,
        scene_id,
    ):
        if api:
            return jsonify({"message": "Scene is locked"}), 403
        abort(403, description="Scene is locked")
    return None


def evaluation_access_failure(
    data_manager,
    user,
    adventure_id: int,
    *,
    api: bool,
):
    """Hide missing, unowned, and incomplete learner evaluations."""
    student_adventure, _reason = data_manager.get_student_adventure(
        adventure_id,
        user.student_id,
    )
    if not isinstance(student_adventure, dict) or not student_adventure.get(
        "adventure_completed",
        False,
    ):
        if api:
            return jsonify({"message": "Evaluation not found"}), 404
        abort(404, description="Evaluation not found")
    return None

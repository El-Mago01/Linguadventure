"""
Endpoint	                                    Frontend responsibility
GET /                                           Providing the user with a site-landing screen to log in or register or explore
GET /login

"""


from flask import Blueprint, render_template, jsonify, session
from src.data_manager import DataManager, StudentStorageError
from src.helper_functions import is_valid_email_address
from src.authorization import active_student_required
from werkzeug.security import generate_password_hash, check_password_hash
from flask import request, redirect, url_for, flash
from flask_login import login_user, logout_user, login_required, current_user
import json


site_landing = Blueprint("site_landing", __name__, static_folder="static", template_folder="../templates")
dm = DataManager()


@site_landing.route("/", methods=["GET"])
def index():
    """
    A landing on this route will ask the user to either log on or register as a new student.
    For loging on, the user will need to provide her/his email address and click the logon button.
    :return:
    """
    return render_template("site_landing/index.html", app_name="LinguAdventure")


@site_landing.route("/login", methods=["GET", "POST"])
def login():
    """
    After the user provided her/his email address and clicked login, this route is activated.
    If the provided email address is registered, the user is forwarded to the student_home, with all
    relevant information about progress on adventures take and a possibility to select a new adventure
    or continue an ongoing one.
    :return:
    """

    email = request.form.get("email", "").strip().lower()
    if not is_valid_email_address(email) or not dm.student_exists(email):
        flash("received email is not valid", "login_error")
        return redirect(url_for("site_landing.index"))
    password = request.form.get("password", "")
    student = dm.get_student_object(email)

    if (
            student is None
            or not student.password_hash
            or not check_password_hash(student.password_hash, password)
    ):
        flash("Invalid email address or password.", "login_error")
        return redirect(url_for("site_landing.index"))

    if not student.is_active:
        flash("This account is inactive.", "login_error")
        return redirect(url_for("site_landing.index"))
    login_user(student)

    return render_template("site_landing/student_home.html", student=student)

@site_landing.route("/register", methods=["GET","POST"])
def register():
    """
    When the user clicks to register , the user gets a form. This request is received as a GET request.
    As a result, the user will receive the registration form.

    After the user filled the form this route is activated with a POST request. The received data is analyzed and
    if all is ok, the entry is stored in the DB.
    :return:
    """
    if request.method == "GET":
        return render_template("site_landing/registration.html")
    email = request.form.get("email", "").strip().lower()
    if not is_valid_email_address(email):
        return render_template("site_landing/registration.html", message="Invalid email address")
    password = request.form.get("password", "")

    if not password:
        return render_template("site_landing/registration.html", message="Password is required")
    if len(password) < 8 or len(password) > 128:
        return render_template("site_landing/registration.html", message="Password must be between 12 and 128 characters")

    first_name = request.form.get("first_name")
    last_name = request.form.get("last_name")
<<<<<<< HEAD
    new_student = {
        "password_hash": generate_password_hash(password),
        "first_name": first_name,
        "last_name": last_name,
        "email": email,
        "target_language": request.form.get("target_language"),
        "original_language": request.form.get("original_language"),
        "age": request.form.get("age"),
        "gender": request.form.get("gender"),
        "occupation": request.form.get("occupation"),
        "current_level": request.form.get("current_level")
    }
=======
    new_student = {}
    new_student["password_hash"] = generate_password_hash(password)
    new_student["first_name"] = first_name
    new_student["last_name"] = last_name
    new_student["email"] = email
    new_student["target_language"] = request.form.get("target_language")
    new_student["original_language"] = request.form.get("original_language")
    new_student["age"] = request.form.get("age")
    new_student["gender"] = request.form.get("gender")
    new_student["occupation"] = request.form.get("occupation")
    new_student["current_level"] = request.form.get("current_level")
>>>>>>> refs/remotes/origin/main
    try:
        stored_student = dm.add_student(new_student)
    except StudentStorageError as e:
        return render_template("site_landing/registration.html", message=str(e))
    login_user(stored_student)
    return render_template("site_landing/student_home.html", student=stored_student)

@site_landing.route("/logout", methods=["POST"])
@login_required
def logout():

    """
    After the user clicked logout, this route is activated and the flash is contact to release this user.
    logout_user() removes the Flask-Login authentication information from the session
    :return:
    """

    logout_user()
    return redirect(url_for("site_landing.index"))

# The following Python decorator below:
# @active_student_required(user_getter=lambda: current_user)
# - active_student_required(...) checks that the requester is logged in and has an active student account.
# - user_getter=lambda: current_user passes a function that retrieves Flask-Login’s current_user when the check runs.
# - The lambda delays that lookup until request time, when Flask has an active request context.
#
# It is roughly equivalent to:
#   def my_route():
#     ...
#   my_route = active_student_required(
#       user_getter=lambda: current_user
#   )(my_route)
@site_landing.route("/student_home", methods=["POST", "GET"])
@active_student_required(user_getter=lambda: current_user)
def student_home():
    """
    A confirmed registered student will gain access via this route to the students home page
    :param :
    :return:
    """
    return render_template("site_landing/student_home.html")


@site_landing.route("/view_profile/", methods=["GET"])
@active_student_required(user_getter=lambda: current_user)
def view_profile():
    """
    Student gets the possibility to view her/his profile page and the possibility to click change profile.
    :param :
    :return:
    """

    return render_template("site_landing/student_profile.html")


@site_landing.route("/api/student_profile_data/", methods=["GET"])
@active_student_required(api=True, user_getter=lambda: current_user)
def get_student_profile_data():
    print(f"GET /api/student_profile_data/")
    student_id = current_user.student_id
    student_data = dm.get_student_object(student_id)
    if student_data is None:
        return jsonify({"message": f"Could not fetch data for student_id: {student_id}"})
    serialized_student_data = student_data.serialize()
    print(f"Student data: {json.dumps(serialized_student_data, indent=4)}")
    return jsonify(serialized_student_data)

@site_landing.route("/api/student_profile_data/", methods=["PUT"])
@active_student_required(api=True, user_getter=lambda: current_user)
def put_student_profile_data():
    print(f"PUT /api/student_profile_data/")

    student_id = current_user.student_id
    updated_profile_data = request.json
    update_profile_result, reason = dm.update_student(student_id, updated_profile_data)
    if update_profile_result is None:
        return jsonify({"message": f"Could not update student data for student_id: {student_id}. Reason: {reason}"}), 404
    return "", 204

@site_landing.route("/api/student_profile_data/", methods=["DELETE"])
@active_student_required(api=True, user_getter=lambda: current_user)
def delete_student_profile_data():
    print(f"DELETE /api/student_profile_data/")

    student_id = current_user.student_id
    payload = request.get_json(silent=True) or {}
    current_password = payload.get("password", "")
<<<<<<< HEAD
    # This verifies whether the plain-text password in current_password matches the securely
    # hashed password stored in current_user.password_hash
    # It returns:
    # - True if the password matches.
    # - False if it does not.
=======
>>>>>>> refs/remotes/origin/main
    if not current_password or not check_password_hash(
        current_user.password_hash,
        current_password,
    ):
        return jsonify({"message": "Current password is incorrect"}), 403

    deleted_adventures_for_student, reason = dm.delete_student_adventures(student_id)
    if deleted_adventures_for_student is None:
        return jsonify({"message": f"Could not delete student data for student_id: {student_id}. Reason: {reason}"}), 404

    delete_profile_result, reason = dm.delete_student(student_id)
    if delete_profile_result is None:
        return jsonify({"message": f"Could not delete student data for student_id: {student_id}. Reason: {reason}"}), 404

    logout_user()
    session.clear()
    return "", 204

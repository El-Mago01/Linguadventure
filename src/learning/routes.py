from flask import Blueprint, redirect, url_for

learning = Blueprint("learning", __name__)

@learning.route("/learning_journey", methods=["GET"])
def index():
    """
    The student would like to see how he is progressing in his learning journey
    """
    return redirect(f"{url_for('site_landing.student_home')}#journey")



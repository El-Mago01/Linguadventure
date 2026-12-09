import re
from pathlib import Path
from src.data_manager import DataManager, logging

dm = DataManager()
ADMIN_FILE_PATH = Path(__file__).resolve().parents[1] / ".admin"

def is_valid_email_address(email:str) -> bool:
    """
    This function checks if the given email address is a valid one.
    :param email:
    :return:
    """
    pattern = r"\w+([-+.']\w+)*@\w+([-.]\w+)*\.\w+([-.]\w+)*"
    return re.fullmatch(pattern, email) is not None

def _admin_email_addresses() -> set[str]:
    if not ADMIN_FILE_PATH.is_file():
        return set()
    with ADMIN_FILE_PATH.open("r", encoding="utf-8") as admin_file:
        return {
            line.strip().lower()
            for line in admin_file
            if is_valid_email_address(line.strip().lower())
        }


def check_admin_user(email: str, at_registration: bool = False) -> bool:
    """
    This function checks if this user's email address is located in the .admin file.
    If it is, True is returned, otherwise False. Typically, the client application can then use
    'promote_to_admin' to promote users to admins.
    :param email:
    :return:
    """
    del at_registration  # Kept temporarily for backwards-compatible callers.
    normalized_email = email.strip().lower() if isinstance(email, str) else ""
    if not is_valid_email_address(normalized_email):
        return False
    return normalized_email in _admin_email_addresses()

def promote_admin_users(email:str=""):
    """
    Upon startup of the app, each line within the .admin file is scanned.
    if the line contains an email address, it is checked in the database if
    a student with that email address exists. If it does, it is promoted to admin
    :return:
    """
    del email
    for admin_email in _admin_email_addresses():
        if dm.student_exists(admin_email):
            dm.make_admin(admin_email)
            logging.info(
                f"User with {admin_email} has been promoted to admin"
            )


def promote_to_admin(email):
    """
    promote the user to admin. Promotion takes place based on the user's email address and the listing in the admin file.
    :param email:
    :return:
    """

    if check_admin_user(email):
        if dm.student_exists(email):
            dm.make_admin(email)
            logging.info(f"User with {email} has been promoted to admin")
            return True
    return False





"""Explicit administrator account management commands."""

import click
from flask.cli import with_appcontext

from src.data_manager import DataManager
from src.helper_functions import is_valid_email_address
from src.security_audit import record_admin_action


dm = DataManager()


@click.command("promote-admin")
@click.argument("email")
@with_appcontext
def promote_admin_command(email: str) -> None:
    """Promote one existing learner account to administrator."""
    normalized_email = email.strip().lower()
    target = f"student-email:{normalized_email}"
    if not is_valid_email_address(normalized_email):
        record_admin_action(
            actor_id="cli",
            action="student.promote_admin",
            target=target,
            success=False,
        )
        raise click.ClickException("A valid email address is required")

    student = dm.get_student_object(normalized_email)
    if student is None:
        record_admin_action(
            actor_id="cli",
            action="student.promote_admin",
            target=target,
            success=False,
        )
        raise click.ClickException("No student exists with that email address")

    success = bool(student.is_admin or dm.make_admin(normalized_email))
    record_admin_action(
        actor_id="cli",
        action="student.promote_admin",
        target=f"student:{student.student_id}",
        success=success,
    )
    if not success:
        raise click.ClickException("The student could not be promoted")
    click.echo(f"Promoted {normalized_email} to administrator")

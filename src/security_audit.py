"""Structured security audit events written through application logging."""

import json
import logging


audit_logger = logging.getLogger("security.audit")


def record_admin_action(
    *,
    actor_id: int | str,
    action: str,
    target: str,
    success: bool,
) -> None:
    """Record an administrator mutation without request or secret data."""
    audit_logger.info(json.dumps({
        "action": action,
        "actor_id": actor_id,
        "success": success,
        "target": target,
    }, sort_keys=True))

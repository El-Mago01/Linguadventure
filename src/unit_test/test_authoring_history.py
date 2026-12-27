from __future__ import annotations

from copy import deepcopy
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError


def provenance_payload(**overrides):
    payload = {
        "actor_id": 7,
        "workflow": "creator",
        "operation": "generate_draft",
        "model_name": "gpt-4.1-mini",
        "temperature": 0.3,
        "prompt_identifier": "creator.full-draft.v1",
        "prompt_fingerprint": "a" * 64,
        "request_fingerprint": "b" * 64,
        "result_fingerprint": "c" * 64,
        "issued_at": datetime(2026, 12, 27, 12, 0, tzinfo=UTC),
        "source_content_id": None,
    }
    payload.update(overrides)
    return payload


def revision_payload(number=1, **overrides):
    from src.adventures.authoring_history import canonical_fingerprint

    snapshot = {
        "brief": {"target_locale": "pt-PT"},
        "project": {"outline": {"title": "Bakery clue"}},
        "draft": {"adventure": {"title": "Bakery clue"}},
    }
    payload = {
        "revision_number": number,
        "workflow": "creator",
        "stage": "draft",
        "operation": "generate_draft",
        "snapshot": snapshot,
        "summary": "Generated the complete draft.",
        "changed_fields": ["draft"],
        "administrator_feedback": None,
        "created_at": "2026-12-27T12:00:00Z",
        "parent_revision": number - 1 or None,
        "restored_revision": None,
        "content_fingerprint": canonical_fingerprint(snapshot),
        "provenance": None,
    }
    payload.update(overrides)
    return payload


def history_payload(revisions=None, **overrides):
    revisions = revisions or [revision_payload()]
    payload = {
        "version": 1,
        "workflow": "creator",
        "current_revision": revisions[-1]["revision_number"],
        "revisions": revisions,
    }
    payload.update(overrides)
    return payload


def test_canonical_fingerprint_is_key_order_independent_and_value_sensitive():
    from src.adventures.authoring_history import canonical_fingerprint

    first = {"stage": "draft", "snapshot": {"title": "One", "scenes": [1, 2]}}
    reordered = {"snapshot": {"scenes": [1, 2], "title": "One"}, "stage": "draft"}
    changed = {"stage": "draft", "snapshot": {"title": "Two", "scenes": [1, 2]}}

    assert canonical_fingerprint(first) == canonical_fingerprint(reordered)
    assert canonical_fingerprint(first) != canonical_fingerprint(changed)
    assert len(canonical_fingerprint(first)) == 64


def test_revision_history_requires_consecutive_numbers_and_valid_fingerprints():
    from src.adventures.authoring_history import AuthoringRevisionHistory

    with pytest.raises(ValidationError, match="consecutive"):
        AuthoringRevisionHistory.model_validate(
            history_payload([revision_payload(1), revision_payload(3)])
        )

    altered = revision_payload()
    altered["snapshot"]["draft"]["adventure"]["title"] = "Altered"
    with pytest.raises(ValidationError, match="fingerprint"):
        AuthoringRevisionHistory.model_validate(history_payload([altered]))


def test_revision_history_enforces_workflow_parent_restore_and_100_revision_limit():
    from src.adventures.authoring_history import AuthoringRevisionHistory

    too_many = []
    for number in range(1, 102):
        too_many.append(revision_payload(number))
    with pytest.raises(ValidationError):
        AuthoringRevisionHistory.model_validate(history_payload(too_many))

    wrong_workflow = revision_payload(workflow="localizer")
    with pytest.raises(ValidationError, match="workflow"):
        AuthoringRevisionHistory.model_validate(history_payload([wrong_workflow]))

    invalid_restore = revision_payload(
        operation="restore",
        restored_revision=2,
    )
    with pytest.raises(ValidationError, match="restored revision"):
        AuthoringRevisionHistory.model_validate(history_payload([invalid_restore]))

    wrong_stage = revision_payload(stage="plan")
    with pytest.raises(ValidationError, match="stage"):
        AuthoringRevisionHistory.model_validate(history_payload([wrong_stage]))


def test_signed_provenance_rejects_tampering_and_actor_workflow_or_source_mismatch():
    from src.adventures.authoring_history import (
        AuthoringProvenance,
        ProvenanceError,
        issue_authoring_provenance,
        verify_authoring_provenance,
    )

    issued = issue_authoring_provenance("signing-secret", **provenance_payload())
    verified = verify_authoring_provenance(
        issued,
        "signing-secret",
        actor_id=7,
        workflow="creator",
        source_content_id=None,
    )
    assert verified.result_fingerprint == "c" * 64

    tampered = AuthoringProvenance.model_validate({
        **issued.model_dump(mode="json"),
        "model_name": "different-model",
    })
    with pytest.raises(ProvenanceError, match="altered"):
        verify_authoring_provenance(
            tampered,
            "signing-secret",
            actor_id=7,
            workflow="creator",
            source_content_id=None,
        )

    altered_receipt = AuthoringProvenance.model_validate({
        **issued.model_dump(mode="json"),
        "receipt": issued.receipt + "tampered",
    })
    with pytest.raises(ProvenanceError, match="receipt is invalid"):
        verify_authoring_provenance(
            altered_receipt,
            "signing-secret",
            actor_id=7,
            workflow="creator",
            source_content_id=None,
        )

    for expected in [
        {"actor_id": 8, "workflow": "creator", "source_content_id": None},
        {"actor_id": 7, "workflow": "localizer", "source_content_id": None},
        {
            "actor_id": 7,
            "workflow": "creator",
            "source_content_id": "20000000-0000-4000-8000-000000000001",
        },
    ]:
        with pytest.raises(ProvenanceError):
            verify_authoring_provenance(
                issued,
                "signing-secret",
                **expected,
            )


def test_save_validation_requires_final_project_and_draft_to_match_selected_revision():
    from src.adventures.authoring_history import (
        AuthoringRevisionHistory,
        AuthoringHistoryError,
        validate_history_for_save,
    )

    project = {"outline": {"title": "Bakery clue"}}
    draft = {"adventure": {"title": "Bakery clue"}}
    revision = revision_payload()
    revision["operation"] = "legacy_save"
    revision["stage"] = "saved"
    revision["snapshot"] = {
        "brief": {"target_locale": "pt-PT"},
        "project": project,
        "draft": draft,
    }
    from src.adventures.authoring_history import canonical_fingerprint
    revision["content_fingerprint"] = canonical_fingerprint(revision["snapshot"])
    history = AuthoringRevisionHistory.model_validate(history_payload([revision]))

    validate_history_for_save(
        history,
        project=project,
        draft=draft,
        actor_id=7,
        secret_key="signing-secret",
        workflow="creator",
    )

    changed_draft = deepcopy(draft)
    changed_draft["adventure"]["title"] = "Changed after history"
    with pytest.raises(AuthoringHistoryError, match="selected revision"):
        validate_history_for_save(
            history,
            project=project,
            draft=changed_draft,
            actor_id=7,
            secret_key="signing-secret",
            workflow="creator",
        )

    restored_snapshot = {
        "project": {"outline": {"title": "Forged restoration"}},
        "draft": {"adventure": {"title": "Forged restoration"}},
        "accepted_result": 1,
    }
    restored = revision_payload(
        number=2,
        operation="restore",
        stage="draft",
        snapshot=restored_snapshot,
        restored_revision=1,
        content_fingerprint=canonical_fingerprint(restored_snapshot),
    )
    restored_history = AuthoringRevisionHistory.model_validate(
        history_payload([revision, restored], current_revision=2)
    )
    with pytest.raises(AuthoringHistoryError, match="restore snapshot"):
        validate_history_for_save(
            restored_history,
            project=restored_snapshot["project"],
            draft=restored_snapshot["draft"],
            actor_id=7,
            secret_key="signing-secret",
            workflow="creator",
        )

"""Validated browser-local AI authoring history and signed provenance."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any, Literal, Self
from uuid import UUID

from itsdangerous import BadData, URLSafeSerializer
from pydantic import BaseModel, ConfigDict, Field, model_validator


Workflow = Literal["creator", "localizer"]
Stage = Literal["outline", "plan", "personas", "draft", "saved"]
Operation = Literal[
    "generate_outline",
    "regenerate_outline",
    "apply_plan_refinement",
    "apply_structural_refinement",
    "generate_draft",
    "regenerate_draft",
    "apply_section_refinement",
    "restore",
    "legacy_save",
]
Sha256 = str


class AuthoringHistoryError(ValueError):
    """Revision history is unsafe or does not match the submitted draft."""


class ProvenanceError(AuthoringHistoryError):
    """An authoring provenance receipt is invalid or does not match."""


def _json_value(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
    if isinstance(value, UUID):
        return str(value)
    raise TypeError(f"Unsupported canonical JSON value: {type(value).__name__}")


def canonical_json(value: Any) -> str:
    """Return deterministic, compact JSON for fingerprints and comparisons."""
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=_json_value,
    )


def canonical_fingerprint(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


class HistoryModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class AuthoringProvenance(HistoryModel):
    actor_id: int = Field(ge=1)
    workflow: Workflow
    operation: Operation
    model_name: str = Field(min_length=1, max_length=200)
    temperature: float = Field(ge=0, le=2)
    prompt_identifier: str = Field(min_length=1, max_length=200)
    prompt_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    request_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    result_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    issued_at: datetime
    source_content_id: UUID | None = None
    receipt: str = Field(min_length=1)

    @model_validator(mode="after")
    def timestamp_is_aware(self) -> Self:
        if self.issued_at.tzinfo is None:
            raise ValueError("provenance timestamp must include a timezone")
        return self

    def signed_payload(self) -> dict[str, Any]:
        return self.model_dump(mode="json", exclude={"receipt"})


class AuthoringRevision(HistoryModel):
    revision_number: int = Field(ge=1, le=100)
    workflow: Workflow
    stage: Stage
    operation: Operation
    snapshot: dict[str, Any]
    summary: str = Field(min_length=1, max_length=500)
    changed_fields: list[str] = Field(default_factory=list, max_length=100)
    administrator_feedback: str | None = Field(default=None, max_length=2_000)
    created_at: datetime
    parent_revision: int | None = Field(default=None, ge=1, le=100)
    restored_revision: int | None = Field(default=None, ge=1, le=100)
    content_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    provenance: AuthoringProvenance | None = None

    @model_validator(mode="after")
    def fields_are_consistent(self) -> Self:
        if self.created_at.tzinfo is None:
            raise ValueError("revision timestamp must include a timezone")
        if canonical_fingerprint(self.snapshot) != self.content_fingerprint:
            raise ValueError("revision snapshot fingerprint does not match")
        if self.operation == "restore":
            if self.restored_revision is None:
                raise ValueError("a restore must name its restored revision")
        elif self.restored_revision is not None:
            raise ValueError("only a restore may name a restored revision")
        expected_stage = {
            "generate_outline": "outline" if self.workflow == "creator" else "plan",
            "regenerate_outline": "outline" if self.workflow == "creator" else "plan",
            "apply_plan_refinement": "plan",
            "apply_structural_refinement": (
                "outline" if self.workflow == "creator" else "plan"
            ),
            "generate_draft": "draft",
            "regenerate_draft": "draft",
            "apply_section_refinement": "draft",
        }.get(self.operation)
        if expected_stage is not None and self.stage != expected_stage:
            raise ValueError(
                f"{self.operation} requires the {expected_stage} stage"
            )
        if self.operation == "apply_plan_refinement" and self.workflow != "localizer":
            raise ValueError("plan refinement requires the localizer workflow")
        if self.provenance is not None:
            if self.provenance.workflow != self.workflow:
                raise ValueError("provenance workflow does not match revision")
            if self.provenance.operation != self.operation:
                raise ValueError("provenance operation does not match revision")
        return self


class AuthoringRevisionHistory(HistoryModel):
    version: Literal[1]
    workflow: Workflow
    current_revision: int = Field(ge=1, le=100)
    revisions: list[AuthoringRevision] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def revision_chain_is_valid(self) -> Self:
        expected = list(range(1, len(self.revisions) + 1))
        actual = [revision.revision_number for revision in self.revisions]
        if actual != expected:
            raise ValueError("revision numbers must be consecutive from one")
        if any(revision.workflow != self.workflow for revision in self.revisions):
            raise ValueError("every revision workflow must match the history")
        for revision in self.revisions:
            expected_parent = revision.revision_number - 1 or None
            if revision.parent_revision != expected_parent:
                raise ValueError("revision parent must be the previous revision")
            if (
                revision.restored_revision is not None
                and revision.restored_revision >= revision.revision_number
            ):
                raise ValueError("restored revision must be an earlier revision")
        if self.current_revision != self.revisions[-1].revision_number:
            raise ValueError("current revision must be the final revision")
        return self

    @property
    def selected(self) -> AuthoringRevision:
        return self.revisions[-1]


def _serializer(secret_key: str) -> URLSafeSerializer:
    return URLSafeSerializer(secret_key, salt="linguadventure-authoring-provenance-v1")


def issue_authoring_provenance(
    secret_key: str,
    *,
    actor_id: int,
    workflow: Workflow,
    operation: Operation,
    model_name: str,
    temperature: float,
    prompt_identifier: str,
    prompt_fingerprint: str,
    request_fingerprint: str,
    result_fingerprint: str,
    issued_at: datetime | None = None,
    source_content_id: UUID | str | None = None,
) -> AuthoringProvenance:
    unsigned = {
        "actor_id": actor_id,
        "workflow": workflow,
        "operation": operation,
        "model_name": model_name,
        "temperature": temperature,
        "prompt_identifier": prompt_identifier,
        "prompt_fingerprint": prompt_fingerprint,
        "request_fingerprint": request_fingerprint,
        "result_fingerprint": result_fingerprint,
        "issued_at": issued_at or datetime.now(UTC),
        "source_content_id": source_content_id,
    }
    normalized = AuthoringProvenance.model_validate({
        **unsigned,
        "receipt": "pending",
    }).signed_payload()
    return AuthoringProvenance.model_validate({
        **normalized,
        "receipt": _serializer(secret_key).dumps(normalized),
    })


def verify_authoring_provenance(
    provenance: AuthoringProvenance,
    secret_key: str,
    *,
    actor_id: int,
    workflow: Workflow,
    source_content_id: UUID | str | None,
) -> AuthoringProvenance:
    try:
        signed = _serializer(secret_key).loads(provenance.receipt)
    except BadData as exc:
        raise ProvenanceError("The authoring provenance receipt is invalid") from exc
    if canonical_json(signed) != canonical_json(provenance.signed_payload()):
        raise ProvenanceError("The authoring provenance metadata was altered")
    if provenance.actor_id != actor_id:
        raise ProvenanceError("The authoring provenance actor does not match")
    if provenance.workflow != workflow:
        raise ProvenanceError("The authoring provenance workflow does not match")
    actual_source = str(provenance.source_content_id) if provenance.source_content_id else None
    expected_source = str(source_content_id) if source_content_id else None
    if actual_source != expected_source:
        raise ProvenanceError("The authoring provenance source edition does not match")
    return provenance


def validate_history_for_save(
    history: AuthoringRevisionHistory,
    *,
    project: Any,
    draft: Any,
    actor_id: int,
    secret_key: str,
    workflow: Workflow,
    source_content_id: UUID | str | None = None,
) -> None:
    if history.workflow != workflow:
        raise AuthoringHistoryError("The revision history workflow does not match")
    selected = history.selected
    submitted_project = (
        project.model_dump(mode="json") if isinstance(project, BaseModel) else project
    )
    submitted_draft = (
        draft.model_dump(mode="json") if isinstance(draft, BaseModel) else draft
    )
    if (
        canonical_json(selected.snapshot.get("project"))
        != canonical_json(submitted_project)
        or canonical_json(selected.snapshot.get("draft"))
        != canonical_json(submitted_draft)
    ):
        raise AuthoringHistoryError(
            "The submitted project and draft must match the selected revision"
        )
    for revision in history.revisions:
        if revision.operation == "restore":
            restored = history.revisions[revision.restored_revision - 1]
            for key in ("project", "draft", "state"):
                if canonical_json(revision.snapshot.get(key)) != canonical_json(
                    restored.snapshot.get(key)
                ):
                    raise AuthoringHistoryError(
                        "The restore snapshot does not match the selected revision"
                    )
            continue
        if revision.operation == "legacy_save":
            continue
        if revision.provenance is None:
            raise ProvenanceError("An AI revision is missing signed provenance")
        verify_authoring_provenance(
            revision.provenance,
            secret_key,
            actor_id=actor_id,
            workflow=workflow,
            source_content_id=source_content_id,
        )
        accepted_result = revision.snapshot.get("accepted_result")
        if accepted_result is None:
            raise ProvenanceError(
                "An AI revision is missing its accepted result"
            )
        if (
            canonical_fingerprint(accepted_result)
            != revision.provenance.result_fingerprint
        ):
            raise ProvenanceError(
                "The accepted AI result does not match its provenance receipt"
            )


def legacy_revision_history(
    *,
    workflow: Workflow,
    project: Any,
    draft: Any,
    created_at: datetime | None = None,
) -> AuthoringRevisionHistory:
    snapshot = {
        "project": project.model_dump(mode="json") if isinstance(project, BaseModel) else project,
        "draft": draft.model_dump(mode="json") if isinstance(draft, BaseModel) else draft,
    }
    revision = AuthoringRevision(
        revision_number=1,
        workflow=workflow,
        stage="saved",
        operation="legacy_save",
        snapshot=snapshot,
        summary="Saved by a client without revision provenance.",
        changed_fields=["project", "draft"],
        created_at=created_at or datetime.now(UTC),
        content_fingerprint=canonical_fingerprint(snapshot),
    )
    return AuthoringRevisionHistory(
        version=1,
        workflow=workflow,
        current_revision=1,
        revisions=[revision],
    )

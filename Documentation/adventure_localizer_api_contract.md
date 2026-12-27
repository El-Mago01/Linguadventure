# AI adventure localizer API

MC-7 provides an administrator-only workflow for creating a culturally
localized draft edition from one exact published source adventure. Every API
request supplies the source adventure's portable `content_id`; the server
rebuilds the trusted source snapshot from storage and rejects a stale or
ineligible source before calling a model or writing content.

## Browser workflow

Published rows in Adventure Administration link to
`/admin/adventures/<source_id>/localize`. The page displays the trusted source,
collects the localization brief, reviews plan and draft proposals, requires an
explicit persona decision, and saves only after final approval.

Working state is stored under
`linguadventure_ai_localizer_v1:<source-content-id>`. Changing the brief clears
the plan approval, persona decisions, full draft, and pending proposals.
Applying a structural proposal also clears downstream decisions and returns to
plan review. A successful save clears only that source-specific key.

The workflow shares the creator's browser-local revision system. It records
accepted plan generation/regeneration, applied plan and structural proposals,
draft generation/regeneration, applied scoped proposals, and restores. The
signed `authoring_provenance` returned by every successful AI endpoint also
binds the exact published source `content_id`; failed calls and discarded
proposals are not revisions.

## `POST /api/adventures/<source_id>/localization/outline`

The request contains `source_content_id` and a `LocalizationProject` with a
validated brief, no plan, and no persona decisions. The response contains a
complete `plan` plus trusted `persona_reuse_suggestions`.

## `POST /api/adventures/<source_id>/localization/outline/refine`

The request contains the current plan, no persona decisions, and bounded
administrator feedback. The response is a read-only proposal containing a
summary, server-computed changes, the complete `proposed_plan`, and refreshed
reuse suggestions. The same endpoint supports structural revision from the
full-draft page; applying that proposal is a browser-local decision.

## `POST /api/adventures/<source_id>/localization/draft`

The request contains the approved plan and exactly one reuse-or-create
resolution for every proposed persona. The response is a complete validated
localized draft. Generation does not write adventures, scenes, or personas.

## `POST /api/adventures/<source_id>/localization/draft/refine`

The request contains the current project and draft, feedback, and one scope:

- `{"type": "adventure"}`;
- `{"type": "scene", "key": "<scene-key>"}`; or
- `{"type": "persona", "key": "<new-persona-key>"}`.

The server merges only the selected returned section into a copy, validates
the complete result, and returns a summary, field changes, and
`proposed_draft`. Reused personas cannot be refined. Persona collisions receive
one corrective model retry.

## `POST /api/adventures/<source_id>/localization/save`

The request contains `source_content_id`, the approved complete project, the
current full draft, and optional versioned `revision_history`. Save performs no
model call. It revalidates the source,
target-family availability, plan, persona decisions, reused personas, new
persona names, and complete draft before entering the persistence boundary.

Success returns HTTP 201 with the new adventure ID, created and reused persona
maps, and the ordinary editor redirect URL.

The transaction creates the target adventure as draft version 1 in the source
adventure family and records the exact source `content_id`. A generated persona
mapped from a source persona is created in that persona's family with source
lineage. Additional personas receive new families. An existing target-locale
persona variant must be reused and is never modified. Adventure and persona
image fields are empty for newly created content. Any conflict or storage
failure rolls back personas, adventure, and scenes together.
Revision receipts, source identity, snapshots, and final-draft selection are
validated before persistence. Revision rows participate in the same transaction
and rollback. Older clients that omit history receive one server-created legacy
save revision.

Saved history uses the same administrator-only summary and detail endpoints as
the creator. The ordinary editor is read-only and explains that later manual
changes are not included.

## Conflicts and failures

Any existing target-locale adventure edition in the source family returns HTTP
409 with `code: "target_variant_exists"`, its editor URL, and no model call or
write. Stale or invalid persona selections return HTTP 409 with
`code: "persona_reuse_conflict"`. Invalid projects or drafts return HTTP 400.
Model/provider failures return HTTP 502 without provider details, and storage
failures during save return HTTP 500 after rollback.

Localization model payloads exclude learner identity, CEFR profiles, progress,
evaluations, sessions, and image URLs. Administrator audit records contain
operation identity and success state, not briefs, feedback, or generated
content.

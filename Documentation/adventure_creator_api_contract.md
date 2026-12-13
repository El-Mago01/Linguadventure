# AI adventure creator API

MC-6b exposes an administrator-only structured-outline endpoint. It performs no
adventure or persona database writes.

## `POST /api/adventures/ai/outline`

The request contains canonical `target_locale`, `authoring_locale`, and
`complexity` values plus a premise and/or learning objectives. Setting, tone,
language focus, persona requirements, required and prohibited events, ending,
duration, and preferred scene count are optional. A second request may include
up to three clarification answers, or `use_sensible_defaults: true`.

The response is one of:

- `needs_clarification`, containing one to three questions; or
- `outline_ready`, containing the adventure overview, structural-complexity
  rationale, objectives, persona proposals, scenes, ending, and assumptions.

Persona proposals may contain validated `reuse_candidate_ids`. The canonical
outline remains valid input for the full-draft endpoint. Trusted display names,
roles, and lifecycle states are returned separately in the top-level
`persona_reuse_suggestions` map, keyed by proposal key. The model cannot
introduce arbitrary persona IDs.

Invalid briefs return HTTP 400. Provider failures, malformed structured output,
changed complexity, and invalid persona references return a generic HTTP 502
without provider details. Authentication and administrator failures use the
standard 401 and 403 JSON responses.

## `POST /api/adventures/ai/draft`

The request contains the approved brief and outline plus exactly one explicit
persona resolution for every proposal. A resolution either selects a persisted
persona ID for reuse or requests creation. Reused personas must still exist, be
non-retired, and belong to the brief's target locale.

The response contains the complete adventure overview, generated records for
only the new personas, and the complete ordered scenes. Scene keys and order,
structural complexity, and persona decisions cannot drift from the approved
project. Each scene has one primary persona allowed by its outline entry and
every proposed persona must be used. The endpoint performs no database writes.

Invalid projects return HTTP 400, stale persona choices return HTTP 409, and
provider or structured-output failures return a generic HTTP 502.
Validation responses retain the top-level `message` and also include an
`errors` list with safe field paths, messages, and machine-readable error types.
Rejected requests log only those paths and types, the operation context, and
the administrator ID; authoring text is not logged.

## `POST /api/adventures/ai/draft/save`

The request contains the project and the previously generated full draft. The
server revalidates both without calling the model, then rechecks reused personas.
It stores the new draft personas, draft adventure, and ordered scenes in one
transaction. Existing personas are never changed. Success returns HTTP 201 with
the adventure ID, created and reused persona mappings, and the normal editor
redirect URL. A stale selection returns HTTP 409; a storage failure returns HTTP
500 after rolling the whole transaction back.

The browser stores the working project under
`linguadventure_ai_creator_v1`. It clears that local project only after a
successful save. Duplicate save submission is prevented in the page while the
request is active; MC-6c does not add a persistent idempotency record.
Older browser-local projects that contain nested `reuse_candidates` display
metadata are migrated automatically when the creator page is reloaded.

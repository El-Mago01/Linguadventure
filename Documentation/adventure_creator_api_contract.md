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
introduce arbitrary persona IDs. Reuse suggestions must match the proposed
narrative role and description; a shared locale, nationality, or similar name
is not sufficient.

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
Generated persona full names must be distinct from the target-locale persona
catalog and from the other new personas.

Invalid projects return HTTP 400, stale persona choices return HTTP 409, and
provider or structured-output failures return a generic HTTP 502.
Validation responses retain the top-level `message` and also include an
`errors` list with safe field paths, messages, and machine-readable error types.
Rejected requests log only those paths and types, the operation context, and
the administrator ID; authoring text is not logged.

## `POST /api/adventures/ai/draft/save`

The request contains the project and the previously generated full draft. The
server revalidates both without calling the model, rechecks reused personas, and
rejects new-persona name collisions against the current target-locale catalog.
It stores the new draft personas, draft adventure, and ordered scenes in one
transaction. Existing personas are never changed. Success returns HTTP 201 with
the adventure ID, created and reused persona mappings, and the normal editor
redirect URL. A stale selection returns HTTP 409; a storage failure returns HTTP
500 after rolling the whole transaction back.

## `POST /api/adventures/ai/outline/refine`

The request contains the current approved `project`, full `draft`, and a
required structural feedback string of at most 2,000 characters. The model may
add, remove, reorder, or revise outline scenes and persona proposals, including
their assignments, but must preserve the brief's intrinsic complexity. It
receives trusted target-locale persona context but no learner profile or CEFR
level.

The response contains a short `summary`, server-computed `changes`, the complete
`proposed_outline`, and trusted `persona_reuse_suggestions`. The server validates
outline references, persona usage, reuse IDs, complexity, and that at least one
change exists. The endpoint performs no database writes. Invalid requests
return HTTP 400, stale reused personas HTTP 409, and provider or invalid
proposal failures HTTP 502 with a safe `reason`.

Discarding a browser-local structural proposal leaves the current project
untouched. Applying replaces the outline, clears outline approval, every
persona resolution, the full draft, and all refinement state, then returns the
administrator to Step 3.

## `POST /api/adventures/ai/draft/refine`

The request contains the approved `project`, current `draft`, a required
feedback string of at most 2,000 characters, and one scope:

- `{"type": "adventure"}` for the overview;
- `{"type": "scene", "key": "<scene_key>"}` for one scene; or
- `{"type": "persona", "key": "<proposal_key>"}` for one newly generated
  persona.

The current draft is validated before any model call. The model receives the
complete project and draft for context, but no learner profile or proficiency
level. Reused persona records and the target-locale persona catalog may be
supplied as trusted context and cannot be changed. The structured model response
contains only the selected revised adventure, scene, or persona. The server
merges that section into a copy of the current draft, so the model cannot alter
content outside the selected scope.

The response contains a short `summary`, a server-computed `changes` list with
field path, before value, and after value, and the complete `proposed_draft`.
The server rejects proposals that make no change, alter complexity or stable
identities, collide with an existing persona name, or otherwise violate the
full-draft contract. Refinement performs no database writes. Invalid requests
return HTTP 400, stale reused personas HTTP 409, and provider or invalid
proposal failures HTTP 502. A 502 response includes a safe `reason` explaining
whether structured output or deterministic validation rejected the proposal;
provider internals are never exposed.

For a persona refinement, name validation is scoped to the selected persona so
an older browser-local collision in another new persona does not prevent an
incremental repair. If the selected persona's proposed name conflicts with the
target-locale catalog or another new draft persona, the service automatically
makes one corrective model call with the rejected name. If that call also
collides, no proposal is returned and the safe reason attributes the failure to
the AI rather than asking the administrator to invent a name. Full generation
and final save continue to validate all new persona names together.

The browser stores the working project under
`linguadventure_ai_creator_v1`. It clears that local project only after a
successful save. Duplicate save submission is prevented in the page while the
request is active; MC-6c does not add a persistent idempotency record.
Older browser-local projects that contain nested `reuse_candidates` display
metadata are migrated automatically when the creator page is reloaded.
Active feedback and a pending proposal are also browser-local. While a proposal
is pending, save, regeneration, navigation, and additional refinement are
disabled. The proposal is applied or discarded as a whole.

## Authoring provenance and revision history

Every successful generation or refinement response also contains
`authoring_provenance`. Its signed receipt binds the administrator, creator
workflow, operation, configured model and temperature, prompt identifier and
fingerprint, validated request fingerprint, result fingerprint, and timestamp.
The response does not expose a system prompt or unvalidated model output.

The browser records at most 100 accepted states: outline and draft generation
or regeneration, applied scoped or structural proposals, and restores. Failed
calls, clarification questions, and discarded proposals are not revisions.
The history panel compares each entry with its parent and restores by appending
a new entry; it never deletes later history. A storage-quota failure rejects
the new applied state and retains the prior project. Existing browser projects
are upgraded to one legacy entry whose AI provenance is unavailable.

Final save accepts a versioned `revision_history`. The server verifies canonical
SHA-256 snapshot fingerprints, signed receipts, actor and workflow identity,
accepted result fingerprints, consecutive numbering, and that the submitted
project and final draft match the selected revision. An omitted history is
converted to one server-created legacy save entry for older-client
compatibility. History, adventure, scenes, and new personas commit or roll back
together.

Administrators may read saved history through:

- `GET /api/adventures/<id>/authoring-revisions`; and
- `GET /api/adventures/<id>/authoring-revisions/<number>`.

The normal Adventure Editor shows this history read-only. Manual editor changes
after the AI-assisted save are deliberately outside the revision history.

# AI adventure outline API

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

Persona proposals may contain validated `reuse_candidate_ids`. The API enriches
those IDs with trusted display names, roles, and lifecycle states from the
target-locale catalog. The model cannot introduce arbitrary persona IDs.

Invalid briefs return HTTP 400. Provider failures, malformed structured output,
changed complexity, and invalid persona references return a generic HTTP 502
without provider details. Authentication and administrator failures use the
standard 401 and 403 JSON responses.

The browser stores the working project under
`linguadventure_ai_creator_v1`. Approving an outline only updates that local
project; MC-6c will define the transactional persistence contract.

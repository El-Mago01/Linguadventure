# Authorization and ownership implementation progress

Last updated: 2026-12-09

## Approved scope

- Keep the existing learner/admin boolean role model; all administrators may manage all adventures and personas.
- Public registration must never grant administrator access.
- Stop automatic administrator promotion during application startup. Keep `.admin` untouched and unused.
- Add reusable browser/API authorization guards with consistent 401/403/404 behavior.
- Enforce learner ownership, adventure reservation, scene membership, and scene-unlock rules on the server.
- Restrict adventure evaluations to the current learner's data.
- Retire the unused legacy adventures and wrap-up HTTP routes without deleting their source files.
- Make persona administration a GET route that identifies the administrator from `current_user`.
- Require the learner's current password before profile deletion.
- Add structured file-based audit logging for administrator mutations.
- Do not add administrator access to learner records, a database migration, or CSRF protection in this change.

## Safety constraints

- Do not read or edit `.env` or `.admin`.
- Do not start the application or modify any SQLite database.
- Do not modify generated logs or unrelated dirty files.
- Existing unrelated dirty files at the start of this work: `data/linguadventure.sqlite`, `src/app.log`, and `src/play/session.py`.

## Milestones

- [x] Decisions and permissions approved.
- [x] Read the test-driven-development instructions.
- [x] Captured the initial worktree state and route inventory.
- [x] Add failing authorization/ownership tests and confirm expected failures.
- [x] Implement shared authorization helpers and administrator CLI/audit behavior.
- [x] Harden registration, profile deletion, and administrator routes.
- [x] Enforce adventure/scene/evaluation ownership rules.
- [x] Retire legacy routes and align affected frontend requests.
- [x] Run focused tests, safe full Python/JavaScript suites, and diff checks.

## Resume instructions

Continue with the first unchecked milestone. Before editing, run `git status --short` from the repository root and preserve all unrelated changes listed above. Follow red-green-refactor for each behavior and record test commands/results below.

## Test log

- RED: focused backend suite produced 14 behavior failures; frontend profile test produced one behavior failure.
- GREEN: `30 passed` for the focused backend security files.
- GREEN: `tests/student_profile_frontend.test.mjs` passed.
- GREEN: final safe Python suite: `82 passed`.
- GREEN: all six JavaScript test files passed.
- GREEN: `git diff --check` passed.
- The local `.venv` was used because the documented isolated command references a root `requirements.txt` that is not present in this checkout.

## Completion status

Implementation is complete. No database migration is required. The application was not started and no live database operation was intentionally performed. The pre-existing modified files `data/linguadventure.sqlite`, `src/app.log`, and `src/play/session.py` remain outside this implementation and must not be discarded when committing these changes. Test logging also writes through the existing `app.log` configuration, so the log remains a generated file and should not be committed.

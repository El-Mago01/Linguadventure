# LinguAdventure agent guide

## Scope and project intent

- This file applies to work under `src/`. The Git repository root is `..`.
- LinguAdventure is a Python 3.12+ Flask prototype for story-based spoken-language learning. Learners register, choose multi-scene adventures, converse with AI personas, and receive scene/adventure feedback.
- Preserve the prototype's learning goal and the distinction between story progress, learner progress, and individual conversation sessions.

## Repository map

- `app.py`: Flask app factory and blueprint registration. It points Flask at the repository-level `../templates` and `../static` directories.
- `models.py`: shared Flask-SQLAlchemy models and Flask-Login integration. Core records are `Student`, `Adventure`, `Student_Adventure`, `Scene`, `Session`, `Message`, and `Persona`.
- `data_manager.py`: facade over domain data managers. Student logic lives in `site_landing/data_manager.py`, adventure/persona logic in `adventures/data_manager.py`, and session/message/feedback logic in `play/data_manager.py`.
- `site_landing/`: registration, authentication, profiles, and the learner home page.
- `admin/`: adventure and persona administration routes.
- `play/`: adventure/scene APIs, LangGraph conversation orchestration, state, evaluation, and the emerging audio path.
- `learning/` and `wrapup/`: learning-journey and session-wrap-up views.
- `../templates/`: server-rendered Jinja pages with in-page JavaScript clients. There is no separate frontend build step.
- `../Adventure-schemes/`: sample adventure/persona JSON. `../Documentation/`: design notes and proposed API contracts. `../tests/`: the current test suite.

## Runtime and dependencies

- Work from the repository root unless a command explicitly says otherwise:

  ```bash
  cd ..
  ```

- Dependencies are managed by `uv` using `pyproject.toml` and `uv.lock`. Runtime `langfuse` and the development `pytest` dependency are declared. Run `uv lock --check` after dependency-sensitive changes; do not claim a fresh-environment installation works unless it has been verified separately.
- The intended direct launch command with the existing local environment is:

  ```bash
  PYTHONPATH=. .venv/bin/python src/app.py
  ```

  Starting the app initializes database state and may write logs, so do not use startup as a read-only verification step.

- Required private configuration belongs in the repository-level `.env`. The application reads `FLASK_SECRET_KEY`, `OPENAI_API_KEY`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, and `LANGFUSE_BASE_URL`. Never print, copy, or commit their values.
- The default development database is `../data/linguadventure.sqlite`. Treat all files in `../data/` as stateful user data, not disposable fixtures.

## Testing and verification

- The primary Python and frontend test suites live in `unit_test/`; additional and legacy tests remain in `../tests/`. The configured default Python test path is `src/unit_test`. Include other relevant tests explicitly when their behavior is in scope.
- `pytest` is declared as a development dependency and is available in the existing local `.venv`.
- Importing `app.py` still constructs a module-level Flask application and configures logging, but it no longer creates database tables or promotes administrators. Directly launching `src/app.py` does call `db.create_all()`. Account for these side effects and do not delete, reset, replace, or intentionally migrate database files without explicit user approval.
- Unit tests must not make real OpenAI or Langfuse network calls. Mock those boundaries and use the `create_app(database_uri=...)` factory with an isolated database.
- For a change, run the narrowest relevant tests first, then the full available suite when safe. Always run `git diff --check` and inspect `git diff` before handing off.

## Implementation conventions

- Keep HTTP concerns in blueprint route modules, persistence in the domain data managers, shared schema in `models.py`, and LLM/LangGraph behavior in `play/session.py`.
- Prefer the `DataManager` facade when calling storage operations from routes or orchestration code unless a domain manager is intentionally being tested in isolation.
- When changing an endpoint, inspect its route and its consuming Jinja/JavaScript together. Preserve response keys and status-code behavior unless the task explicitly changes the contract.
- `../Documentation/scene_player_api_contract.md` is explicitly proposed behavior, not proof of implementation. The scene player and learning-journey documents are useful design references, but verify every field and lifecycle rule against `play/routes.py`, `play/session.py`, the data managers, and the templates before relying on them.
- Enforce authentication, admin checks, adventure ownership/reservation, and scene-unlock rules on the server. A hidden or disabled frontend control is not authorization.
- Preserve LangGraph thread isolation: `thread_id` selects in-memory graph state for a conversation. Do not confuse it with persisted SQLAlchemy `Session` records or with Codex/ChatGPT memory.
- Keep structured LLM outputs validated with the existing Pydantic schemas. Treat model output as untrusted input before persisting it or returning it to the browser.
- The repository contains legacy top-level imports alongside `src.*` imports. Avoid unrelated import normalization; for new code, prefer package-qualified `src.*` imports.
- Do not broaden a focused change into cleanup of old templates, logs, experiments, comments, or naming unless requested.

## Product backlog hygiene

- Treat `../Documentation/Product Design/Product Backlog.md` as the canonical product-readiness and multilingual/AI initiative backlog.
- Whenever implementation, verification, a product decision, or an investigation materially changes the known status of a backlog item, update the backlog in the same change. Keep its summary tables, detailed sections, test baseline, documentation caveats, and recommended next step consistent with each other.
- Verify backlog claims against the current owning source and tests; do not copy historical status forward when the implementation has changed.
- Use explicit states such as complete, substantial partial, early partial, missing, or intentionally deferred. Do not mark an item complete until its stated acceptance criteria have been implemented and verified.
- Preserve strategic or operational requirements that cannot be proven from the repository, and label them as decisions or external work rather than silently marking them complete.
- If a task cannot safely include the documentation update, explicitly identify the required backlog change in the final handoff instead of leaving the status silently stale.

## Data and generated-file safety

- Do not expose or modify `.env` or `.admin` contents.
- Do not edit or commit SQLite databases, `*.log`, `__pycache__/`, `.pytest_cache/`, or IDE files as part of normal code work.
- Application startup and some imports can write logs or database state. Check `git status` before and after commands, preserve pre-existing user changes, and report incidental generated changes.
- Do not make live model calls merely to validate wiring. Use mocks or a user-approved manual integration check when external behavior is the subject of the task.

## Definition of done

- The requested behavior is implemented without changing unrelated contracts or user data.
- Relevant automated tests are added or updated and run when the current test environment permits it; otherwise, report the exact dependency or side-effect blocker.
- Backend and template consumers agree on request/response shapes.
- Any materially affected product-backlog status and next-step guidance are updated, or the required documentation follow-up is explicitly reported.
- No secrets, database artifacts, logs, cache files, or unrelated worktree changes are included.

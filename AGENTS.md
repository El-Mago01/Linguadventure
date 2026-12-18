# LinguAdventure repository agent guide

## Scope

- This file applies to the complete repository.
- Work under `src/` must also follow the more detailed `src/AGENTS.md` guide.

## Product backlog hygiene

- Treat `Documentation/Product Design/Product Backlog.md` as the canonical product-readiness and multilingual/AI initiative backlog.
- Whenever implementation, verification, a product decision, or an investigation materially changes a backlog item's known status, update the backlog in the same change.
- Keep summary tables, detailed sections, test baselines, documentation caveats, and the recommended next step mutually consistent and grounded in the current owning source and tests.
- Use explicit states such as complete, substantial partial, early partial, missing, or intentionally deferred. Do not mark an item complete until its stated acceptance criteria have been implemented and verified.
- Preserve strategic, legal, policy, and operational requirements that cannot be proven from the repository. Label them as decisions or external work rather than silently marking them complete.
- If a task cannot safely include the documentation update, explicitly identify the required backlog change in the final handoff instead of leaving the status silently stale.

## Repository safety

- Inspect the worktree before editing and preserve unrelated user changes.
- Do not edit or commit secrets, SQLite databases, logs, generated caches, or uploaded media as part of normal code or documentation work.

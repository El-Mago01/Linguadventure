# LinguAdventure product backlog

Last implementation review: **2026-12-28**

LinguAdventure has progressed from a proof of concept to a strong functional
MVP candidate for local testing and a tightly controlled pilot. The complete
learner loop, multilingual content lifecycle, AI adventure creator, AI
localizer, immutable publishing, and learner feedback flows exist. It is not
yet ready for unrestricted customer deployment: the remaining critical path is
web security, privacy and AI-safety policy, production persistence, durable
conversation state, deployment, and release operations.

The three immediate security findings that originally opened this backlog have
been corrected: public registration cannot grant administrator rights;
profile, learner, and administrator resources have authentication and ownership
guards; and Flask session configuration is separate from the OpenAI key with
debug mode disabled. The product-readiness table below replaces that historical
snapshot with the current source-backed assessment.

The estimates below represent approximate coding-agent tokens, including implementation, tests, and basic documentation. They exclude legal advice, design work, manual penetration testing, cloud costs, and operational work performed outside the repository.

Status meanings:

- 🟢 **Largely complete** — the repository implements and tests the essential
  acceptance criteria; release verification may still be required.
- 🟡 **Substantial partial** — meaningful production-oriented work exists, but
  one or more major acceptance criteria remain.
- 🟠 **Early partial** — a useful foundation exists, but most production work
  remains.
- 🔴 **Missing/blocking** — no production-capable implementation exists yet.
- ⏸ **Deferred** — deliberately outside the current critical path.

## Product-readiness backlog

| Priority | Topic | Impact estimate | Current status | Effort estimate |
|---:|---|---|---|---:|
| P0-1 | Authorization and ownership enforcement | Critical — prevents unauthorized profile access, deletion, and admin takeover | 🟢 Largely complete | 12–18k |
| P0-2 | Configuration, secrets, and session security | Critical — prevents forged sessions and secret exposure | 🟡 Core secret fixes complete; production cookie/config hardening remains | 10–16k |
| P0-3 | CSRF, rate limiting, security headers, and request limits | Critical — prevents forged actions, brute force, and resource exhaustion | 🔴 Missing | 16–24k |
| P0-4 | Privacy, consent, retention, and minors policy | Critical — required for handling profiles, transcripts, evaluations, and possibly audio | 🟠 Account deletion exists; policy and lifecycle controls missing | 22–38k |
| P0-5 | AI safety and educational guardrails | Critical — reduces harmful, inappropriate, misleading, or manipulated AI responses | 🟠 Structured validation and human review exist; runtime text safety missing | 20–32k |
| P0-6 | PostgreSQL, schema migrations, and database constraints | Critical for many users — enables safe concurrent writes and repeatable upgrades | 🟠 SQLite with useful constraints and four explicit migrations | 28–45k |
| P0-7 | Durable multi-worker conversation state | Critical for scaling — conversations must survive restarts and work across servers | 🔴 Active graph state remains in memory | 22–36k |
| P0-8 | Production deployment baseline | Critical — secure HTTPS deployment, production WSGI server, health checks, and controlled configuration | 🔴 Missing | 20–32k |
| P0-9 | Reliable isolated tests and CI pipeline | Critical — prevents broken or unsafe releases | 🟡 461 isolated Python tests and 9 frontend suites; main/release test CI implemented, broader gates remain | 28–45k |
| P1-10 | LLM reliability, retries, timeouts, fallbacks, and cost limits | High — prevents hanging conversations, uncontrolled cost, and poor recovery | 🟠 Image, ordinary-turn, and scene-closure boundaries hardened; primary text flows incomplete | 20–34k |
| P1-11 | Observability, monitoring, and incident response | High — makes production problems detectable and diagnosable | 🟠 Early partial — admin model/coverage view, Langfuse scene traces, logs, and audit events exist; unified usage, monitoring, and alerts missing | 16–26k |
| P1-12 | Backups and disaster recovery | High — protects learner progress and content | 🟠 Verified offline SQLite-plus-images backup/restore complete; scheduling, off-site retention, encryption, monitoring, and production drills remain | 12–20k |
| P1-13 | Production image/audio storage | High — local files do not work reliably across multiple servers | 🟡 Local filesystem | 14–24k |
| P1-14 | Complete account lifecycle | High — verification, password reset, session revocation, and admin MFA | 🟠 Login/profile/deletion exist; verification, reset, revocation, and MFA missing | 22–36k |
| P1-15 | Performance, pagination, caching, and query optimization | High at scale — prevents slow pages and excessive database/AI work | 🔴 Not scale-tested; no pagination or cache strategy | 18–30k |
| P1-16 | Explicit API schemas and service boundaries | High maintainability — prevents frontend/backend contract drift | 🟠 Strong AI contracts; ordinary HTTP APIs remain ad hoc | 20–34k |
| P2-17 | Accessibility, mobile UX, and production audio experience | Medium–High — determines whether the learning experience is broadly usable | 🟠 Responsive/ARIA/browser speech and staged scene-completion UX; backend audio and formal accessibility testing missing | 28–50k |
| P2-18 | Adventure publishing, versioning, and content QA | Medium–High — prevents broken content from affecting active learners | 🟡 Immutable versioning and authoring-readiness gate complete; broader formal QA remains | 18–30k |
| P2-19 | Product analytics, support tools, and operational administration | Medium — supports product decisions and user assistance | 🔴 Missing | 16–28k |
| P2-20 | Billing, subscriptions, and entitlements | Commercial impact — required only for a paid product | 🔴 Missing/optional | 28–45k |

## What each major topic includes

### P0-1: Authorization

- **Implemented:** public registration always creates a learner; administrator
  promotion is an explicit audited CLI operation.
- **Implemented:** reusable browser/API guards protect administrator and active
  learner routes, with server-side reservation, locale, scene-membership,
  unlock, ownership, and completed-evaluation checks.
- **Implemented:** legacy ID-based profile and learner routes are retired;
  profile deletion uses the authenticated learner identity and requires the
  current password.
- **Implemented:** focused authorization, ownership, inactive-account, and
  administrator audit regression tests.
- **Remaining release work:** repeat the route inventory as part of the final
  pre-deployment security review and include it in CI.

### P0-2: Configuration, secrets, and session security

- **Implemented:** `FLASK_SECRET_KEY` is required and cannot equal the OpenAI
  key; debug mode and the reloader are disabled; importing the application no
  longer creates tables or promotes administrators.
- **Implemented:** administrator promotion is available only through the
  explicit `promote-admin` command.
- **Remaining:** secure-cookie configuration, environment-specific settings,
  managed production secrets, key-rotation procedure, proxy-aware settings,
  and production configuration validation.

### P0-3: Request and browser security

- Add CSRF tokens to forms and authenticated JSON mutations.
- Rate-limit login, registration, AI turns, uploads, and administration.
- Add CSP, HSTS, clickjacking, and MIME-sniffing protections.
- Configure maximum JSON, form, and upload sizes.

These controls remain blocking production work. A profile template contains
optional CSRF plumbing, but the application does not yet enforce a general
CSRF policy.

Flask explicitly recommends secure cookie settings, security headers, resource limits, and CSRF protection for cookie-authenticated applications. Flask security guidance (https://flask.palletsprojects.com/en/stable/web-security/) OWASP also recommends CSRF tokens and layered rate limits for login and signup flows. OWASP CSRF guidance (https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html), OWASP anti-automation guidance (https://cheatsheetseries.owasp.org/cheatsheets/Bot_Management_and_Anti-Automation_Cheat_Sheet.html)

### P0-4: Privacy and data lifecycle

You store identity data, learner history, conversation text, AI evaluations, and potentially voice recordings. The product needs:

- A documented purpose and legal basis for every collected field.
- A privacy notice and terms.
- Explicit consent where required.
- Data retention periods.
- Account export, correction, and complete deletion.
- Pseudonymous IDs in AI and observability providers.
- Data-processing agreements and international-transfer review.
- A decision on whether minors may register; if so, appropriate age and parental controls.
- A review of which conversation data is sent to OpenAI and Langfuse.

Password-confirmed account deletion now removes the current learner's profile,
reservations, sessions, and messages. That is an important lifecycle primitive,
but it is not a substitute for the policy, disclosure, export, retention,
processor, and minors work above.

EU guidance requires data minimisation, retention limits, security, transparency, and privacy by design. European Commission GDPR principles (https://commission.europa.eu/law/law-topic/data-protection/information-business-and-organisations/principles-gdpr_en)

OpenAI states that API data is not used for training by default, but abuse-monitoring logs may retain inputs and outputs for up to 30 days unless other approved controls apply. This still needs to be disclosed and reflected in your data design. OpenAI API data controls (https://developers.openai.com/api/docs/guides/your-data?product=service)

### P0-5: AI safety and learning quality

- Moderate learner input and persona output.
- Defend story prompts against prompt injection.
- Prevent sexual, abusive, discriminatory, self-harm, or otherwise inappropriate persona behavior.
- Add stricter policies if minors are allowed.
- Treat CEFR estimates as guidance, not certified assessments.
- Validate all structured model responses before persistence.
- Create automated conversation-quality and story-consistency evaluations.
- Add a learner reporting mechanism and administrator review workflow.
- Version prompts and models so regressions are traceable.

The existing Pydantic output validation is a good starting point, but it does not cover content safety or educational validity.

Current additional foundations include administrator preview before AI-authored
content is stored, draft-only persistence, prompt-level story/safety
constraints, and provider moderation for generated images. Learner and persona
text still need runtime moderation, injection resistance, reporting, review,
and traceable prompt/model policy versions.

### P0-6 and P0-7: Multi-user persistence

The application currently uses SQLite and LangGraph’s InMemorySaver in session.py. For many concurrent users:

- Move application data to managed PostgreSQL.
- Introduce Alembic/Flask-Migrate migrations.
- Add foreign-key rules, indexes, uniqueness constraints, and optimistic locking where needed.
- Move conversation checkpoints to a persistent store such as PostgreSQL or Redis.
- Ensure two application workers can process different learners without losing or mixing state.
- Make scene completion idempotent so retries cannot create duplicate progress.

The current schema has useful locale, lifecycle, version, order, and uniqueness
constraints, plus explicit migrations for session completion timestamps,
expanded locale constraints, AI authoring history, and saved readiness-review
evidence. These are valuable foundations, but they are not yet a managed
PostgreSQL/Alembic migration history. Successful attempts are
persisted; active LangGraph checkpoints remain process-local.

### P0-8: Production deployment

- Run behind Gunicorn or another production WSGI server.
- Containerize the application.
- Use HTTPS and a reverse proxy/load balancer.
- Add /health and /ready checks.
- Separate development, test, staging, and production configuration.
- Use a managed secrets system.
- Automate deployment and rollback.
- Remove the remaining direct-launch `db.create_all()` behavior. Debug mode,
  the reloader, and automatic administrator promotion are already disabled.

Flask explicitly says its built-in development server and debugger must not be used in production. Flask production deployment guidance (https://flask.palletsprojects.com/en/stable/deploying/)

### P0-9: Testing and delivery

The current baseline is now **461 isolated Python tests and 9 frontend test
suites** in the latest local verification. Runtime `langfuse` and development
`pytest` dependencies are declared in `pyproject.toml`. GitHub Actions checks
the lock file, creates a fresh `uv` environment, and runs all Python and
frontend tests for pushes to `main`, published releases, and manual runs. This
materially improves the foundation, but does not replace the remaining release
controls below:

- Add pull-request CI before changes reach `main`.
- Isolated PostgreSQL integration tests.
- CSRF tests and a CI-enforced final authorization route inventory.
- End-to-end registration, login, adventure, retake, evaluation, and deletion tests.
- Keep the existing mocked AI contract tests and add controlled AI evaluation runs.
- Dependency, secret, and static-security scanning.
- Extend the existing focused upgrade tests into a managed migration
  upgrade/rollback suite.
- Load tests for concurrent scene conversations.
- A staging deployment gate.

The CI command includes both `src/unit_test` and the additional tests under
`tests/`. Dependency, security, staging, deployment, and rollback gates remain
outside this test-only workflow.

### P1-11: AI observability and administration

Administrators now have a plain-language **AI models and usage** page. It lists
the configured conversation, authoring, and image models; explains what each
model does; shows whether Langfuse scene-player tracing is configured and
enabled; and summarizes accepted creator/localizer revisions by model,
workflow, and operation. Conversation traces now include stable product and
feature tags plus the configured model name and purpose.

The page deliberately does not claim a combined AI-call, token, cost, or
billing total. Langfuse provides detailed scene-player evidence when enabled;
the local authoring count includes only accepted and saved revisions; and image
generation has audit/error logs without a durable local usage counter. Failed,
discarded, and unsaved authoring calls are therefore absent from the local
summary. Browser speech recognition is identified separately because the
application neither chooses its underlying model nor receives its usage data.

Still remaining are unified request/token/cost accounting, authoring and image
trace coverage, dashboards over time, budgets and anomaly alerts, service
health monitoring, incident notification and ownership, privacy/retention
decisions for prompts and outputs, and tested operational response procedures.

## Multilingual content and AI authoring initiative

This initiative makes target locale a first-class property of adventures and
personas and prepares controlled AI-assisted authoring. The phases use `MC-*`
identifiers so the existing product-readiness priorities do not need to be
renumbered.

| Phase | Activity | Description | Status |
|---:|---|---|---|
| MC-1 | Multilingual content contract | Define locale terminology, family/variant lineage, lifecycle, portable UUID references, the v2 locale-bundle format, and executable validation. | 🟢 Complete |
| MC-2 | Static-content preservation | Update JSON export, generate and validate a v2 bundle for every populated locale, and inspect the result before deleting development data. | 🟢 Complete |
| MC-3 | Locale-aware persistence and clean reset | Recreate the development database with adventure/persona families, localized variants, versions, source relationships, and lifecycle status. No legacy data migration is required. | 🟢 Complete |
| MC-4 | Locale-aware administration and learner selection | Filter administration by locale, expose only same-locale personas to an adventure, enforce the rule server-side, and route learners to suitable content. | 🟢 Complete |
| MC-5 | Catalog and full-application recovery | Back up and restore catalog content, accounts, learner progress, conversations, and managed images. | 🟢 MC-5A–C complete |
| MC-6 | AI adventure creator | Generate structured adventure/persona drafts from locale, intrinsic adventure complexity, learning objectives, scenario, duration, and safety constraints. Adapt persona language to the learner separately, and keep proficiency evaluation blind to both learner level and adventure complexity. Validate, preview, and store drafts through the application data managers before publication. | 🟢 MC-6a–d complete; post-save revision restore intentionally deferred |
| MC-7 | AI converter/localizer | Create related target-locale variants while preserving family lineage, pedagogical intent, narrative roles, and safety rules. Localization is the default; translation is optional. | 🟢 MC-7A–E complete |
| MC-8 | Quality and publishing gates | Add linguistic, CEFR, continuity, safety, provenance, native-speaker review, versioning, and controlled publishing checks. | 🟡 Deterministic authoring readiness and controlled publishing implemented; broader quality evidence remains |

### MC-1: Multilingual content contract

- Register the initial locales `en-GB`, `nl-NL`, `de-DE`, `pt-PT`, `es-ES`, `it-IT`, and `pl-PL`; use `en-GB` as the default authoring locale.
- Keep adventure/persona family identity separate from a locale-specific content identity and optional source identity.
- Store one atomic v2 JSON content bundle per locale, with relative assets alongside it.
- Use portable UUID persona references inside scenes and forbid SQL database IDs in static data.
- Replace the ambiguous scene `language` field with `learning_focus`.
- Treat the executable Pydantic model as authoritative and commit its generated JSON Schema plus a validated `pt-PT` example.
- Make no database, endpoint, or admin-interface change during this phase.

### MC-2: Static-content preservation

- Export the legacy database read-only through a repeatable command-line tool.
- Generate deterministic content, family, and persona-reference UUIDs.
- Produce one validated bundle per populated locale and copy managed images into portable relative asset paths.
- Report unsupported languages, unassigned personas, cross-locale persona reuse, missing assets, derived durations, and bundle-validation failures.
- Preserve the current catalog as `it-IT` and `pt-PT` bundles with a machine-readable export report.
- Require a zero-error export before the database may be recreated in MC-3.

### MC-3: Locale-aware persistence and clean reset

- Added portable UUID identities, explicit adventure/persona families, locale variants, versions, source lineage, slugs, and `draft`/`review`/`published`/`retired` lifecycle status.
- Added stable scene keys and `learning_focus`, with database uniqueness and validation constraints for the new content model.
- Preserved legacy API compatibility by normalizing language names to locale codes and serializing the existing `language` and `is_active` fields from canonical persistence state.
- Protected published content from in-place changes: updates create a new draft version and deletes retire the published variant.
- Added a guarded reset command with checkpoint revalidation, exact-path protection, dry-run mode, explicit confirmation, automatic backup, and empty-schema verification.

### MC-4: Locale-aware administration and learner selection

- Added a canonical locale catalog API and store learner target languages as registered locale codes while still accepting legacy language labels at the boundary.
- Scoped adventure and persona administration by locale and display lifecycle/version metadata in the catalog and editor.
- Require an explicit locale for new personas, lock the locale of existing content editions, and expose only non-retired same-locale personas in the adventure editor.
- Enforce adventure/persona locale agreement, publication state for new reservations, and current-locale access on the server.
- Limit learner discovery to published content in the current locale. When a replacement is published, unstarted reservations move to the current edition; genuinely started learners retain their exact retired edition, sessions, and progress and may continue it. Learning history remains intact across locale changes.
- Preserve the distinction between content lifecycle status and learner progress status in learner-facing data.
- Regenerated and validated the MC-2 checkpoint with 2 bundles, 4 adventures, 10 scenes, 8 personas, 3 derived-duration warnings, and 0 errors.
- Recreated the full development database on 2026-12-11. Immediately after the reset, all account, progress, session, and content tables were empty; the pre-reset database remains in an ignored timestamped backup.

### MC-5: Catalog and full-application backup and restore

- **MC-5A — catalog download without database changes (complete).**
  Administrators can download a `CatalogBackupV1` JSON file from the protected
  `/api/admin/catalog-backup` address. It keeps adventures, personas, scenes,
  languages, versions, publication states, source links, stable references,
  and every current content field. It does not keep the database's internal
  number IDs. Images are included once, even when reused. Digital fingerprints
  show whether content, relationships, or images changed. The application
  checks the complete file before download and records the result in its audit
  log.
- The current development catalog was exported read-only as 8 adventures, 32
  scenes, 16 personas, and 21 distinct managed assets. The validated JSON is
  approximately 7 MB. This verification did not modify the catalog.
- **MC-5B — protected catalog inspection and restore (complete).** Adventure
  Administration accepts catalog JSON files up to 64 MiB and checks them
  without changing application data. It reports safe summary information and
  gives a 15-minute approval code only when the catalog and learner history are
  empty. Restore requires the same file, approval code, and exact confirmation
  text. It checks again that the required tables are empty before writing.
  Stable references, source links, publication states, authored fields, dates,
  scene/persona links, and exact images are preserved. The restored database
  creates its own internal number IDs.
- The database and image changes are completed together. If either part fails,
  all changes from that restore are undone. Existing image files are reused
  only when their contents match exactly. Inspection and restore record their
  results without placing backup contents in the logs. Tests cover permissions,
  file checks, approval-code use, account survival, failure cleanup, and a
  download → restore → download comparison.
- **MC-5C — full application backup and recovery
  (complete).** `linguadventure backup` creates a protected folder named with
  the backup time in UTC (the standard worldwide time). It contains a portable
  catalog JSON and a full application ZIP. The ZIP holds
  a consistent copy of the SQLite database and the adventure/persona images.
  Digital fingerprints protect the file contents. `linguadventure verify` checks safe
  file names and sizes, every fingerprint, the database structure and links,
  record counts, administrator count, and images without showing names or
  conversation text.
- A restore requires the exact `RESTORE FULL APPLICATION` text. The application
  must be stopped first. The command chooses a protected rollback path, checks
  all incoming data, keeps the old database and images in a normal or raw
  rollback ZIP, installs and checks the restored files, and puts the old files
  back if installation fails. Secrets, logs, temporary files, old image
  folders, automatic scheduling, encryption, and off-site storage remain out
  of scope.
- `linguadventure restore` verifies the selected or newest set, handles a
  deleted SQLite target, prompts for the exact confirmation text, and assigns a
  protected rollback path automatically. No manual `PYTHONPATH`, Flask command,
  or database path is required.
- Unavailable backup output directories are reported as controlled CLI errors
  with the resolved path and permission guidance instead of raw tracebacks.
- The server-management guide explains how to practise a restore in a temporary
  copy without changing the real application. It also covers command and
  browser checks, timing, automatic rollback, saved rollback ZIPs, damaged-data
  ZIPs, returning to an earlier backup, and rules for keeping old backups. The
  procedure is documented but has not been proven on a production server;
  approval and a recorded production practice remain P1-12 work.

- The current frontend adventure and persona JSON workflow is the preferred
  prototype solution for reusing authored content. Its form-oriented files
  preserve descriptions, scenes, objectives, and persona traits while making
  the required manual persona reassignment and corrections explicit.
- Frontend imports intentionally create new content identities and families;
  they are authoring templates, not an exact database restore mechanism.
- `CatalogBackupV1` restores catalog content without accounts or learner
  history. `ApplicationBackupV1` restores learner accounts, progress, sessions,
  messages, database identities, catalog content, and managed images.
  Production automation and retention remain P1-12 operational work.
- The historical MC-2 `static_export` command remains a legacy checkpoint tool
  and must not be used on the current schema. `CatalogBackupV1` is deliberately
  separate from that former v2 locale-bundle format.

### MC-6: AI adventure creator

MC-6 is split into independently testable increments:

1. **MC-6a — complexity and evaluation boundary (complete).** Replace the adventure CEFR
   field with the intrinsic values `simple`, `moderate`, and `complex`; expose
   them consistently in administration and learner views; adapt persona
   language from the learner profile; and keep evaluators blind to both the
   profile level and adventure complexity.
2. **MC-6b — authoring brief and outline (complete).** Collect the locale, complexity,
   objectives, premise, constraints, and duration, then generate a reviewable
   outline and persona proposal. The dedicated administrator page supports one
   clarification round, read-only reuse suggestions from the target-locale
   persona catalog, and browser-local approval without database writes.
3. **MC-6c — structured draft (complete).** Resolve every proposed persona by
   explicitly reusing a target-locale persona or creating a new one, generate
   the complete validated adventure, and show a read-only final preview on the
   dedicated creator page. One save transaction creates the adventure, its
   scenes, and any new draft personas before redirecting to the normal editor.
4. **MC-6d — controlled refinement and readiness (complete).** Section-level
   refinement is implemented for the adventure overview, one scene, or one new
   persona at a time. Structural refinement can also add, remove, reorder, or
   reassign scenes and persona proposals, deliberately clearing downstream
   persona choices and draft content when applied. The administrator reviews a
   validated before/after proposal and applies or discards it. Shared creator
   and localizer revision history, pre-save restore, signed provenance, atomic
   history persistence, migration, backups, and read-only editor history are
   implemented. Post-save restore is intentionally deferred. The ordinary
   editor now reports server-owned objective checks, requires a written reason
   for each subjective warning, rejects stale reports, and atomically saves the
   evidence while moving `draft` to `review`. Editing review content returns it
   to draft, and only review content can be published.

Adventure complexity compares adventures with each other. It describes the
story and task structure—such as the number of dependencies, ambiguity,
coordination, and reasoning required—and is not personalized to a learner.
The learner's current CEFR level is used only to help the persona choose
appropriate language. Evaluators infer proficiency solely from the observed
conversation, without receiving either that profile value or the adventure's
complexity label.

### MC-7: AI adventure localizer

MC-7 is complete as five independently validated increments:

1. **MC-7A — trusted source preparation.** Published sources are rebuilt from
   database-backed adventure, scene, and persona records. Exact content
   identity, different target locale, source completeness, and target-family
   conflicts are enforced before any model call.
2. **MC-7B — localization planning.** Administrators generate and refine a
   complete cultural-localization plan containing preserved elements,
   adaptations, persona mappings, scene mappings, assumptions, and a proposed
   outline. Plan proposals remain read-only until applied in the browser.
3. **MC-7C — localized full draft.** A resolved reuse-or-create decision is
   required for every proposed persona before generating the complete target
   adventure, new personas, and ordered scenes.
4. **MC-7D — controlled draft refinement.** Adventure, scene, and newly
   generated persona sections can be refined individually. The server merges
   only the selected section, validates the complete proposed draft, computes
   diffs, and performs one corrective retry for persona-name collisions.
5. **MC-7E — administrator workflow and persistence.** Published adventures
   expose a dedicated localization page with source-specific browser-local
   state, plan and draft proposal review, structural reset behavior, persona
   decisions, and final save. A sole valid persona choice is selected
   automatically; multiple valid reuse-or-create choices still require an
   explicit administrator decision. Saving atomically creates a related draft
   adventure, mapped persona variants, additional persona families, and ordered
   scenes while preserving source lineage and leaving reused content unchanged.

Localization remains cultural adaptation rather than literal translation.
Source images are never copied: reused target personas retain their existing
portraits, while new personas and localized adventures begin with empty image
fields for later work in the ordinary editors. Native-speaker review and
broader automated linguistic, continuity, and safety evidence remain future
quality work. Deterministic authoring readiness, immutable versioning, and
controlled publishing are implemented.
Trusted source preparation also preserves legacy published descriptions up to
2,000 characters, so portable pre-MC-7 content is not incorrectly rejected as
incomplete merely because it exceeds the newer generated-draft description
limit.
All localization planning, generation, and refinement prompts now share one
field-level language contract: administrator-facing adventure, persona, scene,
mapping, safety, and descriptive metadata uses the authoring locale; only
learner-visible vocabulary and exact dialogue/example utterances use the target
locale. Culturally appropriate names and places remain authentic without
changing the language of their surrounding descriptive prose.

### MC-8: Quality and publishing gates

MC-8 is now a substantial partial rather than wholly planned:

- **Implemented:** explicit `draft`, `review`, `published`, and `retired`
  lifecycle states; family and content identities; immutable published
  adventure and persona editions; draft-version creation on published edits;
  controlled publish/retire actions; current-locale discovery; and preservation
  of genuine learner progress on an exact retired edition.
- **Implemented:** AI creator and localizer output is schema-validated,
  administrator-reviewed, and saved as draft. Source lineage and locale-family
  conflicts are checked before localization persistence.
- **Implemented:** accepted AI authoring states have signed prompt/model/result
  provenance, canonical revision fingerprints, atomic persistence, and a
  read-only saved-history view.
- **Implemented:** the server recomputes readiness from saved content, reports
  structural blockers and explicit human-review warnings, requires written
  warning acceptance, rejects stale reports, stores submission evidence, and
  enforces `draft → review → published`. Content edits from review return the
  edition to draft.
- **Remaining:** prompt and model provenance for non-authoring AI paths, automated
  linguistic/CEFR/continuity/safety evaluation, native-speaker review state and
  sign-off, richer quality evidence in the publish action, and a release/audit view
  that explains why an edition is safe to publish.

Publishing must not be treated as the quality gate merely because lifecycle
versioning exists. The remaining MC-8 checks should become explicit server-side
preconditions rather than administrator convention.

## Current MVP readiness snapshot

### Functional product capability

- Learners can register, authenticate, select locale-appropriate published
  adventures, progress through ordered scenes, converse with personas, retake
  scenes, receive scene/adventure evaluation, and review their learning journey.
- Scene completion now classifies the learner contribution before generating a
  response. Successful turns receive a validated declarative persona closure
  that is included in evaluation and persistence; question-like output is
  corrected once and then replaced by a target-locale fallback. The final reply
  and audio remain visible above distinct scene/adventure notices, and detailed
  feedback opens only on explicit learner action.
- Ordinary persona turns now use a synchronous response contract. A persona may
  narrate checking, searching, calling, or investigating only when it provides
  the outcome in the same response. Structured `deferred` responses and
  locale-aware wait-only final clauses trigger one corrective retry; a repeated
  violation returns a target-locale prompt that hands control back to the
  learner without inventing an outcome.
- A turn-limit ending is an unsuccessful temporary attempt: it receives a
  neutral closing and retry-oriented feedback, returns `attempt_ended: true`
  with `scene_completed: false`, does not persist success or unlock progress,
  and presents a Retake action.
- Administrators can manage locale-aware personas and immutable adventure
  editions, generate images, create AI-assisted adventures, culturally localize
  published adventures, refine proposals, save validated drafts, resolve a
  deterministic readiness report, and submit reviewed evidence before
  publishing.
- This is sufficient for local product discovery and a tightly controlled pilot
  where operators accept single-process limitations and manually supervise
  content and users.

### Public deployment decision

The repository is **not ready for unrestricted customer deployment**. The
blocking path is P0-2/P0-3 security hardening, P0-4 privacy and age decisions,
P0-5 runtime AI safety, P0-6 PostgreSQL and managed migrations, P0-7 durable
conversation state, P0-8 production deployment, and the remaining P0-9
security/release gates.

### Documentation consistency review

The previously listed inconsistencies are resolved:

- The README now distinguishes Portuguese as the first target from the current
  registered target locales, including Filipino (`fil-PH`).
- The multilingual design now uses the implemented replacement rule: unstarted
  reservations move to the replacement, while genuinely started progress stays
  on its exact retired edition.
- The Langfuse guide now records the declared `langfuse` and `pytest`
  dependencies and the currently locked versions.
- The legacy MC-2 exporter remains explicitly labelled as a historical,
  pre-MC-3 tool that must not be used for current-schema recovery. Current
  recovery uses `CatalogBackupV1` or `ApplicationBackupV1`.

### Reset and legacy-data decision

The MC-2 checkpoint enabled the completed MC-3 development-database reset. For
the prototype, frontend JSON import/export provides practical authoring-template
reuse with manual correction, `CatalogBackupV1` provides portable catalog
recovery, and `ApplicationBackupV1` packages SQLite plus managed images for
guarded offline persisted-state recovery. Automated static reseeding remains
optional future infrastructure.

## Overall estimate

- Security and public-beta foundation, P0: approximately 178–286k tokens
- Reliable scalable product foundation, P0 + P1: approximately 300–490k tokens
- Complete product backlog including P2: approximately 390–643k tokens

A sensible implementation order from the current baseline is:

1. **Security perimeter:** finish P0-2 and P0-3 with production cookie
   settings, CSRF, layered rate limits, security headers, request limits, and
   environment-specific configuration.
2. **Policy and AI-safety gate:** decide privacy, retention, age/minors,
   processor disclosure, moderation, prompt-injection, reporting, and
   educational-quality requirements before inviting external learners.
3. **Production persistence:** move to PostgreSQL with Alembic-managed
   migrations, concurrency constraints, indexes, and verified upgrade/rollback
   tests.
4. **Durable conversations:** replace `InMemorySaver`, verify multi-worker
   learner isolation, and make completion/retry operations idempotent.
5. **Delivery foundation:** add a production WSGI/container baseline,
   health/readiness endpoints, managed secrets, CI security/test gates, staging,
   backup/restore verification, deployment, and rollback.
6. **Controlled beta:** perform accessibility, privacy, security, content, and
   operational acceptance checks before inviting a small external cohort.
7. **Operational scale:** complete P1 reliability and storage work, then invest
   further in production audio, analytics/support, and optional billing.

The codebase does not need to be discarded. The existing Flask/SQLAlchemy structure, learner flows, admin tools, 
structured AI outputs, and alignment tests can be evolved into the product foundation.

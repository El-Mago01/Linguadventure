Most importantly, I found three immediate security issues:

- If .admin exists, registration currently makes every new registrant an administrator because the email is not checked in helper_functions.py.
- Profile routes and /delete_user/<id> lack authentication/ownership protection in routes.py.
- The Flask session secret is overwritten with the OpenAI API key, while the development debugger is enabled in app.py.

These should be corrected even before a small external test.

The estimates below represent approximate coding-agent tokens, including implementation, tests, and basic documentation. They exclude legal advice, design work, manual penetration testing, cloud costs, and operational work performed outside the repository.

## Product-readiness backlog

| Priority | Topic | Impact estimate | Current status | Effort estimate |
|---:|---|---|---|---:|
| P0-1 | Authorization and ownership enforcement | Critical — prevents unauthorized profile access, deletion, and admin takeover | 🔴 Critical gaps | 12–18k |
| P0-2 | Configuration, secrets, and session security | Critical — prevents forged sessions and secret exposure | 🔴 Unsafe configuration | 10–16k |
| P0-3 | CSRF, rate limiting, security headers, and request limits | Critical — prevents forged actions, brute force, and resource exhaustion | 🔴 Missing | 16–24k |
| P0-4 | Privacy, consent, retention, and minors policy | Critical — required for handling profiles, transcripts, evaluations, and possibly audio | 🔴 Missing | 22–38k |
| P0-5 | AI safety and educational guardrails | Critical — reduces harmful, inappropriate, misleading, or manipulated AI responses | 🟠 Partial | 20–32k |
| P0-6 | PostgreSQL, schema migrations, and database constraints | Critical for many users — enables safe concurrent writes and repeatable upgrades | 🟡 SQLite POC | 28–45k |
| P0-7 | Durable multi-worker conversation state | Critical for scaling — conversations must survive restarts and work across servers | 🟡 In-memory only | 22–36k |
| P0-8 | Production deployment baseline | Critical — secure HTTPS deployment, production WSGI server, health checks, and controlled configuration | 🔴 Missing | 20–32k |
| P0-9 | Reliable isolated tests and CI pipeline | Critical — prevents broken or unsafe releases | 🟠 Partial | 28–45k |
| P1-10 | LLM reliability, retries, timeouts, fallbacks, and cost limits | High — prevents hanging conversations, uncontrolled cost, and poor recovery | 🟠 Partial | 20–34k |
| P1-11 | Observability, monitoring, and incident response | High — makes production problems detectable and diagnosable | 🟠 Partial | 16–26k |
| P1-12 | Backups and disaster recovery | High — protects learner progress and content | 🔴 Missing | 12–20k |
| P1-13 | Production image/audio storage | High — local files do not work reliably across multiple servers | 🟡 Local filesystem | 14–24k |
| P1-14 | Complete account lifecycle | High — verification, password reset, session revocation, and admin MFA | 🟠 Basic login only | 22–36k |
| P1-15 | Performance, pagination, caching, and query optimization | High at scale — prevents slow pages and excessive database/AI work | 🟠 Not scale-tested | 18–30k |
| P1-16 | Explicit API schemas and service boundaries | High maintainability — prevents frontend/backend contract drift | 🟠 Partial | 20–34k |
| P2-17 | Accessibility, mobile UX, and production audio experience | Medium–High — determines whether the learning experience is broadly usable | 🟠 Partial/experimental | 28–50k |
| P2-18 | Adventure publishing, versioning, and content QA | Medium–High — prevents broken content from affecting active learners | 🟠 Basic CRUD only | 18–30k |
| P2-19 | Product analytics, support tools, and operational administration | Medium — supports product decisions and user assistance | 🔴 Missing | 16–28k |
| P2-20 | Billing, subscriptions, and entitlements | Commercial impact — required only for a paid product | 🔴 Missing/optional | 28–45k |

## What each major topic includes

### P0-1: Authorization

- Fix the registration-time admin escalation.
- Require login on every learner page and API.
- Verify that the current user owns the requested profile, adventure progress, session, and evaluation.
- Remove or secure /delete_user/<id>.
- Use consistent 401, 403, and 404 responses.
- Add authorization regression tests for every sensitive endpoint.

### P0-2 and P0-3: Web security

- Keep FLASK_SECRET_KEY completely separate from OPENAI_API_KEY.
- Fail startup when required configuration is missing.
- Rotate any key that may have been used for more than one purpose.
- Secure cookies with Secure, HttpOnly, and SameSite.
- Add CSRF tokens to forms and authenticated JSON mutations.
- Rate-limit login, registration, AI turns, uploads, and administration.
- Add CSP, HSTS, clickjacking, and MIME-sniffing protections.
- Configure maximum JSON, form, and upload sizes.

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

### P0-6 and P0-7: Multi-user persistence

The application currently uses SQLite and LangGraph’s InMemorySaver in session.py. For many concurrent users:

- Move application data to managed PostgreSQL.
- Introduce Alembic/Flask-Migrate migrations.
- Add foreign-key rules, indexes, uniqueness constraints, and optimistic locking where needed.
- Move conversation checkpoints to a persistent store such as PostgreSQL or Redis.
- Ensure two application workers can process different learners without losing or mixing state.
- Make scene completion idempotent so retries cannot create duplicate progress.

### P0-8: Production deployment

- Run behind Gunicorn or another production WSGI server.
- Containerize the application.
- Use HTTPS and a reverse proxy/load balancer.
- Add /health and /ready checks.
- Separate development, test, staging, and production configuration.
- Use a managed secrets system.
- Automate deployment and rollback.
- Disable debug mode, reloader, startup db.create_all(), and automatic admin promotion.

Flask explicitly says its built-in development server and debugger must not be used in production. Flask production deployment guidance (https://flask.palletsprojects.com/en/stable/deploying/)

### P0-9: Testing and delivery

The current 51 isolated Python tests and five browser test files are a valuable base. Product readiness still requires:

- A CI pipeline for every change.
- Isolated PostgreSQL integration tests.
- Authorization and CSRF tests.
- End-to-end registration, login, adventure, retake, evaluation, and deletion tests.
- Mocked AI contract tests plus controlled AI evaluation runs.
- Dependency, secret, and static-security scanning.
- Migration upgrade/rollback tests.
- Load tests for concurrent scene conversations.
- A staging deployment gate.

The current root tests still have database and import side effects, and pyproject.toml does not declare every runtime/test dependency.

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
| MC-5 | Optional v2 import/export and static reseeding | If operational scale requires it, import locale bundles atomically, map portable references to SQL IDs, export portable bundles, and reseed an environment. This is optional infrastructure rather than a prerequisite for AI authoring. | ⏸ Optional / deferred |
| MC-6 | AI adventure creator | Generate structured adventure/persona drafts from locale, intrinsic adventure complexity, learning objectives, scenario, duration, and safety constraints. Adapt persona language to the learner separately, and keep proficiency evaluation blind to both learner level and adventure complexity. Validate, preview, and store drafts through the application data managers before publication. | 🟡 MC-6a and MC-6b complete; later increments planned independently of MC-5 |
| MC-7 | AI converter/localizer | Create related target-locale variants while preserving family lineage, pedagogical intent, narrative roles, and safety rules. Localization is the default; translation is optional. | ⚪ Planned after MC-6 |
| MC-8 | Quality and publishing gates | Add linguistic, CEFR, continuity, safety, provenance, native-speaker review, versioning, and controlled publishing checks. | ⚪ Planned alongside MC-6/MC-7 |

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
- Limit learner discovery to published content in the current locale. Continue lists include the learner's exact reserved editions in that locale, including retired editions, while learning history remains intact across locale changes.
- Preserve the distinction between content lifecycle status and learner progress status in learner-facing data.
- Regenerated and validated the MC-2 checkpoint with 2 bundles, 4 adventures, 10 scenes, 8 personas, 3 derived-duration warnings, and 0 errors.
- Recreated the full development database on 2026-12-11. Immediately after the reset, all account, progress, session, and content tables were empty; the pre-reset database remains in an ignored timestamped backup.

### MC-5: Optional v2 import/export and static reseeding

- The current frontend adventure and persona JSON workflow is the preferred
  prototype solution for reusing authored content. Its form-oriented files
  preserve descriptions, scenes, objectives, and persona traits while making
  the required manual persona reassignment and corrections explicit.
- Frontend imports intentionally create new content identities and families;
  they are authoring templates, not an exact database restore mechanism.
- Exact operational backup currently means preserving the SQLite database and
  the managed adventure/persona image directories together.
- A generic v2 importer/exporter is not required before MC-6 or MC-7. AI drafts
  may be validated with the existing structured contract, previewed in the
  administration interface, and persisted through dedicated application
  services that deliberately set family and source lineage.
- Reconsider MC-5 when multiple deployment environments, a large catalog,
  automated catalog deployment, version-controlled static content, or bulk
  cross-installation transfer makes manual correction impractical.
- If implemented later, the current-schema exporter must preserve existing
  portable identities and version metadata. The MC-2 `static_export` command
  remains a legacy checkpoint tool and must not be used on the current schema.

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
4. **MC-6d — controlled refinement and readiness (in progress).** Section-level
   refinement is implemented for the adventure overview, one scene, or one new
   persona at a time. Structural refinement can also add, remove, reorder, or
   reassign scenes and persona proposals, deliberately clearing downstream
   persona choices and draft content when applied. The administrator reviews a
   validated before/after proposal and applies or discards it. Authoring
   revisions, undo, deterministic readiness checks, provenance, and the
   transition from draft to review remain.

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
3. **MC-7C — localized full draft.** Explicit reuse-or-create decisions are
   required for every proposed persona before generating the complete target
   adventure, new personas, and ordered scenes.
4. **MC-7D — controlled draft refinement.** Adventure, scene, and newly
   generated persona sections can be refined individually. The server merges
   only the selected section, validates the complete proposed draft, computes
   diffs, and performs one corrective retry for persona-name collisions.
5. **MC-7E — administrator workflow and persistence.** Published adventures
   expose a dedicated localization page with source-specific browser-local
   state, plan and draft proposal review, structural reset behavior, persona
   decisions, and final save. Saving atomically creates a related draft
   adventure, mapped persona variants, additional persona families, and
   ordered scenes while preserving source lineage and leaving reused content
   unchanged.

Localization remains cultural adaptation rather than literal translation.
Source images are never copied: reused target personas retain their existing
portraits, while new personas and localized adventures begin with empty image
fields for later work in the ordinary editors. Native-speaker review,
readiness gates, prompt/model provenance persistence, and publishing remain
future quality work.

### Reset and legacy-data decision

The MC-2 checkpoint enabled the completed MC-3 development-database reset. For
the prototype, frontend JSON import/export now provides practical content reuse
with manual correction, while an exact recovery copy consists of SQLite plus
the managed image directories. Full v2 catalog import/export and automated
static reseeding remain optional future infrastructure.

## Overall estimate

- Security and public-beta foundation, P0: approximately 178–286k tokens
- Reliable scalable product foundation, P0 + P1: approximately 300–490k tokens
- Complete product backlog including P2: approximately 390–643k tokens

A sensible implementation order is:

1. Fix P0-1 through P0-3 immediately.
2. Decide privacy, age policy, and AI-safety requirements before expanding data collection.
3. Move to PostgreSQL and durable conversation storage.
4. Establish deployment and CI.
5. Invite a small controlled beta.
6. Add P1 operational reliability.
7. Only then invest heavily in audio, analytics, publishing workflows, and billing.

The codebase does not need to be discarded. The existing Flask/SQLAlchemy structure, learner flows, admin tools, 
structured AI outputs, and alignment tests can be evolved into the product foundation.

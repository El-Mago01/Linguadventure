# Multilingual content and AI authoring

## Introduction

The key idea is that a “family” represents one conceptual character or story, while the related adventure/persona rows represent concrete language-specific versions of that concept.

For example:

AdventureFamily: “A coffee-shop encounter”
├── Portuguese adventure, pt-PT, version 1, published
│   └── Scene → Miguel, pt-PT
└── English adventure, en-GB, version 1, draft
    └── Scene → John, en-GB

PersonaFamily: “Friendly café owner”
├── Miguel, pt-PT, version 1, published
└── John, en-GB, version 1, draft
    source_content_id → Miguel’s content_id

Miguel and John are not translations of the same database row. They are separate persona variants connected by a shared family_id.

## Why families exist

Without families, converting an adventure from Portuguese to English would create an unrelated new adventure. LinguAdventure would have no way to know that they represent the same underlying story.

Families make it possible to say:

- These adventures are different localized editions of the same story.
- These personas perform the same narrative role in different cultures.
- This English edition originated from that Portuguese edition.
- These versions belong to one conceptual work.
- Learner progress still belongs to the exact edition the learner selected.

An AdventureFamily groups adventure editions. A PersonaFamily groups persona variants. They are separate structures: an adventure family does not contain persona families directly. Scenes connect a specific adventure edition to specific persona variants.

## Purpose

LinguAdventure stores each adventure and persona for one target locale. Related
locale editions remain connected through stable family identities so that a
future creator or converter can localize a story without treating the result as
unrelated content.

For example, a Portuguese persona named Miguel and an English persona named
John can share one persona family. They retain the same narrative function and
core traits while their names, cultural background, speech, and local details
are adapted for their respective locales.

## Terminology

- **Target locale:** The language variety the learner practises and the persona
  speaks, such as `pt-PT` or `en-GB`.
- **Authoring locale:** The language used for administrative descriptions,
  structured generation instructions, and prompts. It defaults to `en-GB`.
- **Adventure family:** The stable identity shared by localized editions of the
  same adventure concept.
- **Adventure edition:** One version of an adventure for one target locale.
- **Persona family:** The stable identity shared by culturally related persona
  variants.
- **Persona variant:** One localized persona record for one target locale.
- **Translation:** Retains people, setting, and story while changing the target
  language.
- **Localization:** Adapts names, places, culture, vocabulary, and persona
  details while preserving pedagogical and narrative intent. Localization is
  the converter default.

The learner interface language is separate from target and authoring locales
and is outside this initiative.

## Initial locale registry

| Code | Display name |
|---|---|
| `en-GB` | English (United Kingdom) |
| `nl-NL` | Dutch (Netherlands) |
| `de-DE` | German (Germany) |
| `pt-PT` | Portuguese (Portugal) |
| `es-ES` | Spanish (Spain) |
| `it-IT` | Italian (Italy) |
| `pl-PL` | Polish (Poland) |

Locale codes use canonical language-region casing. New variants such as
`pt-BR` or `en-US` require an explicit registry and contract update.

## Identity, lineage, and lifecycle

Portable content uses UUIDs rather than SQL database IDs:

- `content_id` identifies a particular localized variant.
- `family_id` connects related locale variants.
- `source_content_id` optionally records the variant from which content was
  translated or localized. Its source may live in another locale bundle.
- `version` starts at 1 and increases for a new edition.

The lifecycle states are `draft`, `review`, `published`, and `retired`.
Published editions used by learners are versioned rather than overwritten.
Story progress, learner progress, and conversation sessions remain attached to
the exact adventure edition originally selected.

## Version 2 locale bundle

The database remains the runtime source of truth. JSON locale bundles define a
portable seed and interchange format that may be used later if deployment or
catalog scale justifies a generic importer/exporter. One bundle is organized
per locale:

```text
Adventure-schemes/v2/<locale>/
├── content.json
└── assets/
```

`content.json` contains `schema_version`, `bundle_version`, `target_locale`,
`authoring_locale`, the locale persona catalog, and its adventures. A scene
references a persona by portable UUID in `persona_ref`; it never contains a SQL
`persona_id`.

The executable Pydantic contract in `src/adventures/content_contract.py` is the
source of truth. The generated JSON Schema is stored at
`Adventure-schemes/schemas/v2/locale-bundle.schema.json`.

Contract rules include:

- All personas and adventures match their bundle target locale.
- Adventure authoring locales match the bundle authoring locale. (i.e. the language in which the jsons are provided)
- Content UUIDs, content slugs, and scene keys are unique in their scopes.
- Every scene persona reference resolves inside the same locale bundle.
- Adventures contain between 1 and 30 scenes.
- `learning_focus` replaces the ambiguous legacy scene field `language`.
- `minutes` is an integer from 1 through 120.
- Optional assets use relative paths below `assets/`; URLs, embedded data,
  absolute paths, and parent traversal are invalid.
- Unknown properties are invalid, which prevents accidental database IDs or
  misspelled fields from being preserved.

## Historical data reset and static-content checkpoint

There were no real learner records to migrate. Before the completed MC-3 reset,
the project used this sequence:

1. Update export to build v2 locale bundles from the current content.
2. Generate one bundle for each populated locale.
3. Validate every bundle with the executable contract.
4. Preserve and inspect the validated bundles.
5. Only then recreate the database.

The reset did not add a permanent legacy JSON importer. Existing backups could
be loaded into the prototype if necessary before taking the preservation
snapshot.

The historical preservation snapshot was generated from the legacy schema with:

```bash
PYTHONPATH=. .venv/bin/python -m src.adventures.static_export
```

The exporter opens SQLite in read-only mode, validates every generated bundle,
copies managed images into bundle-relative asset paths, and writes
`Adventure-schemes/v2/export-report.json`. It expects the pre-MC-3 schema and
must not be run against the current database. A future current-schema exporter,
if required, belongs to optional MC-5 work.

## MC-3 locale-aware persistence

The runtime database now stores portable `content_id` UUIDs and explicit
adventure/persona family UUIDs alongside internal SQL IDs. Each localized
variant stores its slug, target locale, optional source content identity,
version, and lifecycle status; adventures also store their authoring locale.
Scenes store a stable key and `learning_focus` and remain attached to one exact
adventure version.

Draft and review variants may be edited in place. Updating published or retired
content creates a new draft version in the same family, leaving learner
progress and conversation sessions attached to the original edition. Deleting
published content retires it, and referenced personas cannot be deleted.

Legacy language-name payloads remain accepted at compatibility boundaries and
are normalized to registered locale codes. Existing clients continue to
receive derived `language` and `is_active` fields. Persona creation now
requires an explicit locale; administration and adventure-persona selection
are locale-scoped.

The MC-3 reset command validates the MC-2 report and every referenced bundle
and asset before mutation. Execution requires the exact development database,
an explicit confirmation token, and creates a timestamped ignored backup. On
2026-12-11 it recreated the complete development database and verified every
table was empty. Static content was not automatically reseeded. The MC-2
exporter targets only the former legacy schema and must not be rerun against the
recreated database; the validated bundles remain the historical checkpoint.

Run the non-destructive gate from `src/` with:

```bash
PYTHONPATH=.. ../.venv/bin/python -m src.adventures.development_reset
```

## MC-4 locale-aware administration and learner selection

`GET /api/content-locales` provides the registered locale codes and labels used
by registration, learner profiles, and content administration. Learner target
languages are persisted as canonical locale codes. An administrator selects a
locale before managing adventures or personas; existing editions cannot be
moved to another locale, and adventure scenes may reference only non-retired
personas from the same locale.

Learner discovery returns only `published` adventures in the learner's current
locale. When a replacement edition is published, a reservation with no started
activity moves to that replacement. A learner who genuinely started keeps the
exact retired edition, sessions, and progress and may continue it. Changing
target locale hides other-locale reservations from Continue without deleting
their progress or removing them from the all-locale learning history. Direct
scene access applies the same current-locale and exact-reservation checks.

Content lifecycle status is returned separately as `content_status` whenever
learner progress also supplies a `status` field. This prevents values such as
`retired` from replacing learner states such as `In progress`.

## Current frontend JSON workflow

The adventure and persona administration pages provide form-oriented JSON
import/export. This is the preferred prototype workflow for reusing authored
content without retyping descriptions, scenes, objectives, or persona traits.
Imports intentionally create new database records and therefore do not preserve
SQL IDs, portable content IDs, family identity, versions, or source lineage.
Adventure imports clear persona assignments so that an administrator can map
them safely to personas in the current database. Manual correction is expected
and is valuable in this authoring-template use case.

These frontend files are not exact operational backups. Existing image paths
still depend on the managed image directories, and exact recovery requires the
SQLite database and managed images together.

## MC-5 catalog and full-application recovery

MC-5A lets an administrator download a checked `CatalogBackupV1` JSON file from
`/api/admin/catalog-backup` without changing the database. This file is
separate from the older v2 language files. It keeps the stable references and
relationships between adventures, versions, sources, publication states,
scenes, and personas. Managed JPEG images are included. Digital fingerprints
show whether the content or images changed. The database's internal number IDs
are intentionally not included.

MC-5B restores this file through the browser. The application first checks the
upload without changing data. It provides a short-lived approval code only when
the catalog and learner history are empty. The database content and images are
then restored together. If one part fails, all changes from that restore are
undone. A final download comparison confirms that the restored catalog matches
the backup.

MC-5C adds terminal commands for a full application backup. The short
`linguadventure backup` command creates a dated folder with a
portable catalog JSON and a full application ZIP. `linguadventure verify`
checks these files without showing private learner content. `linguadventure
restore` asks for confirmation, checks the files again, and keeps a ZIP of the
old data before replacing anything. The application ZIP includes accounts and
saved learner history. It does not include secrets, logs, temporary files, old
image folders, or unfinished conversations that existed only in the running
process. If a restore fails, the command tries to put the old files back
immediately. A normal rollback ZIP can be checked and restored later. A raw ZIP
from a missing or damaged database is kept for expert investigation and may not
be automatically restorable. Scheduling, encryption, off-site storage, and
production recovery practice remain operational work under P1-12.

## AI creator and converter boundary

The future creator receives a target locale, intrinsic adventure complexity,
duration, learning objectives, setting, tone, scene requirements, persona
requirements, and safety constraints. Complexity uses the fixed values
`simple`, `moderate`, and `complex` and compares story and task structure across
adventures; it is not a learner-relative challenge rating. The creator returns
a structured draft that must pass deterministic validation and administrator
preview before it can be stored through the application data managers.

MC-6b and MC-6c implement this flow on a dedicated administrator page. The page
generates a validated outline, may ask one round of up to three clarification
questions, and suggests reusable non-retired personas from the target locale.
After approval, the administrator makes an explicit reuse-or-create decision
for every persona proposal. The AI then expands the outline into a validated
full draft with one primary persona per scene. Briefs, answers, decisions, and
generated content remain browser-local until the administrator accepts the
read-only final preview. Saving creates the adventure, scenes, and any new draft
personas atomically; reused personas are revalidated and never modified.

MC-6d begins with controlled browser-local refinement of the final preview. An
administrator can provide feedback for the adventure overview, one scene, or
one newly generated persona. The model returns only that revised section; the
server merges it into a copy of the current draft, validates stable identities
and persona-name uniqueness, and computes the before/after field list itself.
The proposal must be applied or discarded as a whole. Reused personas remain
immutable, and no refinement is written to the database before the ordinary
draft save.

Structural refinement is a separate final-preview operation for changes that
add, remove, reorder, or reassign scenes and persona proposals. Applying a
structural proposal invalidates outline approval, clears all persona decisions
and the full draft, and returns to outline review; discarding preserves the
current project unchanged.

Creator and localizer projects now share a browser-local authoring revision
contract. Up to 100 accepted workflow snapshots carry stage, summary, changed
fields, feedback, parent/restore references, timestamp, and canonical SHA-256
fingerprint. Every successful AI endpoint returns a signed provenance receipt
for actor, workflow, operation, configured model and temperature, prompt and
request fingerprints, result fingerprint, timestamp, and localizer source
edition. Clarifications, failed calls, and discarded proposals remain audit
events but not revisions. Restore appends history rather than rewriting it.

Save validates the history and selected final draft, then writes revisions in
the same transaction as the adventure, scenes, and new personas. Existing
clients without history receive one legacy revision. Saved history is read-only
in the ordinary editor; later manual edits and post-save restoration remain out
of scope. Application ZIP backups include the database rows, while portable
catalog JSON intentionally excludes workflow history.

Language adaptation and proficiency evaluation are separate concerns. During
play, the persona may use the learner's current CEFR profile level to choose
appropriate vocabulary, grammar, and sentence length, and should adapt further
from the learner's actual responses. The scene and adventure evaluators receive
neither that profile level nor the adventure complexity. They infer proficiency
only from the observed conversation, preventing those labels from anchoring the
assessment.

The converter receives a published source edition and a target locale. Its
default localization mode preserves family identity, learning purpose,
complexity, narrative roles, scene causality, required facts, exit conditions,
and safety constraints. It may adapt names, nationalities, places, idioms,
currency, cultural behaviour, vocabulary, grammar, and assets. Translation is
an explicit alternative mode.

MC-7 implements this converter as the AI adventure localizer. A published row
opens a dedicated five-step administrator page: trusted source review,
localization brief, plan review, explicit persona decisions, and full-draft
review. Plan, scoped-draft, and structural proposals remain browser-local until
the administrator applies them. Final save rechecks the exact source and all
target conflicts, then atomically creates a draft adventure in the source
family together with mapped persona variants, any additional persona families,
and ordered scenes. New image fields are empty and reused personas are never
modified.

AI output is untrusted. It is saved as `draft`, retains source lineage, and
requires validation and human review before publication. Prompt and model
provenance is persisted for accepted creator/localizer revisions. The ordinary
editor now enforces deterministic authoring readiness and the transition from
draft to review, saving written acceptance for subjective warnings. Broader
automated linguistic, continuity, safety, and native-speaker quality evidence
remains future work. Test suites mock the model boundary and never make live
OpenAI or Langfuse calls.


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

The database remains the runtime source of truth. JSON locale bundles are
portable seed, backup, and interchange artifacts. One atomic bundle is stored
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

## Data reset and static-content checkpoint

There are no real learner records to migrate. A later phase may recreate the
entire development database, including accounts. Before that destructive step:

1. Update export to build v2 locale bundles from the current content.
2. Generate one bundle for each populated locale.
3. Validate every bundle with the executable contract.
4. Preserve and inspect the validated bundles.
5. Only then recreate the database and reseed it through the v2 importer.

The application will not maintain a permanent legacy JSON importer. Existing
backups can be loaded into the current prototype if necessary and then exported
again in the v2 format before the reset.

From the repository root, regenerate the preservation snapshot with:

```bash
PYTHONPATH=. .venv/bin/python -m src.adventures.static_export
```

The exporter opens SQLite in read-only mode, validates every generated bundle,
copies managed images into bundle-relative asset paths, and writes
`Adventure-schemes/v2/export-report.json`. A nonzero exit status means the
snapshot has blocking errors and must not be used for a database reset.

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
table was empty. Static content is intentionally not reseeded until MC-5.
The MC-2 exporter targets only the former legacy schema and must not be rerun
against the recreated database; the validated bundles are now the checkpoint.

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
locale. Continuing an adventure is edition-specific: a reserved edition in the
current locale remains playable after that edition is retired. Changing target
locale hides other-locale reservations from Continue without deleting their
progress or removing them from the all-locale learning history. Direct scene
access applies the same current-locale and exact-reservation checks.

Content lifecycle status is returned separately as `content_status` whenever
learner progress also supplies a `status` field. This prevents values such as
`retired` from replacing learner states such as `In progress`.

## AI creator and converter boundary

The future creator receives a target locale, CEFR level, duration, learning
objectives, setting, tone, scene requirements, persona requirements, and safety
constraints. It returns a v2 draft that must pass deterministic validation
before it can be stored.

The converter receives a published source edition and a target locale. Its
default localization mode preserves family identity, learning purpose,
difficulty, narrative roles, scene causality, required facts, exit conditions,
and safety constraints. It may adapt names, nationalities, places, idioms,
currency, cultural behaviour, vocabulary, grammar, and assets. Translation is
an explicit alternative mode.

AI output is untrusted. It is saved as `draft`, retains source/model/prompt
provenance, and requires validation and human review before publication. Test
suites mock the model boundary and never make live OpenAI or Langfuse calls.


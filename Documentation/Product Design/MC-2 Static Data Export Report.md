# MC-2 static data export report

## Result

MC-2 completed successfully. The exporter opened the development SQLite
database in read-only mode and generated deterministic, contract-valid bundles
under `Adventure-schemes/v2/`.

| Locale | Adventures | Scenes | Personas | Copied assets | Validation |
|---|---:|---:|---:|---:|---|
| `it-IT` | 1 | 2 | 2 | 3 | Passed |
| `pt-PT` | 3 | 8 | 6 | 9 | Passed |
| **Total** | **4** | **10** | **8** | **12** | **Passed** |

The machine-readable result is stored in
`Adventure-schemes/v2/export-report.json`. The export was repeated into two
separate temporary directories and compared recursively; the results were
identical.

## Warnings reviewed

Three adventures had no stored duration. The exporter derived five minutes per
scene and recorded each decision:

- Adventure 1, *The Lost Backpack*: 10 minutes for two scenes.
- Adventure 2, *Lost in Lisbon — The Kindness of Strangers*: 20 minutes for
  four scenes.
- Adventure 4, *A Coffee in Bologna*: 10 minutes for two scenes.

There were no unsupported languages, unassigned personas, cross-locale persona
clones, unresolved scene references, missing assets, or bundle-validation
errors.

## Preservation rules applied

- Legacy SQL IDs are not included in exported content.
- Stable UUIDv5 values identify content variants, families, and scene persona
  references.
- Each existing adventure and persona starts as its own family because the
  legacy database has no cross-language lineage information.
- Active adventures export as `published`; inactive adventures export as
  `retired`.
- Managed images are copied into each locale's `assets/` directory and
  referenced through portable relative paths.
- The legacy database did not persist the editor's ambiguous scene `language`
  field, so exported `learning_focus` values are empty. Vocabulary, grammar,
  objectives, goals, steps, and other scene content are preserved separately.
- Creator email addresses are omitted from the portable content contract.

## MC-3 gate

The automated preservation checkpoint is ready for MC-3. Before recreating the
database, retain this snapshot and review the adventure text and the three
derived duration values. The reset must not proceed if a later regeneration
produces any error in `export-report.json`.

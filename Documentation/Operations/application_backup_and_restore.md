# Application backup, verification, restore, and rollback

This runbook is for administrators who operate the LinguAdventure server. An
ordinary learner does not need to perform backup or recovery actions.

All commands below use the installed `linguadventure` executable. They do not
require `PYTHONPATH`, Flask application arguments, or direct database paths.

## Choose the correct recovery artifact

| Artifact | Created by | Contains | Intended use |
|---|---|---|---|
| Catalog JSON | Adventure Administration download or `linguadventure backup` | Adventures, personas, scenes, lineage, lifecycle state, and embedded managed images | Portable catalog recovery into a strictly empty catalog |
| Application ZIP | `linguadventure backup` | Exact SQLite state plus managed adventure/persona images | Full recovery of accounts, roles, progress, sessions, messages, evaluations, catalog content, SQL identities, and images |
| Pre-restore rollback ZIP | Automatically created by `linguadventure restore` | The application state that existed immediately before that restore | Reversing a completed restore or preserving the former state for investigation |

The browser catalog JSON does **not** contain accounts, password hashes,
reservations, learner progress, sessions, messages, or evaluations. Do not use
it when full application recovery is required.

Application and rollback ZIPs contain sensitive personal data, including
password hashes and transcripts. Store and transfer them only through an
approved encrypted, access-controlled channel.

## What is and is not included

The application ZIP contains the complete SQLite database and regular files
under:

- `static/images/adventures/`
- `static/images/personas/`

It does not contain `.env`, API keys, other secrets, logs, caches, unrelated
static files, legacy image folders, or unfinished conversations held only in
LangGraph's process-local `InMemorySaver`.

## Quick command reference

From any directory in the configured LinguAdventure environment:

```bash
linguadventure backup
linguadventure verify
linguadventure restore
```

`verify` and `restore` select the newest timestamped backup-set directory that
contains an application archive when no target is supplied. Verification still
has to succeed before restoration can continue. Pass a set directory or an
application ZIP to use a specific artifact:

```bash
linguadventure verify secure/backup/20261226T153000Z
linguadventure restore secure/backup/20261226T153000Z
```

The commands also accept `--root DIRECTORY`. For scheduled deployments, the
same value can be supplied through `LINGUADVENTURE_BACKUP_ROOT`.

## Create a dated backup set

A short maintenance window is recommended so the database and managed images
represent the same operational moment. Stop or quiesce application writes,
then run:

```bash
linguadventure backup
```

The default result is:

```text
secure/backup/
└── 20261226T153000Z/
    ├── linguadventure-application.zip
    └── linguadventure-catalog.json
```

The set is staged before publication. Its directory has mode `0700`; both
artifacts have mode `0600`. The default backup root is Git-ignored, but Git
ignore is not encryption or off-site protection.

Backup creation:

- uses SQLite's backup API for a consistent database snapshot;
- validates SQLite integrity and foreign keys;
- checks that every managed database image reference is captured;
- hashes the database, assets, and manifests;
- refuses to overwrite an existing set; and
- removes an incomplete staging directory if creation fails.

The browser's **Download catalog backup** action remains available for an
ad-hoc portable catalog copy. A website can suggest a filename but cannot
silently select a directory on the administrator's computer, so the browser
uses its configured Downloads location or asks where to save the JSON.

## Verify without changing application state

Verify the newest set:

```bash
linguadventure verify
```

Verify a specific set:

```bash
linguadventure verify secure/backup/20261226T153000Z
```

Verify a standalone application or rollback ZIP:

```bash
linguadventure verify secure/backup/rollbacks/pre-restore-TIMESTAMP.zip
```

Verification is read-only. For a dated set it validates both artifacts. Checks
include canonical archive paths, exact members, entry and expansion limits,
compression-ratio protection, every byte hash, manifest digests, SQLite
integrity, foreign keys, schema compatibility, table counts, administrator
count, catalog portable references, and catalog embedded-image integrity.
When the target is a standalone application or rollback ZIP, only that ZIP is
verified; no catalog sidecar is expected.

A successful command prints the verified location and content digests. It does
not print account identities, password hashes, or transcripts.

## Restore the complete application offline

Restoration replaces the complete persisted application state. It is not a
catalog merge.

Before restoring:

1. Use the same application/schema version that created the backup.
2. Stop every LinguAdventure web and worker process.
3. Ensure no SQLite `-journal`, `-wal`, or `-shm` sidecar remains from a running
   process. Do not delete a sidecar belonging to an active process.
4. Run `linguadventure verify` and resolve every blocker.

Restore the newest set:

```bash
linguadventure restore
```

Or select one explicitly:

```bash
linguadventure restore secure/backup/20261226T153000Z
```

The command verifies the selected artifact again and prompts for this exact
text:

```text
RESTORE FULL APPLICATION
```

It handles a completely deleted SQLite target by creating a protected
placeholder for the guarded restore. The application ZIP already contains the
catalog, so do not import the catalog JSON first.

## How rollback protection works

Every executing restore protects the current state before replacement.

1. A durable pre-restore rollback ZIP is created.
2. The incoming database and both managed image directories are extracted into
   same-filesystem staging locations and verified.
3. The current database and managed image directories are renamed to hidden
   temporary locations.
4. The staged targets are published and verified again.
5. On success, the hidden temporary originals are removed; the durable rollback
   ZIP remains.
6. On failure after publication starts, newly published targets are removed and
   the hidden originals are renamed back automatically.

For a normal timestamped set, the durable archive is written under:

```text
secure/backup/rollbacks/pre-restore-TIMESTAMP.zip
```

The restore output prints the exact rollback path. Multiple restores create
multiple archives; they are not automatically rotated or deleted.

### Automatic rollback versus the rollback ZIP

- **Automatic rollback** is the immediate rename-back operation used when the
  current restore fails. It attempts to leave the application exactly as it was
  before the command.
- **The rollback ZIP** is a durable full-state snapshot retained even after a
  successful restore. Use it if later login or functional checks show that the
  restored state is unsuitable.

If the former SQLite file is missing or too corrupt for a normal backup, the
command creates a **raw forensic rollback ZIP** instead of discarding the
available bytes and managed images. A raw forensic archive is evidence, not a
validated `ApplicationBackupV1`, and may not be automatically verifiable or
restorable. Preserve it for manual recovery or investigation. When the former
database was completely absent, its raw placeholder does not represent a
usable database.

## Manually return to the pre-restore state

Only a normal, successfully verified pre-restore ZIP can be restored
automatically. Stop the application first, then run:

```bash
linguadventure verify secure/backup/rollbacks/pre-restore-TIMESTAMP.zip
linguadventure restore secure/backup/rollbacks/pre-restore-TIMESTAMP.zip
```

Type `RESTORE FULL APPLICATION` when prompted. This rollback operation is
itself a restore, so the command first creates another pre-restore safety
archive and prints its location.

If the former database was missing or corrupt, treat its rollback as
potentially raw. If `linguadventure verify` rejects it as a normal application
backup, do not force an automatic restore. Preserve the file and use a
controlled manual recovery process.

## Result and exit-code interpretation

| Exit code | Meaning | Required action |
|---:|---|---|
| `0` | Operation succeeded | Record the result and continue verification |
| `1` | General operator or configuration error | Read the displayed message; keep the application stopped until resolved |
| `2` | Command or argument usage error | Correct the command syntax or target |
| `3` | Backup verification failed | Do not restore; investigate or choose another artifact |
| `4` | Backup creation or restore target/configuration failed | Correct paths, permissions, configuration, or confirmation |
| `5` | Restore failed, but automatic rollback restored the original targets | Keep the service stopped, inspect logs and rollback artifacts |
| `6` | Restore failed and automatic rollback needs operator attention | Treat as an incident; do not start the service until targets are reconciled |

No non-zero result should be treated as a successful backup or restore.

## Post-restore acceptance checks

Keep the application offline until structural verification completes. The
restore command verifies the installed database hashes, schema, table counts,
SQLite integrity, foreign keys, and managed assets before reporting success.
Retain the source-set verification output and run any additional incident
checks required by the deployment runbook.

Start the application and use only approved synthetic accounts for these five
manual checks:

1. **Authentication:** sign in and out as the synthetic learner and synthetic
   administrator; confirm expected roles and invalid-credential rejection.
2. **Administration catalog:** compare adventure/persona totals, locales,
   lifecycle states, and a known adventure's scenes with the pre-restore record.
3. **Learner journey:** confirm expected reserved, in-progress, and completed
   adventures and scene progress.
4. **Completed session:** open one known completed session and wrap-up; confirm
   transcript, completion state, scene feedback, and adventure feedback. Do not
   submit a new AI turn during recovery validation.
5. **Managed images:** confirm a known adventure image and persona portrait load
   in both administrator and learner views.

Keep the pre-restore ZIP until these checks are signed off. If approved
synthetic data does not exist, record the browser checks as blocked; do not use
a real learner's credentials or transcript as a substitute.

## Isolated recovery drill

Never test restoration against the live development or production targets.
Create a disposable application tree and explicit SQLite URI. This advanced
drill is the one place where the underlying Flask command is used, because it
must bind restore to the disposable database rather than the configured live
database. Stop or quiesce the local application before copying its current
database and static tree into the drill directory.

From the repository root:

```bash
REPO_ROOT="$(pwd -P)"
DRILL_ROOT="$(mktemp -d /tmp/linguadventure-recovery-drill.XXXXXX)"
chmod 700 "$DRILL_ROOT"
mkdir -p "$DRILL_ROOT/app/data"
cp -a src templates static "$DRILL_ROOT/app/"
cp data/linguadventure.sqlite "$DRILL_ROOT/app/data/drill.sqlite"

DRILL_DB="$DRILL_ROOT/app/data/drill.sqlite"
DRILL_DB_URI="sqlite:///$DRILL_DB"
DRILL_APP="src.app:create_app(database_uri='$DRILL_DB_URI')"
FLASK="$REPO_ROOT/.venv/bin/flask"
APPLICATION_ZIP="$REPO_ROOT/secure/backup/TIMESTAMP/linguadventure-application.zip"
ROLLBACK="$DRILL_ROOT/pre-restore-rollback.zip"
```

Replace `TIMESTAMP` with the selected set directory. Do not copy `.env`. Verify
and restore only inside the disposable tree:

```bash
(
  cd "$DRILL_ROOT/app"
  env PYTHONPATH="$DRILL_ROOT/app" \
    FLASK_SECRET_KEY="recovery-drill-only-secret" \
    LINGUADVENTURE_LOG_FILE="$DRILL_ROOT/drill.log" \
    "$FLASK" --app "$DRILL_APP" application-backup inspect "$APPLICATION_ZIP"

  env PYTHONPATH="$DRILL_ROOT/app" \
    FLASK_SECRET_KEY="recovery-drill-only-secret" \
    LINGUADVENTURE_LOG_FILE="$DRILL_ROOT/drill.log" \
    "$FLASK" --app "$DRILL_APP" application-backup restore "$APPLICATION_ZIP" \
      --execute \
      --confirm "RESTORE FULL APPLICATION" \
      --rollback-output "$ROLLBACK"
)
```

Run the post-restore checks against the isolated server on a non-production
port. Record backup age, start and finish times, restore duration, archive size,
verification results, and corrective actions. Product and operations owners
must approve target recovery point (RPO) and recovery time (RTO) objectives.

## Retention and remaining production controls

The repository does not schedule backups, encrypt archives, upload them
off-site, enforce retention, alert on missing backups, or run recurring drills.
Deployment operations must provide those controls.

At minimum:

- keep an independent encrypted off-site copy;
- prevent silent overwrites;
- define daily, weekly, monthly, and rollback retention;
- alert on every non-zero exit and missing expected backup;
- test download, verification, and restoration at least quarterly and after
  schema, storage, deployment, or restore-code changes; and
- securely dispose of expired archives without deleting any artifact still
  required for an incident, investigation, or signed-off rollback window.

PostgreSQL requires a separate native backup and point-in-time recovery design;
do not reuse this SQLite workflow after a database-platform migration.

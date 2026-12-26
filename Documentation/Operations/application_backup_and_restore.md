# Persistent application backup and offline restore:
 A separate full-application backup/restore procedure is implemented for accounts and learner progress.

The distinction is:

| Backup | Format | Contains |
|---|---|---|
| Catalog backup | Downloaded JSON | Adventures, personas, scenes, images |
| Application backup | Operator-created ZIP | Complete SQLite database plus managed images |

The application ZIP includes:

- Accounts and password hashes
- Administrator roles
- Adventure reservations and learner progress
- Sessions, messages and evaluations
- Adventures, personas and scenes
- Managed adventure/persona images

It deliberately excludes .env, API keys, logs and unfinished in-memory conversations.

## Create the full backup

From the repository root:

```bash
linguadventure backup
```

This creates `secure/backup/<UTC timestamp>/` containing both
`linguadventure-application.zip` and `linguadventure-catalog.json`. The backup
root is Git-ignored. Set `LINGUADVENTURE_BACKUP_ROOT` only when deployment uses
a protected external backup volume.

Validate it immediately:

```bash
linguadventure verify
```

This is currently an operator command, not a browser download and not an automatically scheduled backup.
The archive contains personal information and must be encrypted and access-controlled.

## Restore accounts and progress

Use the same application version that created the backup. Stop every LinguAdventure process first, then inspect
the archive:

```bash
linguadventure verify
```

Then restore:

```bash
linguadventure restore
```

Both commands select the newest timestamped set by default. Pass a set
directory explicitly to select another one. Restore asks for the exact text
`RESTORE FULL APPLICATION`, handles a missing SQLite target, and writes an
automatic pre-restore archive under `secure/backup/rollbacks/`.

The restore replaces the entire persisted state, so you do not need to import the catalog JSON first. Afterward,
verify login, learner progress, completed sessions, catalog content and images before restarting normal service.

The full procedure is documented in application_backup_and_restore.md.

Most important limitation: the procedure only helps if an application ZIP was created before the database was lost.
Existing catalog JSON files cannot reconstruct accounts or progress. Automatic scheduling, encryption and
off-site retention are still operational work.




















=======================================================================================

# Persisted application backup and offline restore

`CatalogBackupV1` is the portable browser workflow for content catalogs.
`ApplicationBackupV1` is the operator workflow for the complete persisted
SQLite state and the lowercase managed image directories. It includes account
password hashes, learner profiles, progress, evaluations, sessions, and
messages. Store every archive as sensitive personal data.

It does not include `.env`, secrets, logs, caches, the legacy uppercase or copy
image folders, unrelated static files, or unfinished LangGraph conversations
held in `InMemorySaver`.

## Create a backup

From the repository root with the normal application environment configured:

```bash
linguadventure backup
```

The command uses SQLite's backup API, verifies database integrity and foreign
keys, captures regular files under `static/images/adventures/` and
`static/images/personas/`, checks database image references, and publishes the
dated backup set atomically. The directory uses mode `0700`; both artifacts use
mode `0600`.

A short maintenance window is recommended so database and filesystem content
represent the same operational moment. The command detects files that change
while being copied and aborts without publishing a partial archive.

## Inspect without writing

```bash
linguadventure verify
```

Pass a backup-set directory to verify a specific set. Inspection validates archive paths,
member limits, hashes, the manifest digest, SQLite integrity, foreign keys,
schema fingerprint, table counts, administrator count, and managed assets. It
does not write application state or print learner identities or transcripts.
CLI exit codes distinguish invalid archives (`3`), creation or target failures
(`4`), restore failures that were rolled back successfully (`5`), and rollback
failures requiring immediate operator attention (`6`). Click argument errors
continue to use Click's standard exit code `2`.

## Restore offline

Stop every web and worker process first. Ensure the configured SQLite database
has no `-journal`, `-wal`, or `-shm` sidecar. Then run:

```bash
linguadventure restore
```

Pass a backup-set directory to restore a specific set. Restore verifies both
artifacts, requires the exact confirmation text, and chooses a protected,
unique rollback path automatically.

Before replacement, the command captures the current targets. If the current
SQLite file is corrupt, it creates a raw forensic rollback archive rather than
discarding the bytes. The incoming database and both managed directories are
staged and verified, published by same-filesystem renames, and verified again.
Any failure restores the original targets; a rollback failure is reported as
requiring immediate operator attention.

Keep the pre-restore archive until application login, catalog access, learner
history, and a representative completed session have been checked. Restrict
archive permissions and transfer it only through an approved encrypted storage
channel.

## Five-step production-readiness procedure

These are operational steps. The first recovery drill is deliberately manual;
backup creation, transfer, retention, and alerts should then be automated by
the deployment platform. Run the following commands from the repository root.

### 1. Run an isolated recovery drill

Choose a maintenance window, stop all LinguAdventure web and worker processes,
and record the start time. Do not copy `.env` into the drill. The commands below
write only to a newly created directory under `/tmp`; the source backup command
reads the configured application database and managed images.

```bash
REPO_ROOT="$(pwd -P)"
DRILL_ROOT="$(mktemp -d /tmp/linguadventure-recovery-drill.XXXXXX)"
chmod 700 "$DRILL_ROOT"
BACKUP="$DRILL_ROOT/source-application.zip"
ROLLBACK="$DRILL_ROOT/pre-restore-rollback.zip"
POST_RESTORE="$DRILL_ROOT/post-restore.zip"
FLASK="$REPO_ROOT/.venv/bin/flask"
PYTHON="$REPO_ROOT/.venv/bin/python"
date -u +%FT%TZ > "$DRILL_ROOT/drill-started-at.txt"

env PYTHONPATH=. LINGUADVENTURE_LOG_FILE="$DRILL_ROOT/source.log" \
  "$FLASK" --app src.app application-backup create --output "$BACKUP"
env PYTHONPATH=. LINGUADVENTURE_LOG_FILE="$DRILL_ROOT/source.log" \
  "$FLASK" --app src.app application-backup inspect "$BACKUP"
```

Prepare an isolated application tree and a disposable target database. The
database copy is required because restore refuses to target a missing database.
If the deployment uses a non-default configured database path, copy that file
instead of `data/linguadventure.sqlite`.

```bash
mkdir -p "$DRILL_ROOT/app/data"
cp -a src templates static "$DRILL_ROOT/app/"
cp data/linguadventure.sqlite "$DRILL_ROOT/app/data/drill.sqlite"

DRILL_DB="$DRILL_ROOT/app/data/drill.sqlite"
DRILL_DB_URI="sqlite:///$DRILL_DB"
DRILL_APP="src.app:create_app(database_uri='$DRILL_DB_URI')"
```

Check that no `drill.sqlite-journal`, `drill.sqlite-wal`, or
`drill.sqlite-shm` file exists. Do not delete a sidecar belonging to a running
application. Execute the restore only against the disposable app tree:

```bash
(
  cd "$DRILL_ROOT/app"
  env PYTHONPATH="$DRILL_ROOT/app" \
    FLASK_SECRET_KEY="recovery-drill-only-secret" \
    LINGUADVENTURE_LOG_FILE="$DRILL_ROOT/drill.log" \
    "$FLASK" --app "$DRILL_APP" application-backup inspect "$BACKUP"

  env PYTHONPATH="$DRILL_ROOT/app" \
    FLASK_SECRET_KEY="recovery-drill-only-secret" \
    LINGUADVENTURE_LOG_FILE="$DRILL_ROOT/drill.log" \
    "$FLASK" --app "$DRILL_APP" application-backup restore "$BACKUP" \
      --execute \
      --confirm "RESTORE FULL APPLICATION" \
      --rollback-output "$ROLLBACK"
)
```

Any non-zero exit is a failed drill. Preserve the drill directory and logs for
diagnosis. Exit `5` means the failed restore rolled back successfully; exit `6`
means the rollback itself needs immediate operator attention.

### 2. Verify the recovered state

Create a second archive from the restored copy, inspect both recovery artifacts,
and compare the source and recovered content digests and manifest counts:

```bash
(
  cd "$DRILL_ROOT/app"
  env PYTHONPATH="$DRILL_ROOT/app" \
    FLASK_SECRET_KEY="recovery-drill-only-secret" \
    LINGUADVENTURE_LOG_FILE="$DRILL_ROOT/drill.log" \
    "$FLASK" --app "$DRILL_APP" application-backup create \
      --output "$POST_RESTORE"

  env PYTHONPATH="$DRILL_ROOT/app" \
    FLASK_SECRET_KEY="recovery-drill-only-secret" \
    LINGUADVENTURE_LOG_FILE="$DRILL_ROOT/drill.log" \
    "$FLASK" --app "$DRILL_APP" application-backup inspect "$ROLLBACK"
)

env PYTHONPATH="$DRILL_ROOT/app" "$PYTHON" -c \
  'import sys; from src.operations.application_backup import inspect_application_backup as inspect; source=inspect(sys.argv[1]); restored=inspect(sys.argv[2]); assert source.content_digest == restored.content_digest, "content digest differs"; assert source.table_counts == restored.table_counts, "table counts differ"; assert source.asset_count == restored.asset_count, "asset count differs"; print("Source and restored backup metadata match.")' \
  "$BACKUP" "$POST_RESTORE"

"$PYTHON" -c \
  'import sqlite3, sys; connection=sqlite3.connect(sys.argv[1]); integrity=connection.execute("PRAGMA integrity_check").fetchall(); foreign_keys=connection.execute("PRAGMA foreign_key_check").fetchall(); connection.close(); assert integrity == [("ok",)], integrity; assert not foreign_keys, foreign_keys; print("SQLite integrity and foreign keys are valid.")' \
  "$DRILL_DB"
```

Then start only the isolated copy on a different local port:

```bash
(
  cd "$DRILL_ROOT/app"
  env PYTHONPATH="$DRILL_ROOT/app" \
    FLASK_SECRET_KEY="recovery-drill-only-secret" \
    LINGUADVENTURE_LOG_FILE="$DRILL_ROOT/drill.log" \
    "$FLASK" --app "$DRILL_APP" run --host 127.0.0.1 --port 5051
)
```

Use only approved synthetic accounts that already existed when the backup was
made; do not use a real learner's credentials. Complete these five manual
checks and record pass/fail plus a screenshot or sanitized note for each:

1. **Authentication:** sign in as the synthetic learner, sign out, then sign in
   as the synthetic administrator. Confirm the expected account name and role
   appear and that invalid credentials are still rejected.
2. **Administration catalog:** open Adventure Administration and compare the
   visible adventure/persona totals, locales, lifecycle states, and one known
   adventure's scenes with the pre-drill record or source environment.
3. **Learner journey:** sign in as the synthetic learner and confirm its
   reserved/in-progress/completed adventures and scene progress are present in
   the expected categories.
4. **Completed session:** open one known completed session and its wrap-up.
   Confirm the transcript, completion state, scene feedback, and adventure
   feedback that existed at backup time can be read. Do not submit a new turn.
5. **Managed images:** open at least one restored adventure image and one
   restored persona portrait from the admin and learner views. Confirm the
   expected images load, not a broken URL or unrelated placeholder.

Do not start a live AI scene during this offline validation. Stop the drill
server with `Ctrl-C`. If the source data has no approved synthetic learner,
record the browser checks as blocked and arrange test data before accepting the
recovery process; do not inspect a real learner's transcript as a substitute.

### 3. Record and approve RPO and RTO

Record the backup manifest creation time, drill start and finish times, archive
size, restore duration, verification result, and any corrective action. The
measured recovery time objective (RTO) is the interval from starting recovery
to completing functional verification. The demonstrated recovery point
objective (RPO) is the age of the restored backup at the simulated incident
time. Product and operations owners must approve target RPO/RTO values; they
cannot be inferred from repository tests.

### 4. Automate protected backups and monitoring

Configure the deployment scheduler to stop or quiesce application writes, run
`application-backup create` to a new timestamped path, run `inspect`, encrypt
the archive, and transfer it to approved off-site storage. The automation must:

- run as a dedicated account with the minimum required read/write access;
- never place encryption keys beside the archive or in the repository;
- keep at least one independent/off-site copy and prevent silent overwrites;
- enforce an owner-approved daily/weekly/monthly retention policy;
- alert on every non-zero exit and on a missing expected backup;
- periodically test that stored archives can be downloaded and inspected; and
- avoid logging archive contents, learner data, secrets, or transcripts.

The exact scheduler, encryption, storage, and retention commands depend on the
hosting platform and must be documented in its protected operations runbook.

### 5. Repeat drills and plan the database migration

Repeat steps 1–3 at least quarterly and after schema, storage, deployment, or
restore-code changes. Rotate the account used for the browser checks, record
results, and track failures to closure. Keep the pre-restore rollback archive
until verification is signed off; afterward move required evidence to approved
encrypted storage and securely dispose of unneeded drill copies according to
the retention policy. The printed `DRILL_ROOT` is the exact disposable scope;
review it before deleting it.

If production moves to PostgreSQL, do not reuse this SQLite workflow. Define
and test native PostgreSQL backups, transaction-log archiving/point-in-time
recovery, roles, encryption, retention, monitoring, and a coordinated restore
of database state plus managed images before cutover.

## Remaining production operations

The repository does not schedule backups, encrypt archives, upload them
off-site, enforce retention, alert on failures, or run recurring restoration
drills. Those controls remain P1-12 deployment and operations work. PostgreSQL
will require a separate native backup and point-in-time recovery design.

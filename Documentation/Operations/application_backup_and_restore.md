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
PYTHONPATH=. .venv/bin/flask --app src.app application-backup create \
  --output /secure/backup/linguadventure-application.zip
```

The command uses SQLite's backup API, verifies database integrity and foreign
keys, captures regular files under `static/images/adventures/` and
`static/images/personas/`, checks database image references, and publishes the
archive atomically with mode `0600`. It refuses to overwrite an existing output
or write the archive inside a managed source directory.

A short maintenance window is recommended so database and filesystem content
represent the same operational moment. The command detects files that change
while being copied and aborts without publishing a partial archive.

## Inspect without writing

```bash
PYTHONPATH=. .venv/bin/flask --app src.app application-backup inspect \
  /secure/backup/linguadventure-application.zip
```

Add `--json` for machine-readable output. Inspection validates archive paths,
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
PYTHONPATH=. .venv/bin/flask --app src.app application-backup restore \
  /secure/backup/linguadventure-application.zip \
  --execute \
  --confirm "RESTORE FULL APPLICATION" \
  --rollback-output /secure/backup/pre-restore-rollback.zip
```

Without `--execute`, restore performs read-only inspection. An executing restore
requires the exact confirmation text and a new rollback path outside the
database and managed directories.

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

## Remaining production operations

The repository does not schedule backups, encrypt archives, upload them
off-site, enforce retention, alert on failures, or run recurring restoration
drills. Those controls remain P1-12 deployment and operations work. PostgreSQL
will require a separate native backup and point-in-time recovery design.

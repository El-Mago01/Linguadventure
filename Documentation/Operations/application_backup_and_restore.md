# Application backup, verification, restore, and rollback

This guide is for the person who manages the LinguAdventure server. This person
must be able to use a terminal on that server. A learner does not need to make
or restore backups.

All commands below use the installed `linguadventure` executable. They do not
require `PYTHONPATH`, Flask application arguments, or direct database paths.

## Which backup file should I use?

| File | How it is created | What it contains | When to use it |
|---|---|---|---|
| Catalog JSON | Browser download or `linguadventure backup` | Adventures, personas, scenes, and their images | Restore only the learning content into an empty catalog |
| Application ZIP | `linguadventure backup` | The complete database and adventure/persona images | Restore users, progress, conversations, feedback, and content |
| Rollback ZIP | Created automatically before `linguadventure restore` changes anything | The complete saved state from just before the restore | Return to the former state if the restored version is not correct |

The browser catalog JSON does **not** contain accounts, password hashes,
reservations, learner progress, sessions, messages, or evaluations. Do not use
it when full application recovery is required.

Application and rollback ZIPs contain private data. This includes password
hashes and conversation text. Only authorised people should be able to open or
copy these files. Use encrypted storage when a ZIP is moved to another device.

## What is included?

The application ZIP contains the SQLite database (the file that stores the
application data) and the images under:

- `static/images/adventures/`
- `static/images/personas/`

It does not contain `.env`, API keys, logs, temporary files, unrelated images,
or unfinished conversations that existed only in the running process.

## Quick command reference

If the `linguadventure` command is available in your terminal, these commands
work from any directory:

```bash
linguadventure backup
linguadventure verify
linguadventure restore
```

With no path, `verify` and `restore` use the newest dated backup folder that
contains an application ZIP. The files must still pass all checks before a
restore can start.

When you select a specific backup, use its full path. A relative path such as
`secure/backup/...` starts from the current terminal directory and may point to
the wrong place.

```bash
linguadventure verify /absolute/path/to/Linguadventure/secure/backup/20261226T153000Z
linguadventure restore /absolute/path/to/Linguadventure/secure/backup/20261226T153000Z
```

The commands also accept `--root DIRECTORY` when backups are stored somewhere
else. Automated server jobs can set the same location with the
`LINGUADVENTURE_BACKUP_ROOT` environment setting.

## Make a backup

If possible, stop the application before making a backup. This prevents a user
from changing an image while the backup is being made. Then run:

```bash
linguadventure backup
```

The default result is a folder named with the backup time in UTC (the standard
worldwide time):

```text
secure/backup/
└── 20261226T153000Z/
    ├── linguadventure-application.zip
    └── linguadventure-catalog.json
```

The command first builds the files in a temporary folder. It only publishes the
dated folder after both files are complete. Linux permissions restrict the
folder to its owner (`0700`) and the files to their owner (`0600`). Git ignores
the default backup folder, but this does not encrypt the files or copy them to
another device.

While making the backup, the command:

- makes a consistent copy of the SQLite database;
- checks that the database can be read and that its links are valid;
- checks that every adventure and persona image used by the database is copied;
- records digital fingerprints so later changes can be detected;
- does not overwrite an existing dated backup; and
- removes incomplete temporary files if backup creation fails.

The browser's **Download catalog backup** action remains available for an
ad-hoc portable catalog copy. A website can suggest a filename but cannot
silently select a directory on the administrator's computer, so the browser
uses its configured Downloads location or asks where to save the JSON.

## Check a backup without changing the application

Verify the newest set:

```bash
linguadventure verify
```

Verify a specific set:

```bash
linguadventure verify /absolute/path/to/Linguadventure/secure/backup/20261226T153000Z
```

Verify a standalone application or rollback ZIP:

```bash
linguadventure verify /absolute/path/to/Linguadventure/secure/backup/rollbacks/pre-restore-TIMESTAMP.zip
```

Checking a backup does not write to the database or images. For a dated backup
folder, the command checks both the JSON and ZIP. It checks, among other things:

- that file names inside the ZIP are safe;
- that the ZIP is not unexpectedly large when opened;
- that no file has changed since the backup was made;
- that the SQLite database opens correctly;
- that database links are valid;
- that the database structure matches this application version; and
- that catalog references and embedded images are valid.

When you give the command one application or rollback ZIP, it checks only that
ZIP. It does not expect a catalog JSON beside it.

A successful check prints the file location and digital fingerprints. It does
not print names, password hashes, or conversation text.

## How to stop the application

There is no single stop command for every installation. Use the method that was
used to start LinguAdventure:

- If it is running in a terminal, go to that terminal and press `Ctrl-C`.
- If it was started from an IDE, use the IDE's **Stop** button.
- If it runs as a system service, use the stop command defined by the server
  setup, for example `sudo systemctl stop <service-name>`.
- Stop background workers as well as the web server.

If you do not know how the application was started, do not begin a restore. Ask
the person who manages the server. You can list likely running processes with:

```bash
pgrep -af 'src/app.py|flask|gunicorn|linguadventure'
```

Read the output carefully. Continue only when no listed process is serving this
LinguAdventure installation or writing to its database.

## Restore all saved application data

A full restore replaces the complete database and the adventure/persona image
folders. It does not combine the backup with the current database.

Before restoring:

1. Use the same LinguAdventure code version that created the backup. A newer or
   older version may use a different database structure.
2. Stop every LinguAdventure web server and background worker. See
   [How to stop the application](#how-to-stop-the-application).
3. Check that the application is no longer running. Small SQLite helper files
   ending in `-journal`, `-wal`, or `-shm` can mean a process is still using the
   database. Do not delete these files while the application is running.
4. Run `linguadventure verify`. Do not continue if it reports an error.

Restore the newest set:

```bash
linguadventure restore
```

Or select one explicitly:

```bash
linguadventure restore /absolute/path/to/Linguadventure/secure/backup/20261226T153000Z
```

The command checks the selected backup again and prompts for this exact
text:

```text
RESTORE FULL APPLICATION
```

If the SQLite database was deleted, the command creates the empty file that is
needed to start the safe restore process. The application ZIP already contains
the catalog, so do not import the catalog JSON first.

## What happens if a restore goes wrong?

Before changing the database or images, the restore command protects the
current saved data.

1. It creates a rollback ZIP containing the current database and images.
2. It opens the selected backup in temporary folders and checks it.
3. It gives the current database and image folders temporary names. They have
   not been deleted.
4. It puts the restored database and images in their normal locations and
   checks them again.
5. If all checks pass, it removes the temporary old copies. The rollback ZIP is
   kept.
6. If a check fails, it removes the new files and gives the old files their
   original names again.

For a normal timestamped set, the durable archive is written under:

```text
secure/backup/rollbacks/pre-restore-TIMESTAMP.zip
```

The command prints the exact rollback path. Every restore creates another ZIP.
The application does not delete old rollback ZIPs automatically.

### Two different types of protection

- **Automatic rollback:** if the restore command fails, it immediately puts the
  old files back in their original locations.
- **Rollback ZIP:** this file remains after a successful restore. Use it when
  later checks show that you need the former data again.

If the old SQLite file is missing or badly damaged, the command cannot make a
normal rollback backup. It instead saves whatever old database bytes and images
are still available. This is called a **raw recovery ZIP**. It is useful for an
expert investigation, but the normal `verify` and `restore` commands may not be
able to use it. If the old database was completely missing, the empty file in
this ZIP is not a usable database.

## Return to the data from before a restore

Only use a rollback ZIP that passes `linguadventure verify`. Stop the
application first. Then run these commands with the full path to the ZIP:

```bash
linguadventure verify /absolute/path/to/Linguadventure/secure/backup/rollbacks/pre-restore-TIMESTAMP.zip
linguadventure restore /absolute/path/to/Linguadventure/secure/backup/rollbacks/pre-restore-TIMESTAMP.zip
```

Type `RESTORE FULL APPLICATION` when asked. Returning to old data is also a
restore operation. The command therefore makes one more safety ZIP before it
changes anything. This new ZIP is stored in the configured `rollbacks/` folder,
not in a second nested `rollbacks/rollbacks/` folder.

If the former database was missing or damaged, its ZIP may be a raw recovery
ZIP. If `linguadventure verify` rejects it, do not try to force the restore.
Keep the ZIP and ask a database specialist to inspect it.

## What does the command's exit code mean?

An exit code is a number returned to the terminal when a command ends. `0`
means success. Any other number means that the requested work did not finish
successfully.

| Exit code | Meaning | Required action |
|---:|---|---|
| `0` | The command succeeded | Record the result and continue the checks |
| `1` | A general setup error occurred | Read the message and keep the application stopped until the problem is solved |
| `2` | The command or path was written incorrectly | Correct the command or path |
| `3` | The backup did not pass verification | Do not restore it; choose another backup or investigate the file |
| `4` | Backup creation or restore setup failed | Check paths, permissions, application settings, and confirmation text |
| `5` | Restore failed, but the command successfully put the old files back | Keep the application stopped and inspect the message and rollback ZIP |
| `6` | Restore failed and the command could not fully put the old files back | Treat this as an incident; do not start the application until the files are checked manually |

No non-zero result should be treated as a successful backup or restore.

## Check the application after a restore

Keep the application stopped until the restore command reports success. Before
it reports success, the command checks the restored database structure, record
counts, database links, and image files.

Start the application again. Use only test accounts that were created for this
purpose. Complete these five checks:

1. **Sign-in:** sign in and out as a test learner and a test administrator.
   Check that both accounts have the correct permissions. Also check that a
   wrong password is rejected.
2. **Content:** compare the number of adventures and personas with the number
   recorded before the restore. Open one known adventure and check its scenes.
3. **Learner progress:** check the learner's planned, started, and completed
   adventures and scene progress.
4. **Completed conversation:** open one known completed conversation and its
   feedback. Do not send a new AI message during this check.
5. **Images:** check that at least one adventure image and one persona image
   load correctly in both the administrator and learner pages.

Keep the rollback ZIP until these checks have passed. If no test account with
known data exists, record that the checks could not be completed. Do not open a
real learner's private conversation just to complete a test.

## Practise a restore without changing the real application

A practice restore answers this question: “Can this backup be restored?” It
must not change the database or images used by the real application.

The procedure below makes a temporary copy under `/tmp`. The backup replaces
the database and images **inside that temporary copy only**. Nothing from the
temporary copy is moved back to the real application. There is no final swap
with the live database.

The temporary copy contains:

- a copy of the program folders `src`, `templates`, and `static`; and
- a copy of `data/linguadventure.sqlite` named `drill.sqlite`.

The copy of the existing database is needed so the practice restore can also
test creation of a rollback ZIP. The restore command is given the full path to
`drill.sqlite`, so it cannot select the real database by mistake.

### Step 1: prepare

1. Make and verify a normal backup.
2. Stop the local application as described in
   [How to stop the application](#how-to-stop-the-application).
3. Open a terminal in the LinguAdventure repository root.
4. Choose the dated backup folder that you want to test.

Then run:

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
that `APPLICATION_ZIP` points to the ZIP you want to test.

### Step 2: restore into the temporary copy

The next commands use the longer internal Flask form only because they must
point to `drill.sqlite`. They do not use `data/linguadventure.sqlite` from the
real application.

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

If either command reports an error, stop the test and keep the temporary folder
and log file for investigation.

### Step 3: start the temporary copy

Start the copied application on local port `5051`:

```bash
(
  cd "$DRILL_ROOT/app"
  env PYTHONPATH="$DRILL_ROOT/app" \
    FLASK_SECRET_KEY="recovery-drill-only-secret" \
    LINGUADVENTURE_LOG_FILE="$DRILL_ROOT/drill.log" \
    "$FLASK" --app "$DRILL_APP" run --host 127.0.0.1 --port 5051
)
```

Open `http://127.0.0.1:5051` and complete the five checks from
[Check the application after a restore](#check-the-application-after-a-restore).
This server uses the temporary `drill.sqlite` database. It does not use the real
database. Press `Ctrl-C` in this terminal when the checks are complete.

### Step 4: finish the practice test

Record:

- which backup was tested;
- when the test started and finished;
- how long the restore took;
- whether all five checks passed; and
- any problem that must be fixed.

Restart the real application with the same method that is normally used to
start it. Delete the exact temporary directory shown in `DRILL_ROOT` only after
you have saved any logs needed for investigation. Never delete a broad path
such as `/tmp` itself.

The team must also decide:

- **Recovery point:** how old may the newest usable backup be?
- **Recovery time:** how long may it take to restore service?

## Work that still has to be set up on the server

LinguAdventure can create, check, and restore a backup. It does not yet run
backups automatically. It also does not encrypt them, copy them to another
location, delete old files, or send an alert when a backup is missing. The
person who manages the server must set up these tasks.

At minimum:

- keep an encrypted copy on another device or storage service;
- never overwrite an older backup without a clear rule;
- decide how long daily, weekly, monthly, and rollback files are kept;
- send an alert when a command fails or an expected backup is missing;
- practise restoration at least every three months and after important database
  or deployment changes; and
- securely delete expired files only after confirming that they are not needed
  for a rollback or investigation.

If the application later moves from SQLite to PostgreSQL, this procedure must
be replaced with a PostgreSQL-specific backup and restore procedure.

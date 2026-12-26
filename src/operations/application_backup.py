"""Versioned full-state backup inspection, creation, and restoration."""

from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import stat
import tempfile
from typing import Literal
from urllib.parse import urlparse
from uuid import uuid4
import zipfile

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator


REQUIRED_TABLES = {
    "student",
    "adventure_family",
    "persona_family",
    "adventure",
    "persona",
    "scene",
    "student_adventure",
    "session",
    "message",
}
DATABASE_MEMBER = "database/linguadventure.sqlite"
MANIFEST_MEMBER = "manifest.json"
MAX_ARCHIVE_MEMBERS = 100_000
MAX_UNCOMPRESSED_BYTES = 20 * 1024 * 1024 * 1024
MAX_COMPRESSION_RATIO = 200
COMPRESSION_RATIO_MIN_BYTES = 1024 * 1024


class ApplicationBackupError(RuntimeError):
    """Base error for application-backup operations."""


class ApplicationBackupValidationError(ApplicationBackupError):
    """The supplied application-backup archive is not safe or valid."""


class ApplicationBackupCreationError(ApplicationBackupError):
    """A complete application-backup archive could not be created."""


class ApplicationRestoreError(ApplicationBackupError):
    """Application restoration failed or was rolled back."""


class ApplicationRestoreRolledBackError(ApplicationRestoreError):
    """Restore publication failed and every original target was restored."""


class ApplicationRestoreNeedsAttentionError(ApplicationRestoreError):
    """Restore failed and automatic rollback was not fully successful."""


class ApplicationBackupModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BackupFile(ApplicationBackupModel):
    path: str
    size_bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class BackupDatabase(BackupFile):
    schema_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    table_counts: dict[str, int]
    administrator_count: int = Field(ge=0)


class BackupAsset(BackupFile):
    category: Literal["adventures", "personas"]


class ApplicationBackupV1(ApplicationBackupModel):
    format: Literal["linguadventure-application-backup"]
    schema_version: Literal[1]
    created_at: datetime
    content_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    database: BackupDatabase
    assets: list[BackupAsset]

    def expected_content_digest(self) -> str:
        canonical = json.dumps(
            self.model_dump(
                mode="json",
                exclude={"created_at", "content_digest"},
            ),
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        return hashlib.sha256(canonical).hexdigest()

    @model_validator(mode="after")
    def manifest_is_consistent(self):
        if self.content_digest != self.expected_content_digest():
            raise ValueError("application backup content digest does not match")
        if self.database.path != DATABASE_MEMBER:
            raise ValueError("application backup database path is invalid")
        paths = [asset.path for asset in self.assets]
        if len(set(paths)) != len(paths):
            raise ValueError("application backup asset paths must be unique")
        for asset in self.assets:
            expected_prefix = f"static/images/{asset.category}/"
            if not asset.path.startswith(expected_prefix):
                raise ValueError("application backup asset category is invalid")
            _validate_member_path(asset.path)
        return self


class ApplicationBackupInspection(ApplicationBackupModel):
    created_at: datetime
    content_digest: str
    database_bytes: int
    table_counts: dict[str, int]
    administrator_count: int
    asset_count: int
    asset_bytes: int
    warnings: list[str]
    blockers: list[str]
    can_restore: bool


class ApplicationBackupResult(ApplicationBackupModel):
    archive_path: Path
    content_digest: str
    database_bytes: int
    table_counts: dict[str, int]
    administrator_count: int
    asset_count: int
    asset_bytes: int


class ApplicationRestoreResult(ApplicationBackupModel):
    executed: bool
    content_digest: str
    table_counts: dict[str, int]
    asset_count: int
    warnings: list[str]
    blockers: list[str]
    can_restore: bool
    rollback_path: Path | None = None


def _validate_member_path(name: str) -> None:
    path = PurePosixPath(name)
    if (
        not name
        or "\\" in name
        or path.is_absolute()
        or ".." in path.parts
        or "." in path.parts
    ):
        raise ApplicationBackupValidationError(
            f"unsafe archive path: {name!r}"
        )


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_stream(source) -> str:
    digest = hashlib.sha256()
    for chunk in iter(lambda: source.read(1024 * 1024), b""):
        digest.update(chunk)
    return digest.hexdigest()


def _quoted_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def _database_metadata(path: Path) -> tuple[str, dict[str, int]]:
    try:
        with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as connection:
            integrity = connection.execute("PRAGMA integrity_check").fetchall()
            if integrity != [("ok",)]:
                raise ApplicationBackupValidationError(
                    "application backup database failed integrity_check"
                )
            foreign_key_errors = connection.execute(
                "PRAGMA foreign_key_check"
            ).fetchall()
            if foreign_key_errors:
                raise ApplicationBackupValidationError(
                    "application backup database has foreign-key violations"
                )
            tables = sorted(
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master "
                    "WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                )
            )
            missing = REQUIRED_TABLES - set(tables)
            if missing:
                raise ApplicationBackupValidationError(
                    "application backup database is missing tables: "
                    + ", ".join(sorted(missing))
                )
            schema = []
            counts: dict[str, int] = {}
            for table in tables:
                quoted = _quoted_identifier(table)
                columns = connection.execute(
                    f"PRAGMA table_info({quoted})"
                ).fetchall()
                foreign_keys = connection.execute(
                    f"PRAGMA foreign_key_list({quoted})"
                ).fetchall()
                indexes = []
                for index_row in connection.execute(
                    f"PRAGMA index_list({quoted})"
                ).fetchall():
                    index_name = index_row[1]
                    index_columns = connection.execute(
                        f"PRAGMA index_info({_quoted_identifier(index_name)})"
                    ).fetchall()
                    indexes.append((index_row, index_columns))
                schema.append((table, columns, foreign_keys, indexes))
                counts[table] = int(
                    connection.execute(
                        f"SELECT COUNT(*) FROM {quoted}"
                    ).fetchone()[0]
                )
    except ApplicationBackupValidationError:
        raise
    except sqlite3.Error as exc:
        raise ApplicationBackupValidationError(
            "application backup database is not valid SQLite"
        ) from exc
    canonical = json.dumps(
        schema,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest(), counts


def database_schema_fingerprint(path: str | Path) -> str:
    """Return the normalized schema fingerprint for a SQLite database."""

    fingerprint, _counts = _database_metadata(Path(path).resolve())
    return fingerprint


def _administrator_count(path: Path) -> int:
    try:
        with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as connection:
            columns = {
                row[1]
                for row in connection.execute("PRAGMA table_info(student)")
            }
            if "is_admin" not in columns:
                return 0
            return int(
                connection.execute(
                    "SELECT COUNT(*) FROM student WHERE is_admin = 1"
                ).fetchone()[0]
            )
    except sqlite3.Error as exc:
        raise ApplicationBackupValidationError(
            "administrator count could not be inspected"
        ) from exc


def _snapshot_database(source_path: Path, destination_path: Path) -> None:
    try:
        with (
            sqlite3.connect(
                f"file:{source_path}?mode=ro",
                uri=True,
            ) as source,
            sqlite3.connect(destination_path) as destination,
        ):
            source.backup(destination)
    except sqlite3.Error as exc:
        raise ApplicationBackupCreationError(
            "SQLite snapshot creation failed"
        ) from exc


def _copy_managed_assets(
    static_root: Path,
    staging_root: Path,
) -> list[BackupAsset]:
    assets: list[BackupAsset] = []
    for category in ("adventures", "personas"):
        category_root = static_root / "images" / category
        if not category_root.exists():
            continue
        if category_root.is_symlink() or not category_root.is_dir():
            raise ApplicationBackupCreationError(
                f"managed {category} image root is not a regular directory"
            )
        for source in sorted(category_root.rglob("*")):
            if source.is_symlink():
                raise ApplicationBackupCreationError(
                    "managed image symlinks are not supported"
                )
            if source.is_dir():
                continue
            if not source.is_file():
                raise ApplicationBackupCreationError(
                    "managed image path is not a regular file"
                )
            relative = source.relative_to(category_root)
            archive_path = (
                PurePosixPath("static")
                / "images"
                / category
                / PurePosixPath(relative.as_posix())
            ).as_posix()
            _validate_member_path(archive_path)
            before = source.stat()
            destination = staging_root / archive_path
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, destination)
            after = source.stat()
            source_digest = _sha256_file(source)
            destination_digest = _sha256_file(destination)
            if (
                before.st_size != after.st_size
                or before.st_mtime_ns != after.st_mtime_ns
                or source_digest != destination_digest
            ):
                raise ApplicationBackupCreationError(
                    f"managed image changed during backup: {relative}"
                )
            assets.append(BackupAsset(
                path=archive_path,
                category=category,
                size_bytes=destination.stat().st_size,
                sha256=destination_digest,
            ))
    return assets


def _validate_snapshot_image_references(
    database_path: Path,
    assets: list[BackupAsset],
) -> None:
    captured = {asset.path for asset in assets}
    try:
        with sqlite3.connect(
            f"file:{database_path}?mode=ro",
            uri=True,
        ) as connection:
            for table, category in (
                ("adventure", "adventures"),
                ("persona", "personas"),
            ):
                columns = {
                    row[1]
                    for row in connection.execute(
                        f"PRAGMA table_info({_quoted_identifier(table)})"
                    )
                }
                if "image_url" not in columns:
                    continue
                for (image_url,) in connection.execute(
                    f"SELECT image_url FROM {_quoted_identifier(table)} "
                    "WHERE image_url IS NOT NULL AND image_url != ''"
                ):
                    image_path = urlparse(str(image_url)).path
                    prefix = f"/static/images/{category}/"
                    if not image_path.startswith(prefix):
                        continue
                    archive_path = image_path.removeprefix("/")
                    _validate_member_path(archive_path)
                    if archive_path not in captured:
                        raise ApplicationBackupCreationError(
                            "referenced managed image is missing from the "
                            f"backup: {archive_path}"
                        )
    except ApplicationBackupError:
        raise
    except sqlite3.Error as exc:
        raise ApplicationBackupCreationError(
            "managed image references could not be inspected"
        ) from exc


def create_application_backup(
    database_path: str | Path,
    static_root: str | Path,
    output_path: str | Path,
) -> ApplicationBackupResult:
    """Create and atomically publish a full persisted-state backup."""

    database_path = Path(database_path).resolve()
    static_root = Path(static_root).resolve()
    output_path = Path(output_path).resolve()
    managed_roots = [
        static_root / "images" / "adventures",
        static_root / "images" / "personas",
    ]
    if not database_path.is_file():
        raise ApplicationBackupCreationError("SQLite database does not exist")
    if output_path.exists():
        raise ApplicationBackupCreationError("backup output already exists")
    if output_path == database_path or any(
        output_path.is_relative_to(root) for root in managed_roots
    ):
        raise ApplicationBackupCreationError("backup output path is unsafe")
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ApplicationBackupCreationError(
            "backup output directory is unavailable: "
            f"{output_path.parent} (check the path and write permissions)"
        ) from exc

    temporary_archive: Path | None = None
    try:
        with tempfile.TemporaryDirectory(
            prefix=".application-backup-",
            dir=output_path.parent,
        ) as temporary_directory:
            staging_root = Path(temporary_directory)
            snapshot_path = staging_root / DATABASE_MEMBER
            snapshot_path.parent.mkdir(parents=True)
            _snapshot_database(database_path, snapshot_path)
            schema_fingerprint, table_counts = _database_metadata(snapshot_path)
            assets = _copy_managed_assets(static_root, staging_root)
            _validate_snapshot_image_references(snapshot_path, assets)
            database = BackupDatabase(
                path=DATABASE_MEMBER,
                size_bytes=snapshot_path.stat().st_size,
                sha256=_sha256_file(snapshot_path),
                schema_fingerprint=schema_fingerprint,
                table_counts=table_counts,
                administrator_count=_administrator_count(snapshot_path),
            )
            manifest = ApplicationBackupV1.model_construct(
                format="linguadventure-application-backup",
                schema_version=1,
                created_at=datetime.now(UTC),
                content_digest="0" * 64,
                database=database,
                assets=assets,
            )
            payload = manifest.model_dump(mode="json")
            payload["content_digest"] = manifest.expected_content_digest()
            manifest = ApplicationBackupV1.model_validate(payload)

            descriptor, temporary_name = tempfile.mkstemp(
                prefix=f".{output_path.name}.",
                suffix=".tmp",
                dir=output_path.parent,
            )
            os.close(descriptor)
            temporary_archive = Path(temporary_name)
            with zipfile.ZipFile(
                temporary_archive,
                "w",
                compression=zipfile.ZIP_DEFLATED,
            ) as archive:
                archive.write(
                    snapshot_path,
                    DATABASE_MEMBER,
                    compress_type=zipfile.ZIP_STORED,
                )
                for asset in assets:
                    archive.write(staging_root / asset.path, asset.path)
                archive.writestr(
                    MANIFEST_MEMBER,
                    manifest.model_dump_json(indent=2) + "\n",
                )
            temporary_archive.chmod(0o600)
            os.replace(temporary_archive, output_path)
            temporary_archive = None
    except ApplicationBackupError:
        raise
    except Exception as exc:
        raise ApplicationBackupCreationError(
            "application backup creation failed"
        ) from exc
    finally:
        if temporary_archive is not None:
            try:
                temporary_archive.unlink()
            except FileNotFoundError:
                pass

    return ApplicationBackupResult(
        archive_path=output_path,
        content_digest=manifest.content_digest,
        database_bytes=database.size_bytes,
        table_counts=table_counts,
        administrator_count=database.administrator_count,
        asset_count=len(assets),
        asset_bytes=sum(asset.size_bytes for asset in assets),
    )


def _validated_members(archive: zipfile.ZipFile) -> dict[str, zipfile.ZipInfo]:
    members = archive.infolist()
    if len(members) > MAX_ARCHIVE_MEMBERS:
        raise ApplicationBackupValidationError(
            "application backup contains too many members"
        )
    if sum(member.file_size for member in members) > MAX_UNCOMPRESSED_BYTES:
        raise ApplicationBackupValidationError(
            "application backup is too large when extracted"
        )
    validated: dict[str, zipfile.ZipInfo] = {}
    for member in members:
        _validate_member_path(member.filename)
        if member.filename in validated:
            raise ApplicationBackupValidationError(
                f"duplicate archive member: {member.filename!r}"
            )
        if member.is_dir() or member.flag_bits & 0x1:
            raise ApplicationBackupValidationError(
                f"unsupported archive member: {member.filename!r}"
            )
        if (
            member.file_size >= COMPRESSION_RATIO_MIN_BYTES
            and member.compress_size > 0
            and member.file_size / member.compress_size
            > MAX_COMPRESSION_RATIO
        ):
            raise ApplicationBackupValidationError(
                f"archive member exceeds the compression ratio limit: "
                f"{member.filename!r}"
            )
        mode = (member.external_attr >> 16) & 0xFFFF
        file_type = stat.S_IFMT(mode)
        if file_type not in (0, stat.S_IFREG):
            raise ApplicationBackupValidationError(
                f"unsupported archive member: {member.filename!r}"
            )
        validated[member.filename] = member
    return validated


def inspect_application_backup(
    archive_path: str | Path,
    *,
    expected_schema_fingerprint: str | None = None,
) -> ApplicationBackupInspection:
    """Validate an application-backup archive without extracting targets."""

    archive_path = Path(archive_path)
    try:
        with zipfile.ZipFile(archive_path, "r") as archive:
            members = _validated_members(archive)
            if MANIFEST_MEMBER not in members:
                raise ApplicationBackupValidationError(
                    "application backup manifest is missing"
                )
            try:
                manifest = ApplicationBackupV1.model_validate_json(
                    archive.read(MANIFEST_MEMBER)
                )
            except (ValidationError, ValueError) as exc:
                raise ApplicationBackupValidationError(
                    "application backup manifest is invalid"
                ) from exc
            expected_members = {
                MANIFEST_MEMBER,
                manifest.database.path,
                *(asset.path for asset in manifest.assets),
            }
            if set(members) != expected_members:
                raise ApplicationBackupValidationError(
                    "application backup members do not match the manifest"
                )
            entries = [manifest.database, *manifest.assets]
            for entry in entries:
                member = members[entry.path]
                if member.file_size != entry.size_bytes:
                    raise ApplicationBackupValidationError(
                        f"application backup size mismatch: {entry.path}"
                    )
                with archive.open(member, "r") as source:
                    if _sha256_stream(source) != entry.sha256:
                        raise ApplicationBackupValidationError(
                            f"application backup hash mismatch: {entry.path}"
                        )
            with tempfile.TemporaryDirectory(
                prefix=".application-backup-inspect-"
            ) as temporary_directory:
                database_path = Path(temporary_directory) / "database.sqlite"
                with (
                    archive.open(manifest.database.path, "r") as source,
                    database_path.open("wb") as destination,
                ):
                    shutil.copyfileobj(source, destination)
                schema_fingerprint, table_counts = _database_metadata(
                    database_path
                )
                administrator_count = _administrator_count(database_path)
            if schema_fingerprint != manifest.database.schema_fingerprint:
                raise ApplicationBackupValidationError(
                    "application backup schema fingerprint does not match"
                )
            if table_counts != manifest.database.table_counts:
                raise ApplicationBackupValidationError(
                    "application backup table counts do not match"
                )
            if administrator_count != manifest.database.administrator_count:
                raise ApplicationBackupValidationError(
                    "application backup administrator count does not match"
                )
            blockers = []
            if (
                expected_schema_fingerprint is not None
                and schema_fingerprint != expected_schema_fingerprint
            ):
                blockers.append(
                    "The backup database schema is incompatible with this "
                    "application version."
                )
    except ApplicationBackupValidationError:
        raise
    except (OSError, zipfile.BadZipFile) as exc:
        raise ApplicationBackupValidationError(
            "application backup is not a readable ZIP archive"
        ) from exc
    return ApplicationBackupInspection(
        created_at=manifest.created_at,
        content_digest=manifest.content_digest,
        database_bytes=manifest.database.size_bytes,
        table_counts=manifest.database.table_counts,
        administrator_count=manifest.database.administrator_count,
        asset_count=len(manifest.assets),
        asset_bytes=sum(asset.size_bytes for asset in manifest.assets),
        warnings=[
            "Unfinished in-memory conversations are not included."
        ],
        blockers=blockers,
        can_restore=not blockers,
    )


def _read_manifest(archive_path: Path) -> ApplicationBackupV1:
    try:
        with zipfile.ZipFile(archive_path, "r") as archive:
            return ApplicationBackupV1.model_validate_json(
                archive.read(MANIFEST_MEMBER)
            )
    except (OSError, KeyError, zipfile.BadZipFile, ValidationError) as exc:
        raise ApplicationBackupValidationError(
            "application backup manifest is invalid"
        ) from exc


def _create_raw_rollback(
    database_path: Path,
    static_root: Path,
    output_path: Path,
) -> None:
    """Preserve current raw targets even when SQLite validation is impossible."""

    if output_path.exists():
        raise ApplicationRestoreError("rollback output already exists")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_archive: Path | None = None
    try:
        with tempfile.TemporaryDirectory(
            prefix=".raw-rollback-",
            dir=output_path.parent,
        ) as temporary_directory:
            staging_root = Path(temporary_directory)
            staged_database = staging_root / DATABASE_MEMBER
            staged_database.parent.mkdir(parents=True)
            before = database_path.stat()
            shutil.copyfile(database_path, staged_database)
            after = database_path.stat()
            source_digest = _sha256_file(database_path)
            database_digest = _sha256_file(staged_database)
            if (
                before.st_size != after.st_size
                or before.st_mtime_ns != after.st_mtime_ns
                or source_digest != database_digest
            ):
                raise ApplicationRestoreError(
                    "target database changed during raw rollback capture"
                )
            assets = _copy_managed_assets(static_root, staging_root)
            manifest = {
                "format": "linguadventure-raw-pre-restore-rollback",
                "schema_version": 1,
                "created_at": datetime.now(UTC).isoformat(),
                "database": {
                    "path": DATABASE_MEMBER,
                    "size_bytes": staged_database.stat().st_size,
                    "sha256": database_digest,
                },
                "assets": [asset.model_dump(mode="json") for asset in assets],
                "warning": (
                    "The original database was not valid enough for a normal "
                    "application backup. Preserve this archive for forensic "
                    "or manual recovery."
                ),
            }
            descriptor, temporary_name = tempfile.mkstemp(
                prefix=f".{output_path.name}.",
                suffix=".tmp",
                dir=output_path.parent,
            )
            os.close(descriptor)
            temporary_archive = Path(temporary_name)
            with zipfile.ZipFile(
                temporary_archive,
                "w",
                compression=zipfile.ZIP_DEFLATED,
            ) as archive:
                archive.write(
                    staged_database,
                    DATABASE_MEMBER,
                    compress_type=zipfile.ZIP_STORED,
                )
                for asset in assets:
                    archive.write(staging_root / asset.path, asset.path)
                archive.writestr(
                    MANIFEST_MEMBER,
                    json.dumps(manifest, indent=2, sort_keys=True) + "\n",
                )
            temporary_archive.chmod(0o600)
            os.replace(temporary_archive, output_path)
            temporary_archive = None
    except ApplicationBackupError:
        raise
    except Exception as exc:
        raise ApplicationRestoreError(
            "raw pre-restore rollback capture failed"
        ) from exc
    finally:
        if temporary_archive is not None:
            try:
                temporary_archive.unlink()
            except FileNotFoundError:
                pass


def _remove_target(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        try:
            path.unlink()
        except FileNotFoundError:
            pass


def _verify_installed_assets(
    static_root: Path,
    manifest: ApplicationBackupV1,
) -> None:
    expected = {asset.path: asset for asset in manifest.assets}
    actual: set[str] = set()
    for category in ("adventures", "personas"):
        root = static_root / "images" / category
        if not root.is_dir() or root.is_symlink():
            raise ApplicationRestoreError(
                f"restored {category} image directory is invalid"
            )
        for path in root.rglob("*"):
            if path.is_symlink() or (not path.is_dir() and not path.is_file()):
                raise ApplicationRestoreError(
                    "restored managed image path is invalid"
                )
            if path.is_file():
                relative = (
                    PurePosixPath("static")
                    / "images"
                    / category
                    / PurePosixPath(path.relative_to(root).as_posix())
                ).as_posix()
                actual.add(relative)
    if actual != set(expected):
        raise ApplicationRestoreError(
            "restored managed image set does not match the backup"
        )
    for relative, asset in expected.items():
        path = static_root / PurePosixPath(relative).relative_to("static")
        if path.stat().st_size != asset.size_bytes:
            raise ApplicationRestoreError(
                f"restored managed image size mismatch: {relative}"
            )
        if _sha256_file(path) != asset.sha256:
            raise ApplicationRestoreError(
                f"restored managed image hash mismatch: {relative}"
            )


def restore_application_backup(
    archive_path: str | Path,
    database_path: str | Path,
    static_root: str | Path,
    *,
    execute: bool,
    confirmation: str | None = None,
    rollback_output: str | Path | None = None,
    expected_schema_fingerprint: str | None = None,
) -> ApplicationRestoreResult:
    """Inspect or atomically restore persisted state from a verified bundle."""

    archive_path = Path(archive_path).resolve()
    database_path = Path(database_path).resolve()
    static_root = Path(static_root).resolve()
    inspection = inspect_application_backup(
        archive_path,
        expected_schema_fingerprint=expected_schema_fingerprint,
    )
    manifest = _read_manifest(archive_path)
    if not execute:
        return ApplicationRestoreResult(
            executed=False,
            content_digest=inspection.content_digest,
            table_counts=inspection.table_counts,
            asset_count=inspection.asset_count,
            warnings=inspection.warnings,
            blockers=inspection.blockers,
            can_restore=inspection.can_restore,
        )
    if not inspection.can_restore:
        raise ApplicationRestoreError("application backup is incompatible")
    if confirmation != "RESTORE FULL APPLICATION":
        raise ApplicationRestoreError(
            "confirmation must be exactly 'RESTORE FULL APPLICATION'"
        )
    if rollback_output is None:
        raise ApplicationRestoreError("a rollback output path is required")
    rollback_path = Path(rollback_output).resolve()
    if rollback_path == archive_path:
        raise ApplicationRestoreError(
            "rollback output must differ from the restore archive"
        )
    managed_roots = [
        static_root / "images" / "adventures",
        static_root / "images" / "personas",
    ]
    if rollback_path == database_path or any(
        rollback_path.is_relative_to(root) for root in managed_roots
    ):
        raise ApplicationRestoreError("rollback output path is unsafe")
    if archive_path == database_path or any(
        archive_path.is_relative_to(root) for root in managed_roots
    ):
        raise ApplicationRestoreError("restore archive path is unsafe")
    if not database_path.is_file():
        raise ApplicationRestoreError(
            "the target SQLite database does not exist"
        )
    sqlite_sidecars = [
        Path(f"{database_path}{suffix}")
        for suffix in ("-journal", "-wal", "-shm")
    ]
    if any(path.exists() for path in sqlite_sidecars):
        raise ApplicationRestoreError(
            "SQLite sidecar files are present; stop the application and "
            "checkpoint or close the database before restoring"
        )

    try:
        create_application_backup(
            database_path,
            static_root,
            rollback_path,
        )
    except ApplicationBackupError as exc:
        try:
            _create_raw_rollback(
                database_path,
                static_root,
                rollback_path,
            )
        except ApplicationBackupError as raw_exc:
            raise ApplicationRestoreError(
                "pre-restore rollback backup could not be created"
            ) from raw_exc

    database_path.parent.mkdir(parents=True, exist_ok=True)
    images_parent = static_root / "images"
    images_parent.mkdir(parents=True, exist_ok=True)
    token = uuid4().hex
    old_database = database_path.with_name(
        f".{database_path.name}.pre-restore-{token}"
    )
    old_categories = {
        category: images_parent / f".{category}.pre-restore-{token}"
        for category in ("adventures", "personas")
    }
    moved_originals: list[tuple[Path, Path]] = []
    published: list[Path] = []

    try:
        with (
            tempfile.TemporaryDirectory(
                prefix=".application-restore-db-",
                dir=database_path.parent,
            ) as database_staging_directory,
            tempfile.TemporaryDirectory(
                prefix=".application-restore-images-",
                dir=images_parent,
            ) as image_staging_directory,
        ):
            staged_database = (
                Path(database_staging_directory) / database_path.name
            )
            staged_images = Path(image_staging_directory)
            staged_categories = {
                category: staged_images / category
                for category in ("adventures", "personas")
            }
            for path in staged_categories.values():
                path.mkdir(parents=True)
            with zipfile.ZipFile(archive_path, "r") as archive:
                with (
                    archive.open(manifest.database.path, "r") as source,
                    staged_database.open("wb") as destination,
                ):
                    shutil.copyfileobj(source, destination)
                for asset in manifest.assets:
                    relative = PurePosixPath(asset.path).relative_to(
                        "static/images"
                    )
                    destination = staged_images / relative
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    with (
                        archive.open(asset.path, "r") as source,
                        destination.open("wb") as target,
                    ):
                        shutil.copyfileobj(source, target)

            schema_fingerprint, counts = _database_metadata(staged_database)
            if (
                schema_fingerprint != manifest.database.schema_fingerprint
                or counts != manifest.database.table_counts
            ):
                raise ApplicationRestoreError(
                    "staged database does not match the backup"
                )

            os.replace(database_path, old_database)
            moved_originals.append((old_database, database_path))
            for category in ("adventures", "personas"):
                target = images_parent / category
                if target.exists():
                    os.replace(target, old_categories[category])
                    moved_originals.append(
                        (old_categories[category], target)
                    )

            os.replace(staged_database, database_path)
            published.append(database_path)
            for category in ("adventures", "personas"):
                target = images_parent / category
                os.replace(staged_categories[category], target)
                published.append(target)

            installed_fingerprint, installed_counts = _database_metadata(
                database_path
            )
            if (
                installed_fingerprint != manifest.database.schema_fingerprint
                or installed_counts != manifest.database.table_counts
                or _sha256_file(database_path) != manifest.database.sha256
            ):
                raise ApplicationRestoreError(
                    "installed database does not match the backup"
                )
            _verify_installed_assets(static_root, manifest)
    except Exception as exc:
        for path in reversed(published):
            _remove_target(path)
        rollback_failure = None
        for saved, target in reversed(moved_originals):
            try:
                os.replace(saved, target)
            except OSError as rollback_exc:
                rollback_failure = rollback_exc
        if rollback_failure is not None:
            raise ApplicationRestoreNeedsAttentionError(
                "restore failed and automatic rollback needs operator attention"
            ) from rollback_failure
        if moved_originals:
            raise ApplicationRestoreRolledBackError(
                "application restore failed and original targets were restored"
            ) from exc
        if isinstance(exc, ApplicationBackupError):
            raise
        raise ApplicationRestoreError(
            "application restore failed and original targets were restored"
        ) from exc

    for saved, _target in moved_originals:
        _remove_target(saved)
    return ApplicationRestoreResult(
        executed=True,
        content_digest=inspection.content_digest,
        table_counts=inspection.table_counts,
        asset_count=inspection.asset_count,
        warnings=inspection.warnings,
        blockers=[],
        can_restore=True,
        rollback_path=rollback_path,
    )

"""备份 HTTP 支撑：本地备份目录、创建/列表/校验、恢复到受控恢复目录。

所有接口只面向实例管理员（由 :mod:`app.api.s3_ops` 的依赖检查角色）。安全约定：

- 备份文件固定写入 ``<db_path.parent>/backups/q1-backup-<UTC时间戳>.zip``，只返回
  备份 ID、文件名、大小、SHA-256 与 manifest 摘要；不返回本机绝对路径、整库内容或密钥；
- 列表只扫描目录中符合固定命名规则的 ``.zip``（忽略其他文件与临时文件）；
- 恢复只允许恢复到 ``<db_path.parent>/restore/<target_name>``，目标名是单段安全
  字符（``[A-Za-z0-9_-]``），绝不覆盖正在运行的库或资产目录；目标已存在则 409；
- 恢复必须先写确认短语 ``RESTORE``；备份包先完整校验，失败不触碰目标；
- 日志只记录备份 ID、大小、文件数与目标名（均为受控短值），不记录路径。
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app import backup as backup_mod
from app.backup import BackupError, create_backup, restore_backup, verify_backup
from app.config import Settings
from app.errors import AppError, ConflictError, NotFoundError, UnprocessableError

logger = logging.getLogger(__name__)

#: 备份目录名与恢复根目录名（都位于主库所在目录下）。
BACKUPS_DIR_NAME = "backups"
RESTORE_DIR_NAME = "restore"
#: 恢复请求必须携带的确认短语。
RESTORE_CONFIRM_PHRASE = "RESTORE"
#: 备份 ID 的固定格式（文件名去掉 ``.zip``）；仅允许服务端生成的命名。
BACKUP_ID_PATTERN = r"^q1-backup-\d{8}T\d{12}Z(?:-\d{1,4})?$"
#: 恢复目标名单段格式（不允许路径分隔符、点或前导连字符）。
TARGET_NAME_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$"

_BACKUP_ID_RE = re.compile(BACKUP_ID_PATTERN)
_TARGET_NAME_RE = re.compile(TARGET_NAME_PATTERN)
_BACKUP_ID_PREFIX = "q1-backup-"
_STAMP_FORMAT = "%Y%m%dT%H%M%S%fZ"
_CHUNK_SIZE = 1024 * 1024

_BACKUP_NOT_FOUND_MESSAGE = "Backup not found"
_INVALID_BACKUP_ID_MESSAGE = "Invalid backup id"
_CONFIRMATION_MESSAGE = "Restore confirmation phrase is required"
_INVALID_TARGET_MESSAGE = "Invalid restore target name"


def backups_dir(settings: Settings) -> Path:
    """本地备份目录（``<db_path.parent>/backups``；不自动创建）。"""
    return settings.db_path.parent / BACKUPS_DIR_NAME


def restore_root(settings: Settings) -> Path:
    """受控恢复根目录（``<db_path.parent>/restore``；不自动创建）。"""
    return settings.db_path.parent / RESTORE_DIR_NAME


def _sha256_and_size(path: Path) -> tuple[int, str]:
    """流式计算文件大小与 SHA-256（只读）。"""
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(_CHUNK_SIZE)
            if not chunk:
                break
            size += len(chunk)
            digest.update(chunk)
    return size, digest.hexdigest()


def backup_summary(manifest: dict[str, Any]) -> dict[str, Any]:
    """把 manifest 压缩为安全摘要（不含 blob 明细、路径或用户数据）。"""
    db_raw = manifest.get("db")
    db = db_raw if isinstance(db_raw, dict) else {}
    files_raw = manifest.get("files")
    files = files_raw if isinstance(files_raw, list) else []
    counts_raw = manifest.get("counts")
    counts = counts_raw if isinstance(counts_raw, dict) else {}
    versions_raw = db.get("schema_migrations")
    versions = versions_raw if isinstance(versions_raw, list) else []
    files_size = 0
    for item in files:
        if isinstance(item, dict) and isinstance(item.get("size_bytes"), int):
            files_size += int(item["size_bytes"])
    return {
        "format": str(manifest.get("format", "")),
        "created_at": str(manifest.get("created_at", "")),
        "app_version": str(manifest.get("app_version", "")),
        "db": {
            "size_bytes": int(db.get("size_bytes", 0) or 0),
            "sha256": str(db.get("sha256", "")),
            "schema_migrations": [int(version) for version in versions],
        },
        "files_count": len(files),
        "files_size_bytes": files_size,
        "counts": {str(key): int(value) for key, value in counts.items() if isinstance(value, int)},
    }


def _new_backup_id(now: datetime | None = None) -> str:
    moment = now if now is not None else datetime.now(UTC)
    return f"{_BACKUP_ID_PREFIX}{moment.astimezone(UTC).strftime(_STAMP_FORMAT)}"


def _backup_create_error(exc: BackupError) -> AppError:
    """把创建备份时的 ``BackupError`` 映射为统一安全错误（details 只含稳定 code）。"""
    if exc.code == "INVALID_ARGUMENT":
        return UnprocessableError(
            "BACKUP_REQUEST_INVALID", "Backup request is invalid", {"reason": exc.code}
        )
    return AppError("BACKUP_FAILED", "Backup could not be created", {"reason": exc.code})


def create_backup_file(settings: Settings) -> dict[str, Any]:
    """创建并立即校验一份本地备份，返回可公开的元数据（不含绝对路径）。"""
    directory = backups_dir(settings)
    base_id = _new_backup_id()
    backup_id = base_id
    for counter in range(1, 100):
        if not (directory / f"{backup_id}.zip").exists():
            break
        backup_id = f"{base_id}-{counter}"
    else:
        raise AppError("BACKUP_FAILED", "Backup could not be created", {"reason": "TARGET_EXISTS"})
    out_path = directory / f"{backup_id}.zip"
    try:
        manifest = create_backup(settings.db_path, settings.files_dir, out_path)
        verified = verify_backup(out_path)
    except BackupError as exc:
        try:
            out_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise _backup_create_error(exc) from exc
    if verified != manifest:
        try:
            out_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise AppError(
            "BACKUP_FAILED",
            "Backup could not be created",
            {"reason": "MANIFEST_MISMATCH"},
        )
    try:
        size_bytes, sha256 = _sha256_and_size(out_path)
    except OSError as exc:
        raise AppError(
            "BACKUP_FAILED", "Backup could not be created", {"reason": "IO_ERROR"}
        ) from exc
    summary = backup_summary(manifest)
    logger.info(
        "backup.created id=%s size_bytes=%d files=%d",
        backup_id,
        size_bytes,
        summary["files_count"],
    )
    return {
        "id": backup_id,
        "filename": out_path.name,
        "size_bytes": size_bytes,
        "sha256": sha256,
        "created_at": manifest["created_at"],
        "verified": True,
        "manifest": summary,
    }


def _parse_created_at(backup_id: str) -> str:
    """从备份 ID 的时间戳部分还原 UTC 时间字符串（ISO 8601 毫秒/微秒，+00:00）。"""
    stamp = backup_id[len(_BACKUP_ID_PREFIX) :].split("-", 1)[0]
    moment = datetime.strptime(stamp, _STAMP_FORMAT).replace(tzinfo=UTC)
    return moment.isoformat(timespec="microseconds")


def list_backups(
    settings: Settings,
    *,
    limit: int,
    cursor: str | None = None,
) -> tuple[list[dict[str, Any]], str | None, int]:
    """列出本地备份（按备份 ID 升序、游标分页；目录不存在返回空列表）。

    返回 ``(items, next_cursor, total)``；``total`` 为合法备份总数（不受分页影响）。
    """
    if limit < 1:
        raise ValueError("limit must be >= 1")
    directory = backups_dir(settings)
    try:
        if not directory.is_dir():
            return [], None, 0
        entries = list(directory.iterdir())
    except OSError:
        return [], None, 0
    parsed: list[dict[str, Any]] = []
    for entry in entries:
        name = entry.name
        if not name.endswith(".zip"):
            continue
        backup_id = name[:-4]
        if _BACKUP_ID_RE.fullmatch(backup_id) is None:
            continue
        try:
            if not entry.is_file():
                continue
            stat_result = entry.stat()
            created_at = _parse_created_at(backup_id)
        except (OSError, ValueError):
            continue
        parsed.append(
            {
                "id": backup_id,
                "filename": name,
                "size_bytes": int(stat_result.st_size),
                "created_at": created_at,
                "_mtime": stat_result.st_mtime_ns,
            }
        )
    parsed.sort(key=lambda item: (str(item["id"]), int(item["_mtime"])))
    total = len(parsed)
    if cursor:
        parsed = [item for item in parsed if str(item["id"]) > cursor]
    for item in parsed:
        item.pop("_mtime", None)
    if len(parsed) <= limit:
        return parsed, None, total
    page = parsed[:limit]
    return page, str(page[-1]["id"]), total


def resolve_backup_file(settings: Settings, backup_id: str) -> Path:
    """把备份 ID 解析为备份目录内的 ZIP 路径；非法 ID 或不存在抛安全错误。"""
    if not isinstance(backup_id, str) or _BACKUP_ID_RE.fullmatch(backup_id) is None:
        raise AppError("INVALID_BACKUP_ID", _INVALID_BACKUP_ID_MESSAGE)
    directory = backups_dir(settings)
    candidate = directory / f"{backup_id}.zip"
    try:
        resolved_dir = directory.resolve()
        resolved = candidate.resolve()
    except OSError as exc:
        raise NotFoundError("BACKUP_NOT_FOUND", _BACKUP_NOT_FOUND_MESSAGE) from exc
    if resolved.parent != resolved_dir or not resolved.is_file():
        raise NotFoundError("BACKUP_NOT_FOUND", _BACKUP_NOT_FOUND_MESSAGE)
    return resolved


def verify_backup_file(settings: Settings, backup_id: str) -> dict[str, Any]:
    """校验指定备份：损坏/篡改返回 ``valid=false`` 与稳定错误码（HTTP 仍 200）。"""
    archive = resolve_backup_file(settings, backup_id)
    try:
        manifest = verify_backup(archive)
    except BackupError as exc:
        return {
            "id": backup_id,
            "valid": False,
            "error_code": exc.code,
            "message": exc.message,
            "manifest": None,
        }
    return {
        "id": backup_id,
        "valid": True,
        "error_code": None,
        "message": None,
        "manifest": backup_summary(manifest),
    }


def _restore_error(exc: BackupError) -> AppError:
    """把恢复时的 ``BackupError`` 映射为统一安全错误。"""
    if exc.code == "TARGET_EXISTS":
        return ConflictError("RESTORE_TARGET_EXISTS", "Restore target already exists")
    if exc.code in ("TARGET_INVALID", "INVALID_ARGUMENT"):
        return UnprocessableError("RESTORE_TARGET_INVALID", "Restore target is invalid")
    if exc.code == "ROLLBACK_FAILED":
        return AppError("RESTORE_ROLLBACK_FAILED", "Restore failed and rollback did not complete")
    if exc.code in (
        "INVALID_BACKUP",
        "MANIFEST_INVALID",
        "CHECKSUM_MISMATCH",
        "UNSAFE_PATH",
        "DB_CORRUPT",
        "MISSING_ASSET",
        "COUNTS_MISMATCH",
        "SOURCE_INVALID",
    ):
        return UnprocessableError(
            "BACKUP_INVALID", "Backup verification failed", {"reason": exc.code}
        )
    return AppError("RESTORE_FAILED", "Restore failed")


def restore_backup_file(
    settings: Settings,
    backup_id: str,
    confirm: str,
    target_name: str | None = None,
) -> dict[str, Any]:
    """校验并把备份恢复到受控恢复目录的独立子目录（绝不覆盖运行库）。

    - 仅管理员可调用（由路由依赖保证）；
    - ``confirm`` 必须精确等于 ``RESTORE``，否则 422 ``CONFIRMATION_REQUIRED``；
    - 目标目录为 ``<db_path.parent>/restore/<target_name>``；未给 ``target_name`` 时
      生成 ``restore-<UTC时间戳>``；目标已有内容返回 409 ``RESTORE_TARGET_EXISTS``；
    - 先完整校验备份包（失败 422 ``BACKUP_INVALID``，不触碰目标），再以 ``force=False``
      恢复；返回恢复结果的计数、db 哈希与目标名，不返回绝对路径或整库。
    """
    if not isinstance(confirm, str) or confirm != RESTORE_CONFIRM_PHRASE:
        raise UnprocessableError("CONFIRMATION_REQUIRED", _CONFIRMATION_MESSAGE)
    archive = resolve_backup_file(settings, backup_id)
    if target_name is not None and (
        not isinstance(target_name, str) or _TARGET_NAME_RE.fullmatch(target_name) is None
    ):
        raise UnprocessableError("INVALID_TARGET_NAME", _INVALID_TARGET_MESSAGE)
    try:
        manifest = verify_backup(archive)
    except BackupError as exc:
        raise UnprocessableError(
            "BACKUP_INVALID", "Backup verification failed", {"reason": exc.code}
        ) from exc

    root = restore_root(settings)
    try:
        resolved_root = root.resolve()
    except OSError as exc:
        raise AppError("RESTORE_FAILED", "Restore failed") from exc
    if target_name is None:
        stamp = datetime.now(UTC).strftime(_STAMP_FORMAT)
        target_name = f"restore-{stamp}"
        suffix = 1
        while (root / target_name).exists():
            target_name = f"restore-{stamp}-{suffix}"
            suffix += 1
    target_dir = root / target_name
    try:
        resolved_target = target_dir.resolve()
    except OSError as exc:
        raise AppError("RESTORE_FAILED", "Restore failed") from exc
    if resolved_target.parent != resolved_root:
        raise UnprocessableError("INVALID_TARGET_NAME", _INVALID_TARGET_MESSAGE)
    if os.path.lexists(target_dir):
        if not target_dir.is_dir():
            raise UnprocessableError("RESTORE_TARGET_INVALID", "Restore target is invalid")
        try:
            if any(target_dir.iterdir()):
                raise ConflictError("RESTORE_TARGET_EXISTS", "Restore target already exists")
        except OSError as exc:
            raise AppError("RESTORE_FAILED", "Restore failed") from exc

    target_db = target_dir / backup_mod.DB_FILE_NAME
    target_files = target_dir / "files"
    try:
        result = restore_backup(archive, target_db, target_files, force=False)
    except BackupError as exc:
        raise _restore_error(exc) from exc
    try:
        _size, restored_sha = _sha256_and_size(target_db)
    except OSError as exc:
        raise AppError("RESTORE_FAILED", "Restore failed") from exc
    if restored_sha != manifest["db"]["sha256"]:
        raise AppError("RESTORE_VERIFY_FAILED", "Restored database does not match manifest")
    restored_manifest = result.get("manifest")
    summary = backup_summary(restored_manifest if isinstance(restored_manifest, dict) else manifest)
    logger.info("backup.restored id=%s target=%s", backup_id, target_name)
    return {
        "backup_id": backup_id,
        "restored": True,
        "target_name": target_name,
        "db_sha256": restored_sha,
        "files_count": summary["files_count"],
        "counts": summary["counts"],
        "verified": True,
    }


__all__ = [
    "BACKUPS_DIR_NAME",
    "BACKUP_ID_PATTERN",
    "RESTORE_CONFIRM_PHRASE",
    "RESTORE_DIR_NAME",
    "TARGET_NAME_PATTERN",
    "backup_summary",
    "backups_dir",
    "create_backup_file",
    "list_backups",
    "resolve_backup_file",
    "restore_backup_file",
    "restore_root",
    "verify_backup_file",
]

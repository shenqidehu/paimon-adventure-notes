"""SQLite + 内容寻址资产目录的离线备份、校验、恢复与演练。

备份格式 ``q1-backup-v1``：单个 ZIP，仅含三类条目——
``manifest.json``、``q1.db``、``files/sha256/<前2位>/<sha256>``。

稳定错误码（:class:`BackupError` 的 ``code``）：

- ``INVALID_BACKUP``：不是合法 ZIP、含重复或不允许的条目、缺少 q1.db、
  包内 blob 集合与 manifest 不一致；
- ``MANIFEST_INVALID``：manifest 缺失、非 JSON、字段/类型/格式/排序非法；
- ``CHECKSUM_MISMATCH``：q1.db 或 blob 的大小/SHA-256 与 manifest 或文件名不一致（含源 blob 损坏）；
- ``DB_CORRUPT``：数据库无法打开、integrity_check 失败、foreign_key_check 非空、
  schema_migrations 缺失或与 manifest 不一致；
- ``MISSING_ASSET``：assets.sha256 无对应 blob，或 figures.asset_id 无对应 asset；
- ``UNSAFE_PATH``：ZIP 条目为绝对路径，或含 ``..``/反斜杠/盘符/符号链接等；
- ``COUNTS_MISMATCH``：manifest.counts 或演练统计与数据库实际统计不一致；
- ``TARGET_EXISTS``：恢复目标已有内容且未指定 ``force``；
- ``TARGET_INVALID``：恢复目标路径类型不符（db 不是普通文件 / files_dir 不是目录）；
- ``SOURCE_INVALID``：备份源数据库不存在或不是文件、源资产目录不可读或不是目录；
- ``RESTORE_FAILED``：恢复中途失败，已回滚到恢复前状态；
- ``ROLLBACK_FAILED``：恢复失败且回滚未完成，``.pre-restore-*`` 残留供人工处理；
- ``IO_ERROR``：本机读写（临时文件、输出目录）失败；
- ``INVALID_ARGUMENT``：参数非法（如输出路径与源库相同、work_dir 不是目录）；
- ``SOURCE_MODIFIED``：演练前后源数据哈希不一致。

安全约定：所有异常消息为不含本机绝对路径、SQL、用户数据原文的固定短句；
manifest 与 ZIP 条目名只使用相对路径；恢复过程只读备份 ZIP。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import tempfile
import zipfile
import zlib
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from . import __version__

#: 备份格式标识（写入 manifest.format，校验时严格匹配）。
BACKUP_FORMAT = "q1-backup-v1"
#: manifest.files_dir_layout 的固定取值。
FILES_DIR_LAYOUT = "sha256/<前2位>/<sha256>"
MANIFEST_NAME = "manifest.json"
DB_FILE_NAME = "q1.db"
DB_ENTRY_NAME = "q1.db"

#: 允许写入 manifest.counts 并参与统计的表（顺序固定）。
#: S1 起的核心表（9 张）+ S2 的 rubrics/question_types + S3 迁移 0006–0010 新增的业务表
#: （笔记与版本、AI 配置/提示词/记忆/基线/用量、打印任务、S3-D 回响/练习/批阅/选题单/
#: 新题型）。``memories_fts`` 及其影子表是 FTS5 派生索引、``schema_migrations`` 是迁移
#: 元数据、``app_meta`` 是应用元数据、``sessions`` 是运行期短命会话：均不统计。
#: ``ingest_*``/``teaching_paths``/``sessions`` 沿用既有口径（不在 counts 中）。
COUNT_TABLES: tuple[str, ...] = (
    "assets",
    "figures",
    "questions",
    "sources",
    "knowledge_nodes",
    "knowledge_edges",
    "audit_logs",
    "jobs",
    "users",
    "rubrics",
    "question_types",
    "notes",
    "note_versions",
    "ai_providers",
    "ai_model_routes",
    "prompt_templates",
    "prompt_versions",
    "memory_settings",
    "memories",
    "ai_baselines",
    "ai_usage_logs",
    "memory_confirmations",
    "ai_baseline_overrides",
    "print_jobs",
    "echo_items",
    "echo_events",
    "practice_sessions",
    "practice_answers",
    "grading_sessions",
    "grading_points",
    "selection_sheets",
    "selection_sheet_items",
    "new_question_types",
)

#: 从 S1 起就统计的 9 张核心表：任何备份的 ``manifest.counts`` 都必须包含这些键。
#: 其余表（S2 的 rubrics/question_types 与 S3 新增表）允许在旧备份的 manifest 中缺失。
_BASE_COUNT_TABLES: frozenset[str] = frozenset(
    {
        "assets",
        "figures",
        "questions",
        "sources",
        "knowledge_nodes",
        "knowledge_edges",
        "audit_logs",
        "jobs",
        "users",
    }
)

#: 「新备份」判定阈值：``db.schema_migrations`` 含该版本或更高版本（迁移 0006 起为 S3）
#: 的备份按全量表键严格校验；更早的旧备份（S1/S2，最高迁移 0004）只要求核心 9 表键，
#: 允许缺后来加入统计的表键。S1 与 S2 备份的 schema_migrations 同为 [1,2,3,4]，
#: 无法仅凭迁移版本区分，因此 0006 之前统一按旧备份宽松处理。
_COUNTS_STRICT_MIN_MIGRATION = 6

_CHUNK_SIZE = 1024 * 1024
_MANIFEST_MAX_BYTES = 16 * 1024 * 1024
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_PREFIX_RE = re.compile(r"^[0-9a-f]{2}$")
_CREATED_AT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}(?:Z|\+00:00)$")

_DB_REQUIRED_KEYS = frozenset({"file", "size_bytes", "sha256", "schema_migrations"})
_MANIFEST_REQUIRED_KEYS = frozenset(
    {"format", "created_at", "app_version", "db", "files", "files_dir_layout"}
)
_MANIFEST_ALLOWED_KEYS = _MANIFEST_REQUIRED_KEYS | {"counts"}


class BackupError(Exception):
    """备份、校验、恢复或演练失败。

    ``code`` 为稳定错误码；``message`` 为不含本机绝对路径、SQL、用户数据的安全短句。
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    def as_dict(self) -> dict[str, str]:
        """返回可直接写入 JSON 的 ``{"code", "message"}``。"""
        return {"code": self.code, "message": self.message}


class _SizeExceeded(Exception):
    """内部信号：ZIP 成员解压后的字节数超过 manifest 声明的大小。"""


def _utc_now_iso_ms() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def _utc_stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")


def _is_sha256(value: Any) -> bool:
    return isinstance(value, str) and _SHA256_RE.fullmatch(value) is not None


def _is_nonneg_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _is_positive_int(value: Any) -> bool:
    return _is_nonneg_int(value) and value >= 1


def _sha256_and_size(path: Path) -> tuple[int, str]:
    """流式计算文件大小与 SHA-256；读取失败抛 ``OSError``。"""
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


def _unlink_quietly(path: Path | None) -> None:
    if path is None:
        return
    try:
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
        else:
            path.unlink(missing_ok=True)
    except OSError:
        return


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def _collect_counts(conn: sqlite3.Connection) -> dict[str, int]:
    """统计库中存在的可统计表行数（表不存在则不计入该键）。"""
    counts: dict[str, int] = {}
    try:
        for table in COUNT_TABLES:
            if not _table_exists(conn, table):
                continue
            row = conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()
            counts[table] = int(row[0]) if row is not None else 0
    except sqlite3.Error as exc:
        raise BackupError("DB_CORRUPT", "无法统计数据库表行数") from exc
    return counts


def _counts_match_manifest(
    counts: dict[str, int],
    manifest_counts: dict[str, int],
    schema_migrations: Sequence[int] | None = None,
) -> bool:
    """manifest.counts 与数据库实际统计一致（按备份自身的迁移版本区分新旧）。

    - **新备份**（``schema_migrations`` 含 ``_COUNTS_STRICT_MIN_MIGRATION`` 或更高）：
      对库中存在的每张可统计表，``manifest.counts`` 必须含同名键且计数一致；缺任一
      非核心表键（如 ``notes``/``new_question_types``）即不一致。
    - **旧备份**（S1/S2，最高迁移 0004）：只要求核心 9 表（:data:`_BASE_COUNT_TABLES`）
      键存在，允许缺后来加入统计的表键；已存在的键计数必须一致。
    - 库中不存在的表不允许出现在 ``manifest.counts`` 中（计数无从匹配）。
    """
    versions = (
        [
            value
            for value in schema_migrations
            if isinstance(value, int) and not isinstance(value, bool)
        ]
        if schema_migrations is not None
        else []
    )
    strict = any(version >= _COUNTS_STRICT_MIN_MIGRATION for version in versions)
    for table in COUNT_TABLES:
        if table in counts:
            if table not in manifest_counts:
                if strict or table in _BASE_COUNT_TABLES:
                    return False
                continue
            if counts[table] != manifest_counts[table]:
                return False
        elif table in manifest_counts:
            return False
    return True


def _inspect_database(conn: sqlite3.Connection) -> tuple[list[int], dict[str, int]]:
    """对数据库做 integrity_check / foreign_key_check / 迁移版本 / 计数。

    返回 ``(schema_migrations 版本列表, counts)``；任何异常统一抛 ``DB_CORRUPT``。
    """
    try:
        integrity_rows = conn.execute("PRAGMA integrity_check").fetchall()
    except sqlite3.Error as exc:
        raise BackupError("DB_CORRUPT", "数据库完整性检查失败") from exc
    if len(integrity_rows) != 1 or tuple(integrity_rows[0]) != ("ok",):
        raise BackupError("DB_CORRUPT", "数据库完整性检查未通过")
    try:
        fk_rows = conn.execute("PRAGMA foreign_key_check").fetchall()
    except sqlite3.Error as exc:
        raise BackupError("DB_CORRUPT", "数据库外键检查失败") from exc
    if fk_rows:
        raise BackupError("DB_CORRUPT", "数据库外键检查未通过")
    if not _table_exists(conn, "schema_migrations"):
        raise BackupError("DB_CORRUPT", "数据库缺少 schema_migrations 表")
    try:
        raw_versions = conn.execute(
            "SELECT version FROM schema_migrations ORDER BY version"
        ).fetchall()
        versions = [int(row[0]) for row in raw_versions]
    except (sqlite3.Error, TypeError, ValueError) as exc:
        raise BackupError("DB_CORRUPT", "无法读取数据库迁移版本") from exc
    if versions != sorted(set(versions)) or any(version < 1 for version in versions):
        raise BackupError("DB_CORRUPT", "数据库迁移版本记录非法")
    counts = _collect_counts(conn)
    return versions, counts


def _check_references(conn: sqlite3.Connection, blob_shas: set[str]) -> None:
    """校验资产引用闭合：assets.sha256 有 blob，figures.asset_id 有 asset。"""
    try:
        if _table_exists(conn, "assets"):
            rows = conn.execute("SELECT DISTINCT sha256 FROM assets").fetchall()
            for row in rows:
                sha = row[0]
                if not isinstance(sha, str) or sha not in blob_shas:
                    raise BackupError("MISSING_ASSET", "数据库引用的资产文件缺失")
        if _table_exists(conn, "figures"):
            if not _table_exists(conn, "assets"):
                row = conn.execute("SELECT COUNT(*) FROM figures").fetchone()
                if row is not None and int(row[0]) > 0:
                    raise BackupError("MISSING_ASSET", "图像引用的资产表缺失")
            else:
                row = conn.execute(
                    "SELECT COUNT(*) FROM figures f "
                    "LEFT JOIN assets a ON a.id = f.asset_id "
                    "WHERE a.id IS NULL"
                ).fetchone()
                if row is not None and int(row[0]) > 0:
                    raise BackupError("MISSING_ASSET", "图像引用的资产不存在")
    except sqlite3.Error as exc:
        raise BackupError("DB_CORRUPT", "无法校验数据库资产引用") from exc


def _connect_readonly(path: Path) -> sqlite3.Connection:
    """以只读 URI 打开数据库：不写主库、不触发 checkpoint，可读 WAL 中未 checkpoint 的数据。"""
    uri = path.resolve().as_uri() + "?mode=ro"
    return sqlite3.connect(uri, uri=True)


def _snapshot_database(db_path: Path, snapshot_path: Path) -> None:
    """用 SQLite 在线备份 API 把源库一致快照到 ``snapshot_path``（WAL 安全）。"""
    src: sqlite3.Connection | None = None
    dst: sqlite3.Connection | None = None
    try:
        src = _connect_readonly(db_path)
        src.execute("PRAGMA busy_timeout = 5000")
        dst = sqlite3.connect(str(snapshot_path))
        src.backup(dst)
    except sqlite3.Error as exc:
        raise BackupError("DB_CORRUPT", "无法读取源数据库或生成一致快照") from exc
    finally:
        if dst is not None:
            dst.close()
        if src is not None:
            src.close()


def _collect_blobs(files_dir: Path) -> list[dict[str, Any]]:
    """收集 ``files_dir/sha256/<前2位>/<sha256>`` 下的合法 blob（重算哈希，按 sha 升序）。

    目录不存在按空处理；隐藏文件、临时文件、非 64 位 hex 文件名、前缀不匹配的条目忽略；
    文件名合法但内容哈希与文件名不一致时抛 ``CHECKSUM_MISMATCH``。
    """
    if not files_dir.exists():
        return []
    if not files_dir.is_dir():
        raise BackupError("SOURCE_INVALID", "资产路径不是目录")
    base = files_dir / "sha256"
    if not base.exists():
        return []
    if not base.is_dir():
        raise BackupError("SOURCE_INVALID", "资产目录布局非法")
    blobs: list[dict[str, Any]] = []
    try:
        prefix_entries = sorted(base.iterdir(), key=lambda item: item.name)
    except OSError as exc:
        raise BackupError("SOURCE_INVALID", "无法读取资产目录") from exc
    for prefix_entry in prefix_entries:
        prefix = prefix_entry.name
        if prefix.startswith(".") or not _PREFIX_RE.fullmatch(prefix):
            continue
        try:
            if not prefix_entry.is_dir():
                continue
            entries = sorted(prefix_entry.iterdir(), key=lambda item: item.name)
        except OSError as exc:
            raise BackupError("SOURCE_INVALID", "无法读取资产目录") from exc
        for entry in entries:
            name = entry.name
            if name.startswith(".") or not _SHA256_RE.fullmatch(name) or name[:2] != prefix:
                continue
            try:
                if not entry.is_file():
                    continue
                size, digest = _sha256_and_size(entry)
            except OSError as exc:
                raise BackupError("SOURCE_INVALID", "无法读取资产文件") from exc
            if digest != name:
                raise BackupError("CHECKSUM_MISMATCH", "资产文件内容与文件名哈希不一致")
            blobs.append({"sha256": name, "size_bytes": size})
    blobs.sort(key=lambda item: item["sha256"])
    return blobs


def create_backup(
    db_path: str | os.PathLike[str],
    files_dir: str | os.PathLike[str],
    out_zip: str | os.PathLike[str],
) -> dict[str, Any]:
    """创建 ``q1-backup-v1`` 备份包并返回 manifest。

    流程：只读打开源库 → SQLite 在线备份 API 生成一致快照（WAL 安全）→ 快照
    integrity_check / foreign_key_check → 收集并重算 blob 哈希 → 校验引用闭合 →
    写临时 ZIP（q1.db、files/...、manifest.json）→ ``os.replace`` 到 ``out_zip``。
    源库与源 files 目录全程只读；不写密钥；manifest 与条目名不含绝对路径。
    """
    source_db = Path(db_path)
    source_files = Path(files_dir)
    output = Path(out_zip)
    if not source_db.is_file():
        raise BackupError("SOURCE_INVALID", "源数据库不存在或不是普通文件")
    if source_files.exists() and not source_files.is_dir():
        raise BackupError("SOURCE_INVALID", "源资产路径不是目录")
    try:
        if output.resolve() == source_db.resolve():
            raise BackupError("INVALID_ARGUMENT", "备份输出路径不能与源数据库相同")
    except OSError as exc:
        raise BackupError("INVALID_ARGUMENT", "备份输出路径非法") from exc
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise BackupError("IO_ERROR", "无法创建备份输出目录") from exc

    try:
        temp_dir = tempfile.mkdtemp(prefix="q1-backup-")
    except OSError as exc:
        raise BackupError("IO_ERROR", "无法创建备份临时目录") from exc
    temp_zip_name: str | None = None
    try:
        snapshot_path = Path(temp_dir) / "snapshot.db"
        _snapshot_database(source_db, snapshot_path)

        conn: sqlite3.Connection | None = None
        try:
            conn = sqlite3.connect(str(snapshot_path))
            versions, counts = _inspect_database(conn)
            blobs = _collect_blobs(source_files)
            _check_references(conn, {str(item["sha256"]) for item in blobs})
        except sqlite3.Error as exc:
            raise BackupError("DB_CORRUPT", "无法读取备份快照") from exc
        finally:
            if conn is not None:
                conn.close()

        try:
            db_size, db_sha = _sha256_and_size(snapshot_path)
        except OSError as exc:
            raise BackupError("IO_ERROR", "无法读取备份快照") from exc

        manifest: dict[str, Any] = {
            "format": BACKUP_FORMAT,
            "created_at": _utc_now_iso_ms(),
            "app_version": __version__,
            "db": {
                "file": DB_FILE_NAME,
                "size_bytes": db_size,
                "sha256": db_sha,
                "schema_migrations": versions,
            },
            "files": blobs,
            "counts": counts,
            "files_dir_layout": FILES_DIR_LAYOUT,
        }

        try:
            fd, temp_zip_name = tempfile.mkstemp(
                dir=output.parent, prefix=".tmp-backup-", suffix=".part"
            )
            os.close(fd)
        except OSError as exc:
            temp_zip_name = None
            raise BackupError("IO_ERROR", "无法创建备份临时文件") from exc

        try:
            with zipfile.ZipFile(temp_zip_name, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.write(snapshot_path, DB_ENTRY_NAME)
                for item in blobs:
                    sha = str(item["sha256"])
                    arcname = f"files/sha256/{sha[:2]}/{sha}"
                    blob_path = source_files / "sha256" / sha[:2] / sha
                    with blob_path.open("rb") as src, zf.open(arcname, "w") as dst:
                        digest = hashlib.sha256()
                        size = 0
                        while True:
                            chunk = src.read(_CHUNK_SIZE)
                            if not chunk:
                                break
                            size += len(chunk)
                            digest.update(chunk)
                            dst.write(chunk)
                    if size != item["size_bytes"] or digest.hexdigest() != sha:
                        raise BackupError("CHECKSUM_MISMATCH", "资产文件在备份期间发生变化")
                manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
                zf.writestr(MANIFEST_NAME, manifest_bytes)
            os.replace(temp_zip_name, output)
            temp_zip_name = None
        except BackupError:
            raise
        except (OSError, zipfile.BadZipFile, ValueError) as exc:
            raise BackupError("IO_ERROR", "写入备份包失败") from exc
        return manifest
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
        if temp_zip_name is not None:
            _unlink_quietly(Path(temp_zip_name))


def _manifest_invalid(detail: str) -> BackupError:
    return BackupError("MANIFEST_INVALID", f"manifest 非法：{detail}")


def _validate_manifest(manifest: Any) -> None:
    """严格校验 manifest 的字段、类型、取值与排序；不合法抛 ``MANIFEST_INVALID``。"""
    if not isinstance(manifest, dict):
        raise _manifest_invalid("顶层必须是对象")
    keys = set(manifest)
    if not _MANIFEST_REQUIRED_KEYS <= keys:
        raise _manifest_invalid("缺少必需字段")
    if not keys <= _MANIFEST_ALLOWED_KEYS:
        raise _manifest_invalid("包含未知字段")
    if manifest["format"] != BACKUP_FORMAT:
        raise _manifest_invalid("format 不受支持")
    created_at = manifest["created_at"]
    if not isinstance(created_at, str) or not _CREATED_AT_RE.fullmatch(created_at):
        raise _manifest_invalid("created_at 不是 UTC ISO 毫秒时间")
    try:
        parsed = datetime.fromisoformat(created_at)
    except ValueError as exc:
        raise _manifest_invalid("created_at 不是合法时间") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise _manifest_invalid("created_at 必须为 UTC 时间")
    app_version = manifest["app_version"]
    if not isinstance(app_version, str) or not 1 <= len(app_version) <= 64:
        raise _manifest_invalid("app_version 非法")
    if manifest["files_dir_layout"] != FILES_DIR_LAYOUT:
        raise _manifest_invalid("files_dir_layout 非法")

    db = manifest["db"]
    if not isinstance(db, dict) or set(db) != _DB_REQUIRED_KEYS:
        raise _manifest_invalid("db 字段非法")
    if db["file"] != DB_FILE_NAME:
        raise _manifest_invalid("db.file 非法")
    if not _is_nonneg_int(db["size_bytes"]) or db["size_bytes"] <= 0:
        raise _manifest_invalid("db.size_bytes 非法")
    if not _is_sha256(db["sha256"]):
        raise _manifest_invalid("db.sha256 非法")
    versions = db["schema_migrations"]
    if not isinstance(versions, list) or any(not _is_positive_int(v) for v in versions):
        raise _manifest_invalid("db.schema_migrations 非法")
    if versions != sorted(set(versions)):
        raise _manifest_invalid("db.schema_migrations 必须严格升序")

    files = manifest["files"]
    if not isinstance(files, list):
        raise _manifest_invalid("files 必须是数组")
    previous: str | None = None
    for item in files:
        if not isinstance(item, dict) or set(item) != {"sha256", "size_bytes"}:
            raise _manifest_invalid("files 条目字段非法")
        sha = item["sha256"]
        if not _is_sha256(sha):
            raise _manifest_invalid("files.sha256 非法")
        if not _is_nonneg_int(item["size_bytes"]):
            raise _manifest_invalid("files.size_bytes 非法")
        if previous is not None and sha <= previous:
            raise _manifest_invalid("files 必须按 sha256 严格升序且不重复")
        previous = sha

    if "counts" in manifest:
        counts = manifest["counts"]
        if not isinstance(counts, dict):
            raise _manifest_invalid("counts 必须是对象")
        for table, value in counts.items():
            if table not in COUNT_TABLES:
                raise _manifest_invalid("counts 含未知表名")
            if not _is_nonneg_int(value):
                raise _manifest_invalid("counts 计数必须是非负整数")


def _check_entry_name(name: str) -> None:
    """校验 ZIP 条目名：拒绝绝对路径、穿越、反斜杠、盘符、点段；只允许三类条目。"""
    if not name or "\x00" in name or "\\" in name or name.startswith("/"):
        raise BackupError("UNSAFE_PATH", "备份包包含不安全的条目路径")
    parts = name.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise BackupError("UNSAFE_PATH", "备份包包含不安全的条目路径")
    if any(":" in part for part in parts):
        raise BackupError("UNSAFE_PATH", "备份包包含不安全的条目路径")
    if name in (MANIFEST_NAME, DB_ENTRY_NAME):
        return
    if (
        len(parts) == 4
        and parts[0] == "files"
        and parts[1] == "sha256"
        and _PREFIX_RE.fullmatch(parts[2]) is not None
        and _SHA256_RE.fullmatch(parts[3]) is not None
        and parts[3][:2] == parts[2]
    ):
        return
    raise BackupError("INVALID_BACKUP", "备份包包含不允许的条目")


def _copy_member(
    zf: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    dest: Path | None,
    *,
    max_bytes: int,
) -> tuple[int, str]:
    """流式读取 ZIP 成员并计算大小与 SHA-256；``dest`` 非空时同时写入。

    解压字节数超过 ``max_bytes`` 立即中止（防解压炸弹），抛 ``CHECKSUM_MISMATCH``。
    """
    digest = hashlib.sha256()
    size = 0
    out: Any = None
    try:
        with zf.open(info, "r") as src:
            if dest is not None:
                out = dest.open("wb")
            while True:
                chunk = src.read(_CHUNK_SIZE)
                if not chunk:
                    break
                size += len(chunk)
                if size > max_bytes:
                    raise _SizeExceeded
                digest.update(chunk)
                if out is not None:
                    out.write(chunk)
            if out is not None:
                out.flush()
                os.fsync(out.fileno())
    except _SizeExceeded as exc:
        raise BackupError("CHECKSUM_MISMATCH", "备份包条目大小与 manifest 不一致") from exc
    except BackupError:
        raise
    except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError) as exc:
        raise BackupError("CHECKSUM_MISMATCH", "备份包条目内容校验失败") from exc
    except OSError as exc:
        raise BackupError("IO_ERROR", "读写临时文件失败") from exc
    finally:
        if out is not None:
            try:
                out.close()
            except OSError:
                pass
    return size, digest.hexdigest()


def _verify_zip(zf: zipfile.ZipFile) -> dict[str, Any]:
    by_name: dict[str, zipfile.ZipInfo] = {}
    for info in zf.infolist():
        # ZipInfo.__init__ 会把原始名里的反斜杠/NUL 规范化掉；必须检查 orig_filename，
        # 才能识别 ZIP 原始条目名中的不安全路径（例如反斜杠分隔或截断）。
        raw_name = info.orig_filename
        _check_entry_name(raw_name)
        name = info.filename
        if name != raw_name:
            raise BackupError("UNSAFE_PATH", "备份包包含不安全的条目路径")
        if name in by_name:
            raise BackupError("INVALID_BACKUP", "备份包包含重复条目")
        if info.flag_bits & 0x1:
            raise BackupError("INVALID_BACKUP", "备份包包含加密条目")
        mode = info.external_attr >> 16
        if stat.S_ISLNK(mode):
            raise BackupError("UNSAFE_PATH", "备份包包含符号链接条目")
        by_name[name] = info
    if MANIFEST_NAME not in by_name:
        raise BackupError("MANIFEST_INVALID", "备份包缺少 manifest.json")
    if DB_ENTRY_NAME not in by_name:
        raise BackupError("INVALID_BACKUP", "备份包缺少 q1.db")

    try:
        with zf.open(by_name[MANIFEST_NAME], "r") as handle:
            raw_manifest = handle.read(_MANIFEST_MAX_BYTES + 1)
    except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError) as exc:
        raise BackupError("MANIFEST_INVALID", "无法读取 manifest.json") from exc
    except OSError as exc:
        raise BackupError("INVALID_BACKUP", "无法读取备份包") from exc
    if len(raw_manifest) > _MANIFEST_MAX_BYTES:
        raise BackupError("MANIFEST_INVALID", "manifest.json 过大")
    try:
        manifest = json.loads(raw_manifest.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise BackupError("MANIFEST_INVALID", "manifest.json 不是合法的 UTF-8 JSON") from exc
    _validate_manifest(manifest)

    manifest_shas = {item["sha256"] for item in manifest["files"]}
    package_shas = {name.rsplit("/", 1)[1] for name in by_name if name.startswith("files/sha256/")}
    if package_shas != manifest_shas:
        raise BackupError("INVALID_BACKUP", "备份包内资产文件与 manifest.files 不一致")

    with tempfile.TemporaryDirectory(prefix="q1-verify-") as tmp_dir:
        tmp_db = Path(tmp_dir) / DB_FILE_NAME
        db_size, db_sha = _copy_member(
            zf, by_name[DB_ENTRY_NAME], tmp_db, max_bytes=manifest["db"]["size_bytes"]
        )
        if db_size != manifest["db"]["size_bytes"] or db_sha != manifest["db"]["sha256"]:
            raise BackupError("CHECKSUM_MISMATCH", "q1.db 大小或 SHA-256 与 manifest 不一致")
        for item in manifest["files"]:
            sha = item["sha256"]
            info = by_name[f"files/sha256/{sha[:2]}/{sha}"]
            size, digest = _copy_member(zf, info, None, max_bytes=item["size_bytes"])
            if size != item["size_bytes"] or digest != sha:
                raise BackupError("CHECKSUM_MISMATCH", "资产文件大小或 SHA-256 不一致")
        conn: sqlite3.Connection | None = None
        try:
            conn = sqlite3.connect(str(tmp_db))
            versions, counts = _inspect_database(conn)
            if versions != manifest["db"]["schema_migrations"]:
                raise BackupError("DB_CORRUPT", "数据库迁移版本与 manifest 不一致")
            _check_references(conn, manifest_shas)
            if "counts" in manifest and not _counts_match_manifest(
                counts, manifest["counts"], manifest["db"]["schema_migrations"]
            ):
                raise BackupError("COUNTS_MISMATCH", "manifest.counts 与数据库实际统计不一致")
        except sqlite3.Error as exc:
            raise BackupError("DB_CORRUPT", "无法打开或检查备份数据库") from exc
        finally:
            if conn is not None:
                conn.close()
    return manifest


def verify_backup(zip_path: str | os.PathLike[str]) -> dict[str, Any]:
    """校验备份包并返回 manifest；失败抛 :class:`BackupError`（稳定 code）。

    校验项：条目路径安全与白名单、manifest 字段/类型/排序、q1.db 与每个 blob 的
    大小/SHA-256、包内 blob 集合与 manifest.files 一致、解出的 q1.db 的
    integrity_check / foreign_key_check / schema_migrations 与 manifest 一致、
    assets/figures 引用闭合、counts 与库内实际统计一致。
    ``questions.original_image_refs`` 中的 ``fig-phy-`` 引用为可选宽松项，本实现不强制。
    """
    path = Path(zip_path)
    if not path.is_file():
        raise BackupError("INVALID_BACKUP", "备份文件不存在或不是普通文件")
    try:
        zf = zipfile.ZipFile(path, "r")
    except (zipfile.BadZipFile, zipfile.LargeZipFile, OSError, ValueError) as exc:
        raise BackupError("INVALID_BACKUP", "不是有效的 ZIP 备份包") from exc
    try:
        with zf:
            return _verify_zip(zf)
    except BackupError:
        raise
    except (
        zipfile.BadZipFile,
        zipfile.LargeZipFile,
        OSError,
        RuntimeError,
        ValueError,
        zlib.error,
    ) as exc:
        raise BackupError("INVALID_BACKUP", "读取备份包失败") from exc


def _dir_has_content(path: Path) -> bool:
    try:
        with os.scandir(path) as entries:
            for _entry in entries:
                return True
    except OSError:
        return True
    return False


def _unique_pre_path(target: Path, stamp: str) -> Path:
    candidate = Path(f"{target}.pre-restore-{stamp}")
    counter = 1
    while os.path.lexists(candidate):
        candidate = Path(f"{target}.pre-restore-{stamp}-{counter}")
        counter += 1
    return candidate


def _load_db_to_temp(archive: Path, manifest: dict[str, Any], temp_db: Path) -> None:
    """从备份包解出 q1.db 到 ``temp_db`` 并再次校验哈希、完整性、迁移版本。"""
    try:
        with zipfile.ZipFile(archive, "r") as zf:
            try:
                info = zf.getinfo(DB_ENTRY_NAME)
            except KeyError as exc:
                raise BackupError("INVALID_BACKUP", "备份包缺少 q1.db") from exc
            size, digest = _copy_member(zf, info, temp_db, max_bytes=manifest["db"]["size_bytes"])
    except BackupError:
        raise
    except (
        zipfile.BadZipFile,
        zipfile.LargeZipFile,
        OSError,
        ValueError,
        RuntimeError,
        zlib.error,
    ) as exc:
        raise BackupError("INVALID_BACKUP", "读取备份包失败") from exc
    if size != manifest["db"]["size_bytes"] or digest != manifest["db"]["sha256"]:
        raise BackupError("CHECKSUM_MISMATCH", "q1.db 大小或 SHA-256 与 manifest 不一致")
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(str(temp_db))
        versions, _counts = _inspect_database(conn)
    except sqlite3.Error as exc:
        raise BackupError("DB_CORRUPT", "无法打开或检查备份数据库") from exc
    finally:
        if conn is not None:
            conn.close()
    if versions != manifest["db"]["schema_migrations"]:
        raise BackupError("DB_CORRUPT", "数据库迁移版本与 manifest 不一致")


def _restore_one_blob(
    zf: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    target: Path,
    expected_sha256: str,
    expected_size: int,
) -> None:
    """把一个 blob 从 ZIP 写到目标布局：临时文件 + 校验哈希 + ``os.replace``。"""
    temp_path: Path | None = None
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(dir=target.parent, prefix=".tmp-", suffix=".part")
        os.close(fd)
        temp_path = Path(temp_name)
    except OSError as exc:
        raise BackupError("IO_ERROR", "无法创建资产临时文件") from exc
    try:
        size, digest = _copy_member(zf, info, temp_path, max_bytes=expected_size)
        if size != expected_size or digest != expected_sha256:
            raise BackupError("CHECKSUM_MISMATCH", "资产文件大小或 SHA-256 不一致")
        os.replace(temp_path, target)
    except BaseException:
        _unlink_quietly(temp_path)
        raise


def _restore_blobs(archive: Path, manifest: dict[str, Any], target_files: Path) -> None:
    try:
        zf = zipfile.ZipFile(archive, "r")
    except (zipfile.BadZipFile, zipfile.LargeZipFile, OSError, ValueError) as exc:
        raise BackupError("INVALID_BACKUP", "不是有效的 ZIP 备份包") from exc
    with zf:
        for item in manifest["files"]:
            sha = item["sha256"]
            arcname = f"files/sha256/{sha[:2]}/{sha}"
            try:
                info = zf.getinfo(arcname)
            except KeyError as exc:
                raise BackupError("INVALID_BACKUP", "备份包缺少 manifest 声明的资产文件") from exc
            target = target_files / "sha256" / sha[:2] / sha
            try:
                _restore_one_blob(zf, info, target, sha, item["size_bytes"])
            except BackupError:
                raise
            except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError) as exc:
                raise BackupError("CHECKSUM_MISMATCH", "备份包条目内容校验失败") from exc
            except OSError as exc:
                raise BackupError("IO_ERROR", "写入恢复资产文件失败") from exc


def _rollback_restore(
    *,
    target_db: Path,
    target_files: Path,
    pre_db: Path | None,
    pre_files: Path | None,
    moved_sidecars: list[tuple[Path, Path]],
    installed_db: bool,
    created_files_root: bool,
    files_was_empty_dir: bool,
) -> bool:
    """恢复中途失败时把目标还原为恢复前状态；全部成功返回 True。"""
    ok = True
    if installed_db:
        try:
            if target_db.exists():
                target_db.unlink()
        except OSError:
            ok = False
    if created_files_root:
        try:
            if target_files.exists():
                shutil.rmtree(target_files)
        except OSError:
            ok = False
    elif files_was_empty_dir:
        try:
            if target_files.is_dir():
                for child in target_files.iterdir():
                    if child.is_dir():
                        shutil.rmtree(child)
                    else:
                        child.unlink()
        except OSError:
            ok = False
    if pre_db is not None and pre_db.exists():
        try:
            os.replace(pre_db, target_db)
        except OSError:
            ok = False
    for pre_sidecar, sidecar in moved_sidecars:
        if pre_sidecar.exists():
            try:
                os.replace(pre_sidecar, sidecar)
            except OSError:
                ok = False
    if pre_files is not None and pre_files.exists():
        try:
            if target_files.exists():
                shutil.rmtree(target_files)
            os.replace(pre_files, target_files)
        except OSError:
            ok = False
    return ok


def _cleanup_pre_restore(
    pre_db: Path | None,
    pre_files: Path | None,
    moved_sidecars: list[tuple[Path, Path]],
) -> list[str]:
    """恢复成功后清理 ``.pre-restore-*``；清理失败的残留路径原样返回。"""
    residual: list[str] = []
    candidates: list[Path] = []
    if pre_db is not None:
        candidates.append(pre_db)
    if pre_files is not None:
        candidates.append(pre_files)
    candidates.extend(pre_sidecar for pre_sidecar, _sidecar in moved_sidecars)
    for candidate in candidates:
        if not candidate.exists():
            continue
        try:
            if candidate.is_dir():
                shutil.rmtree(candidate)
            else:
                candidate.unlink()
        except OSError:
            residual.append(os.fspath(candidate))
    return residual


def restore_backup(
    zip_path: str | os.PathLike[str],
    db_path: str | os.PathLike[str],
    files_dir: str | os.PathLike[str],
    *,
    force: bool = False,
) -> dict[str, Any]:
    """从备份包恢复数据库与资产目录。

    - 先完整校验备份包；失败时不触碰目标；
    - 目标 db 已存在，或 files_dir 已有内容，且 ``force=False`` → ``TARGET_EXISTS``，不写任何东西；
    - ``force=True`` 时把现有 db（含 ``-wal``/``-shm`` 伴随文件）与 files 目录重命名为
      ``<target>.pre-restore-<UTC时间戳>``；成功后清理这些临时备份，清理失败则在返回值的
      ``pre_restore_backup`` 列出残留；失败时回滚到恢复前状态（原内容移回原位，不残留 pre）；
    - 恢复顺序：解出 q1.db 到目标目录临时文件并校验完整性/外键 → 移走原目标 → 原子放入
      新 db → 逐个 blob 写临时文件、校验哈希后 ``os.replace`` 到内容寻址布局；
    - 备份 ZIP 全程只读，不被修改。

    返回 ``{"restored": True, "manifest", "db_path", "files_dir"}``，有 pre 残留时附加
    ``"pre_restore_backup": [路径, ...]``。
    """
    archive = Path(zip_path)
    target_db = Path(db_path)
    target_files = Path(files_dir)
    manifest = verify_backup(archive)

    if target_db.exists() and not target_db.is_file():
        raise BackupError("TARGET_INVALID", "目标数据库路径不是普通文件")
    if target_files.exists() and not target_files.is_dir():
        raise BackupError("TARGET_INVALID", "目标资产路径不是目录")
    db_exists = target_db.is_file()
    files_has_content = target_files.is_dir() and _dir_has_content(target_files)
    if not force and (db_exists or files_has_content):
        raise BackupError("TARGET_EXISTS", "恢复目标已存在；如需覆盖请使用 force")
    files_was_empty_dir = target_files.is_dir() and not files_has_content

    try:
        target_db.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise BackupError("IO_ERROR", "无法创建目标数据库目录") from exc

    temp_db: Path | None = None
    try:
        fd, temp_name = tempfile.mkstemp(
            dir=target_db.parent, prefix=".q1-restore-", suffix=".db.part"
        )
        os.close(fd)
        temp_db = Path(temp_name)
    except OSError as exc:
        raise BackupError("IO_ERROR", "无法创建恢复临时文件") from exc
    try:
        _load_db_to_temp(archive, manifest, temp_db)
    except BaseException:
        _unlink_quietly(temp_db)
        raise

    stamp = _utc_stamp()
    pre_db = _unique_pre_path(target_db, stamp) if (force and db_exists) else None
    pre_files = _unique_pre_path(target_files, stamp) if (force and files_has_content) else None

    moved_sidecars: list[tuple[Path, Path]] = []
    installed_db = False
    created_files_root = False
    try:
        if pre_db is not None:
            os.replace(target_db, pre_db)
            for suffix in ("-wal", "-shm"):
                sidecar = Path(f"{target_db}{suffix}")
                if sidecar.exists():
                    pre_sidecar = Path(f"{pre_db}{suffix}")
                    os.replace(sidecar, pre_sidecar)
                    moved_sidecars.append((pre_sidecar, sidecar))
        if pre_files is not None:
            os.replace(target_files, pre_files)
        os.replace(temp_db, target_db)
        temp_db = None
        installed_db = True
        if not target_files.exists():
            target_files.mkdir(parents=True, exist_ok=True)
            created_files_root = True
        _restore_blobs(archive, manifest, target_files)
    except Exception as exc:
        rollback_ok = _rollback_restore(
            target_db=target_db,
            target_files=target_files,
            pre_db=pre_db,
            pre_files=pre_files,
            moved_sidecars=moved_sidecars,
            installed_db=installed_db,
            created_files_root=created_files_root,
            files_was_empty_dir=files_was_empty_dir,
        )
        _unlink_quietly(temp_db)
        if not rollback_ok:
            raise BackupError(
                "ROLLBACK_FAILED", "恢复失败且回滚未完成，请检查目标与 .pre-restore 残留"
            ) from exc
        if isinstance(exc, BackupError):
            raise BackupError(exc.code, "恢复失败，已回滚到恢复前状态") from exc
        raise BackupError("RESTORE_FAILED", "恢复失败，已回滚到恢复前状态") from exc

    residual = _cleanup_pre_restore(pre_db, pre_files, moved_sidecars)
    result: dict[str, Any] = {
        "restored": True,
        "manifest": manifest,
        "db_path": os.fspath(db_path),
        "files_dir": os.fspath(files_dir),
    }
    if residual:
        result["pre_restore_backup"] = residual
    return result


def drill_backup(
    db_path: str | os.PathLike[str],
    files_dir: str | os.PathLike[str],
    work_dir: str | os.PathLike[str],
) -> dict[str, Any]:
    """备份 → 校验 → 恢复到 ``work_dir/restored`` → 核对计数与哈希的只读演练。

    源库以只读连接做在线备份快照，源 files 目录只读；不修改源数据。
    ``work_dir`` 不存在时创建；若 ``work_dir/restored`` 已有内容则 ``TARGET_EXISTS``
    （请换新的工作目录）。备份包保留为 ``work_dir/backup-<UTC时间戳>.zip``。

    返回 ``{"ok": True, "backup_zip", "manifest", "restored_counts", "checks"}``；
    任何校验失败抛 :class:`BackupError`（稳定 code）。
    """
    source_db = Path(db_path)
    source_files = Path(files_dir)
    work = Path(work_dir)
    if not source_db.is_file():
        raise BackupError("SOURCE_INVALID", "源数据库不存在或不是普通文件")
    if source_files.exists() and not source_files.is_dir():
        raise BackupError("SOURCE_INVALID", "源资产路径不是目录")
    if work.exists() and not work.is_dir():
        raise BackupError("INVALID_ARGUMENT", "演练工作路径不是目录")
    try:
        work.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise BackupError("IO_ERROR", "无法创建演练工作目录") from exc
    restored_dir = work / "restored"
    if restored_dir.exists():
        if not restored_dir.is_dir():
            raise BackupError("TARGET_INVALID", "演练恢复路径不是目录")
        if _dir_has_content(restored_dir):
            raise BackupError("TARGET_EXISTS", "演练恢复目录已存在；请使用新的工作目录")

    try:
        _source_size_before, source_db_sha_before = _sha256_and_size(source_db)
    except OSError as exc:
        raise BackupError("SOURCE_INVALID", "无法读取源数据库") from exc
    source_blobs_before = _collect_blobs(source_files)

    stamp = _utc_stamp()
    archive = work / f"backup-{stamp}.zip"
    manifest = create_backup(source_db, source_files, archive)
    verified = verify_backup(archive)
    if verified != manifest:
        raise BackupError("CHECKSUM_MISMATCH", "校验结果与备份 manifest 不一致")
    restored_db = restored_dir / DB_FILE_NAME
    restored_files = restored_dir / "files"
    restore_backup(archive, restored_db, restored_files, force=False)

    try:
        restored_db_size, restored_db_sha = _sha256_and_size(restored_db)
    except OSError as exc:
        raise BackupError("IO_ERROR", "无法读取恢复后的数据库") from exc
    if (
        restored_db_size != manifest["db"]["size_bytes"]
        or restored_db_sha != manifest["db"]["sha256"]
    ):
        raise BackupError("CHECKSUM_MISMATCH", "恢复后的数据库与 manifest 不一致")

    conn: sqlite3.Connection | None = None
    try:
        conn = _connect_readonly(restored_db)
        versions, restored_counts = _inspect_database(conn)
        _check_references(conn, {item["sha256"] for item in manifest["files"]})
    except sqlite3.Error as exc:
        raise BackupError("DB_CORRUPT", "无法检查恢复后的数据库") from exc
    finally:
        if conn is not None:
            conn.close()
    if versions != manifest["db"]["schema_migrations"]:
        raise BackupError("DB_CORRUPT", "恢复后的数据库迁移版本与 manifest 不一致")

    source_conn: sqlite3.Connection | None = None
    try:
        source_conn = _connect_readonly(source_db)
        _, source_counts = _inspect_database(source_conn)
    except sqlite3.Error as exc:
        raise BackupError("DB_CORRUPT", "无法检查源数据库") from exc
    finally:
        if source_conn is not None:
            source_conn.close()
    if restored_counts != source_counts:
        raise BackupError("COUNTS_MISMATCH", "恢复后的库计数与源库不一致")
    if "counts" in manifest and not _counts_match_manifest(
        restored_counts, manifest["counts"], manifest["db"]["schema_migrations"]
    ):
        raise BackupError("COUNTS_MISMATCH", "恢复后的库计数与 manifest 不一致")

    restored_blobs = _collect_blobs(restored_files)
    if restored_blobs != manifest["files"]:
        raise BackupError("CHECKSUM_MISMATCH", "恢复后的资产文件与 manifest 不一致")

    try:
        _source_size_after, source_db_sha_after = _sha256_and_size(source_db)
    except OSError as exc:
        raise BackupError("SOURCE_INVALID", "无法读取源数据库") from exc
    source_blobs_after = _collect_blobs(source_files)
    if source_db_sha_after != source_db_sha_before or source_blobs_after != source_blobs_before:
        raise BackupError("SOURCE_MODIFIED", "演练前后源数据哈希不一致")

    checks: dict[str, Any] = {
        "integrity_check": "ok",
        "foreign_key_check": "ok",
        "schema_migrations": versions,
        "db_sha256_matches_manifest": True,
        "counts_match_source": True,
        "counts_match_manifest": True,
        "blobs_verified": len(restored_blobs),
        "blobs_match_manifest": True,
        "source_unchanged": True,
    }
    return {
        "ok": True,
        "backup_zip": os.fspath(archive),
        "manifest": manifest,
        "restored_counts": restored_counts,
        "checks": checks,
    }


__all__ = [
    "BACKUP_FORMAT",
    "COUNT_TABLES",
    "FILES_DIR_LAYOUT",
    "BackupError",
    "create_backup",
    "drill_backup",
    "restore_backup",
    "verify_backup",
]

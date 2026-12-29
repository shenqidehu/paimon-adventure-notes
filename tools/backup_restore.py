"""Q1 备份/恢复命令行工具（纯标准库）。

用法::

    python tools/backup_restore.py backup --db <q1.db> --files-dir <files> --out <backup.zip>
    python tools/backup_restore.py verify --backup <backup.zip>
    python tools/backup_restore.py restore --backup <backup.zip> --db <target.db> \\
        --files-dir <target-files> [--force]
    python tools/backup_restore.py drill --db <q1.db> --files-dir <files> --work-dir <dir>

stdout 输出一行 JSON；成功退出码 0，失败退出码 1（``{"ok": false, "error": {"code",
"message"}}``）。不打印堆栈、SQL 或内部绝对路径；错误消息只含稳定 code 与安全短句。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, NoReturn

REPO_ROOT = Path(__file__).resolve().parents[1]
SERVER_DIR = REPO_ROOT / "server"
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from app.backup import (  # noqa: E402
    BackupError,
    create_backup,
    drill_backup,
    restore_backup,
    verify_backup,
)


class _JsonArgumentParser(argparse.ArgumentParser):
    """参数错误统一抛 ``BackupError``，由 ``main`` 输出 JSON 并返回 1。"""

    def error(self, message: str) -> NoReturn:
        raise BackupError("INVALID_ARGUMENT", "命令行参数非法")


def _build_parser() -> argparse.ArgumentParser:
    parser = _JsonArgumentParser(
        prog="backup_restore.py",
        description="Q1 备份/校验/恢复/演练（输出 JSON）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_backup = sub.add_parser("backup", help="创建备份包")
    p_backup.add_argument("--db", required=True, help="源 SQLite 数据库路径")
    p_backup.add_argument("--files-dir", required=True, help="源内容寻址资产目录")
    p_backup.add_argument("--out", required=True, help="输出备份 ZIP 路径")

    p_verify = sub.add_parser("verify", help="校验备份包")
    p_verify.add_argument("--backup", required=True, help="备份 ZIP 路径")

    p_restore = sub.add_parser("restore", help="恢复备份包")
    p_restore.add_argument("--backup", required=True, help="备份 ZIP 路径")
    p_restore.add_argument("--db", required=True, help="目标数据库路径")
    p_restore.add_argument("--files-dir", required=True, help="目标资产目录")
    p_restore.add_argument("--force", action="store_true", help="覆盖已有目标（先存 .pre-restore）")

    p_drill = sub.add_parser("drill", help="备份→校验→恢复到新目录→核对（只读源）")
    p_drill.add_argument("--db", required=True, help="源 SQLite 数据库路径")
    p_drill.add_argument("--files-dir", required=True, help="源内容寻址资产目录")
    p_drill.add_argument("--work-dir", required=True, help="演练工作目录（放备份与恢复副本）")

    return parser


def _emit(payload: dict[str, Any]) -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    except (AttributeError, ValueError, OSError):
        pass
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main(argv: list[str] | None = None) -> int:
    try:
        args = _build_parser().parse_args(argv)
        if args.command == "backup":
            manifest = create_backup(args.db, args.files_dir, args.out)
            _emit({"ok": True, "manifest": manifest})
        elif args.command == "verify":
            manifest = verify_backup(args.backup)
            _emit({"ok": True, "manifest": manifest})
        elif args.command == "restore":
            result = restore_backup(args.backup, args.db, args.files_dir, force=args.force)
            _emit({"ok": True, **result})
        elif args.command == "drill":
            report = drill_backup(args.db, args.files_dir, args.work_dir)
            _emit(report)
        else:
            raise BackupError("INVALID_ARGUMENT", "未知子命令")
    except BackupError as exc:
        _emit({"ok": False, "error": exc.as_dict()})
        return 1
    except SystemExit as exc:
        # --help 走 argparse 正常退出；其余退出码按失败输出 JSON。
        code = exc.code if isinstance(exc.code, int) else 1
        if code == 0:
            return 0
        _emit({"ok": False, "error": {"code": "INVALID_ARGUMENT", "message": "命令行参数非法"}})
        return 1
    except Exception:
        _emit({"ok": False, "error": {"code": "INTERNAL_ERROR", "message": "操作失败"}})
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""校验 q1-content-v1 内容补全包（标准库 + sqlite3，不依赖 jsonschema 或服务端依赖）。

用法::

    python tools/content_pack/validate_content_pack.py <package_dir> [--db <sqlite>]

校验口径见 ``docs/standards/08-content-processing-format.md`` 第 3–4、6 节：

- manifest：``format_version=q1-content-v1``、``name`` 非空、``subject`` 十项枚举、
  ``entities`` 只允许 ``rubrics``/``question_types``/``question_links`` 三键且必填、
  路径相对包根且解析后仍在包内、``counts`` 给出时须等于实际非空行数、未知键报错。
- 三个 JSONL：UTF-8（容忍 BOM）、空行跳过、拒绝重复键/NaN/Infinity/非对象/未知字段；
  rubrics 按 ``rubric.schema.json``（10 字段）、question_types 按
  ``question_type.schema.json``（19 字段）外加规范 08 的 S2 附加约束；question_links
  按三字段封闭集合与包内引用规则。
- ``--db``：只读 URI（``mode=ro`` + ``PRAGMA query_only``）打开已存在的 SQLite，不迁移、
  不建库、不写库；校验引用存在性、approved 状态、已有 rubric_id 冲突、库中同 id 行内容
  冲突（内容一致视为幂等可跳过，不报错）。无 ``--db`` 时 ``db_checked=false``。

输出一行 JSON：``{"ok", "errors": [{"file", "line", "code", "message"}], "counts": {...},
"db_checked": bool}``；有错误退出码 1，成功退出码 0。``message`` 只含字段路径/规则，
绝不回显题干、答案、原文或字段值。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

if __package__:
    from .common import ENTITY_KEYS, load_package, make_error
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from common import ENTITY_KEYS, load_package, make_error


def validate_package(
    package_dir: str | Path, *, db_path: str | Path | None = None
) -> dict[str, object]:
    """校验 ``<package_dir>`` 并返回公开 JSON 报告（``ok/errors/counts/db_checked``）。"""
    return load_package(package_dir, db_path=db_path).report()


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="validate_content_pack.py",
        description="校验 q1-content-v1 内容补全包并输出一行 JSON（ok/errors/counts/db_checked）。",
    )
    parser.add_argument("package", help="内容补全包目录（含 manifest.json）")
    parser.add_argument(
        "--db",
        help="目标 SQLite 数据库路径（只读校验引用；不迁移、不建库、不写库）",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        report = validate_package(args.package, db_path=args.db)
    except Exception:  # noqa: BLE001 - 兜底：不向调用方泄漏堆栈、SQL 或路径
        report = {
            "ok": False,
            "errors": [make_error("", 0, "VALIDATION_FAILED", "validation failed unexpectedly")],
            "counts": {key: 0 for key in ENTITY_KEYS},
            "db_checked": False,
        }
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

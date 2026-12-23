#!/usr/bin/env python3
"""开工环境自检（只读、不联网）。

用法：
    .\\.venv\\Scripts\\python.exe tools/check_env.py
    python tools/check_env.py --strict

检查 Python 版本、SQLite/FTS5、依赖、开工文档与 Git 状态。
运行时依赖缺失记失败；开发依赖缺失默认记警告，--strict 时也记失败。
"""

from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import platform
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
MIN_PYTHON = (3, 12)
RUNTIME_MODULES = ("fastapi", "uvicorn", "pydantic")
DEV_MODULES = ("pytest", "httpx", "jsonschema", "ruff")
REQUIRED_FILES = (
    "AGENTS.md",
    "docs/standards/README.md",
    "docs/standards/06-session-startup-and-handoff.md",
    "docs/plans/START-HERE.md",
    "docs/plans/STATUS.md",
    "docs/plans/PLAN-20261225-正式开工.md",
    "tools/check_links.py",
)


class Checker:
    def __init__(self) -> None:
        self.passed = 0
        self.warned = 0
        self.failed = 0

    def ok(self, message: str) -> None:
        self.passed += 1
        print(f"[PASS] {message}")

    def warn(self, message: str) -> None:
        self.warned += 1
        print(f"[WARN] {message}")

    def fail(self, message: str) -> None:
        self.failed += 1
        print(f"[FAIL] {message}")


def module_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def check_python(check: Checker) -> None:
    version = sys.version_info
    label = f"Python {platform.python_version()} ({platform.python_implementation()})"
    if version[:2] < MIN_PYTHON:
        check.fail(f"{label}，需要 >= {MIN_PYTHON[0]}.{MIN_PYTHON[1]}")
    elif version[:2] > MIN_PYTHON:
        check.warn(f"{label}，项目基线为 {MIN_PYTHON[0]}.{MIN_PYTHON[1]}，新版本未验证")
    else:
        check.ok(label)


def check_sqlite(check: Checker) -> None:
    try:
        connection = sqlite3.connect(":memory:")
        try:
            connection.execute("CREATE VIRTUAL TABLE temp.fts_probe USING fts5(content)")
            connection.execute("INSERT INTO temp.fts_probe(content) VALUES (?)", ("fts5 self check",))
            rows = connection.execute(
                "SELECT content FROM temp.fts_probe WHERE fts_probe MATCH ?", ("fts5",)
            ).fetchall()
        finally:
            connection.close()
        if rows == [("fts5 self check",)]:
            check.ok(f"SQLite {sqlite3.sqlite_version}，FTS5 可用")
        else:
            check.fail("SQLite FTS5 查询结果不符合预期")
    except sqlite3.Error as exc:
        check.fail(f"SQLite FTS5 不可用：{exc}")


def check_modules(check: Checker, names: tuple[str, ...], kind: str, strict: bool) -> None:
    for name in names:
        if importlib.util.find_spec(name) is None:
            message = f"{kind}依赖 {name} 未安装"
            if kind == "运行时" or strict:
                check.fail(message)
            else:
                check.warn(message)
        else:
            check.ok(f"{kind}依赖 {name} {module_version(name) or '(版本未知)'}")


def check_files(check: Checker) -> None:
    missing = [rel for rel in REQUIRED_FILES if not (REPO_ROOT / rel).is_file()]
    if missing:
        check.fail("缺少开工文件：" + "、".join(missing))
    else:
        check.ok(f"开工文件齐全（{len(REQUIRED_FILES)} 个）")


def check_venv(check: Checker) -> None:
    in_venv = sys.prefix != sys.base_prefix
    if in_venv:
        check.ok(f"当前解释器在虚拟环境中：{sys.prefix}")
    elif (REPO_ROOT / ".venv").is_dir():
        check.warn("当前不在 .venv 中；请改用 .\\.venv\\Scripts\\python.exe 运行")
    else:
        check.warn("未发现 .venv；按 START-HERE 的说明创建（不要装全局包）")


def check_git(check: Checker) -> None:
    git_exe = shutil.which("git")
    if git_exe is None:
        check.warn("未找到 git 命令")
        return
    try:
        def run_git(*args: str) -> str:
            return subprocess.run(
                [git_exe, "-C", str(REPO_ROOT), *args],
                capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
            ).stdout.strip()

        branch = run_git("rev-parse", "--abbrev-ref", "HEAD")
        head = run_git("log", "-1", "--format=%h %s")
        status = run_git("status", "--porcelain")
        check.ok(f"Git 分支 {branch}，最新提交 {head}")
        changed = [line for line in status.splitlines() if line.strip()]
        if changed:
            check.warn(f"工作区有 {len(changed)} 项未提交改动；先看 git diff --stat，不要覆盖")
        else:
            check.ok("工作区干净")
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        check.warn(f"Git 状态读取失败：{exc}")


def main() -> int:
    parser = argparse.ArgumentParser(description="开工环境自检（只读、不联网）")
    parser.add_argument("--strict", action="store_true", help="开发依赖缺失也记为失败")
    args = parser.parse_args()

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    check = Checker()
    check_python(check)
    check_venv(check)
    check_sqlite(check)
    check_modules(check, RUNTIME_MODULES, "运行时", args.strict)
    check_modules(check, DEV_MODULES, "开发", args.strict)
    check_files(check)
    check_git(check)

    print(f"\n结果：通过 {check.passed} / 警告 {check.warned} / 失败 {check.failed}")
    return 1 if check.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

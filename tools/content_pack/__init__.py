"""Q1 内容补全包工具（q1-content-v1）：校验器与导入器。

- :mod:`validate_content_pack`：只读校验（manifest、三类 JSONL、包内引用与 ``--db`` 引用/冲突）。
- :mod:`import_content_pack`：先校验后导入（单事务、幂等、可 ``--dry-run``）。
- :mod:`common`：共享常量、JSON 解析、字段规格与数据库只读快照。

口径见 ``docs/standards/08-content-processing-format.md`` 与
``shared/import-templates/content-pack-v1/README.md``。
"""

from __future__ import annotations

__all__ = ["FORMAT_VERSION"]

FORMAT_VERSION = "q1-content-v1"

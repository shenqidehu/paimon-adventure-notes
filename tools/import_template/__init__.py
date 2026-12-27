"""Q1 样板导入工具（导入包校验脚本 + 通用导入器）。

- :mod:`validate_import_package`：标准库校验（manifest、JSONL、字段、引用、哈希、图像）。
- :mod:`import_entities`：把校验通过的包写入 SQLite 与内容寻址资产目录（幂等、单事务、可 dry-run）。
"""

__all__ = ["FORMAT_VERSION"]

FORMAT_VERSION = "q1-import-v1"

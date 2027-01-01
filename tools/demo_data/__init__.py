"""本地自建演示数据工具（S3-F 双端 v0.1 预览版演示库构建）。

- :mod:`build_demo_db`：把 ``shared/samples/demo-pack/`` 的自建演示数据导入成可直接给服务端
  使用的演示库（``q1.db`` + ``files/``）。
"""

from __future__ import annotations

from .build_demo_db import DEFAULT_OUT, build_demo_db, main

__all__ = ["DEFAULT_OUT", "build_demo_db", "main"]

"""pytest 共享夹具：隔离 Q1 环境变量，并提供默认配置下的 TestClient。"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

#: 会改变服务端配置的环境变量；每个用例开始前清掉，避免外部环境污染。
Q1_ENV_VARS: tuple[str, ...] = (
    "Q1_INSTANCE_ROLE",
    "Q1_UPSTREAM_PUBLISH",
    "Q1_DB_PATH",
    "Q1_FILES_DIR",
    "Q1_MAX_UPLOAD_BYTES",
    "Q1_SESSION_TTL_HOURS",
)


@pytest.fixture(autouse=True)
def isolate_q1_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """自动应用的夹具：删除 Q1_* 环境变量；用例结束后由 monkeypatch 自动还原。"""
    for name in Q1_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    yield


@pytest.fixture()
def client(isolate_q1_env: None) -> Iterator[TestClient]:
    """用当前环境变量新建一个应用实例，返回随上下文管理的 TestClient。"""
    # 延迟导入：收集阶段不触发 app.main 的模块级 create_app()，避免外部环境干扰。
    from app.main import create_app

    with TestClient(create_app()) as test_client:
        yield test_client

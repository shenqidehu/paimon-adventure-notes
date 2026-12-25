"""TASK-S1-D1-02：健康检查、能力协商、统一错误格式与环境变量配置的离线测试。"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import __version__
from app.config import REPO_ROOT, Settings, get_settings, load_settings

# 从测试文件位置独立推导仓库根，用来对照 config.py 的路径解析结果。
EXPECTED_REPO_ROOT = Path(__file__).resolve().parents[2]


def _capabilities_with_env(monkeypatch: pytest.MonkeyPatch, **env: str) -> dict[str, object]:
    """设置环境变量后用新建的 app 请求 capabilities，返回解析后的 JSON。"""
    from app.main import create_app

    for name, value in env.items():
        monkeypatch.setenv(name, value)
    with TestClient(create_app()) as test_client:
        response = test_client.get("/api/v1/capabilities")
    assert response.status_code == 200
    payload: dict[str, object] = response.json()
    return payload


# ---------- health ----------


def test_health_returns_ok_and_version(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["version"] == "0.1.0"
    assert payload["version"] == __version__


# ---------- capabilities ----------


def test_capabilities_defaults_to_self_hosted(client: TestClient) -> None:
    response = client.get("/api/v1/capabilities")
    assert response.status_code == 200
    payload = response.json()
    assert payload == {
        "instance_role": "self_hosted",
        "upstream_publish": False,
        "features": [],
    }
    assert payload["upstream_publish"] is False


def test_self_hosted_env_true_still_reports_upstream_publish_false(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = _capabilities_with_env(monkeypatch, Q1_UPSTREAM_PUBLISH="true")
    assert payload == {
        "instance_role": "self_hosted",
        "upstream_publish": False,
        "features": [],
    }
    assert payload["upstream_publish"] is False


@pytest.mark.parametrize("raw", ["true", "TRUE", "True", "1", "yes", "YES"])
def test_self_hosted_forces_upstream_publish_false_for_truthy_values(
    monkeypatch: pytest.MonkeyPatch, raw: str
) -> None:
    monkeypatch.setenv("Q1_INSTANCE_ROLE", "self_hosted")
    monkeypatch.setenv("Q1_UPSTREAM_PUBLISH", raw)
    settings = load_settings()
    assert settings.instance_role == "self_hosted"
    assert settings.upstream_publish is False


def test_official_without_publish_flag_defaults_to_false(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = _capabilities_with_env(monkeypatch, Q1_INSTANCE_ROLE="official")
    assert payload == {
        "instance_role": "official",
        "upstream_publish": False,
        "features": [],
    }
    assert payload["upstream_publish"] is False


def test_official_with_explicit_true_reports_upstream_publish_true(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = _capabilities_with_env(
        monkeypatch,
        Q1_INSTANCE_ROLE="official",
        Q1_UPSTREAM_PUBLISH="true",
    )
    assert payload == {
        "instance_role": "official",
        "upstream_publish": True,
        "features": [],
    }
    assert payload["upstream_publish"] is True


@pytest.mark.parametrize("raw", ["true", "TRUE", "True", "1", "yes", "YES"])
def test_official_parses_truthy_publish_spellings(
    monkeypatch: pytest.MonkeyPatch, raw: str
) -> None:
    monkeypatch.setenv("Q1_INSTANCE_ROLE", "official")
    monkeypatch.setenv("Q1_UPSTREAM_PUBLISH", raw)
    assert load_settings().upstream_publish is True


@pytest.mark.parametrize("raw", ["false", "FALSE", "False", "0", "no", "NO"])
def test_official_parses_falsy_publish_spellings(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    monkeypatch.setenv("Q1_INSTANCE_ROLE", "official")
    monkeypatch.setenv("Q1_UPSTREAM_PUBLISH", raw)
    assert load_settings().upstream_publish is False


def test_create_app_reads_configuration_per_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """monkeypatch 之后新建 app 生效；已创建的 app 保持自己的配置，不固化在导入时。"""
    from app.main import create_app

    with TestClient(create_app()) as default_client:
        monkeypatch.setenv("Q1_INSTANCE_ROLE", "official")
        monkeypatch.setenv("Q1_UPSTREAM_PUBLISH", "true")

        with TestClient(create_app()) as official_client:
            official_payload = official_client.get("/api/v1/capabilities").json()
        assert official_payload == {
            "instance_role": "official",
            "upstream_publish": True,
            "features": [],
        }

        default_payload = default_client.get("/api/v1/capabilities").json()
        assert default_payload == {
            "instance_role": "self_hosted",
            "upstream_publish": False,
            "features": [],
        }


def test_get_settings_delegates_to_current_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert get_settings() == load_settings()
    assert get_settings().instance_role == "self_hosted"
    monkeypatch.setenv("Q1_INSTANCE_ROLE", "official")
    monkeypatch.setenv("Q1_UPSTREAM_PUBLISH", "true")
    assert get_settings() == load_settings()
    assert get_settings().instance_role == "official"
    assert get_settings().upstream_publish is True


# ---------- 非法配置 ----------


@pytest.mark.parametrize("raw", ["admin", "OFFICIAL", "self-hosted", "superuser", ""])
def test_invalid_instance_role_raises_clear_error(
    monkeypatch: pytest.MonkeyPatch, raw: str
) -> None:
    monkeypatch.setenv("Q1_INSTANCE_ROLE", raw)
    with pytest.raises(ValueError) as excinfo:
        load_settings()
    message = str(excinfo.value)
    assert "Q1_INSTANCE_ROLE" in message
    assert "self_hosted" in message
    assert "official" in message
    if raw:
        assert raw in message


@pytest.mark.parametrize("raw", ["maybe", "2", "on", "off", "y", "n", "tru", "", " "])
def test_invalid_upstream_publish_raises_clear_error(
    monkeypatch: pytest.MonkeyPatch, raw: str
) -> None:
    monkeypatch.setenv("Q1_INSTANCE_ROLE", "official")
    monkeypatch.setenv("Q1_UPSTREAM_PUBLISH", raw)
    with pytest.raises(ValueError) as excinfo:
        load_settings()
    message = str(excinfo.value)
    assert "Q1_UPSTREAM_PUBLISH" in message
    assert "true/false/1/0/yes/no" in message


def test_invalid_upstream_publish_also_raises_for_self_hosted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """先校验再按角色屏蔽：自建实例写了无法解析的布尔值同样报配置错误。"""
    monkeypatch.setenv("Q1_UPSTREAM_PUBLISH", "maybe")
    with pytest.raises(ValueError, match="Q1_UPSTREAM_PUBLISH"):
        load_settings()


# ---------- Q1_DB_PATH ----------


def test_db_path_defaults_to_repo_root_server_data_q1_db() -> None:
    settings = load_settings()
    assert isinstance(settings, Settings)
    assert settings.instance_role == "self_hosted"
    assert settings.upstream_publish is False
    assert EXPECTED_REPO_ROOT == REPO_ROOT
    assert settings.db_path == EXPECTED_REPO_ROOT / "server" / "data" / "q1.db"
    assert settings.db_path.is_absolute()


@pytest.mark.parametrize(
    "raw",
    [
        "server/data/q1.db",
        "server/data/custom-relative.db",
        "var/data/q1.db",
        "q1.db",
    ],
)
def test_db_path_relative_resolves_against_repo_root(
    monkeypatch: pytest.MonkeyPatch, raw: str
) -> None:
    monkeypatch.setenv("Q1_DB_PATH", raw)
    settings = load_settings()
    assert settings.db_path == EXPECTED_REPO_ROOT / raw
    assert settings.db_path.is_absolute()


def test_db_path_relative_ignores_current_working_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("Q1_DB_PATH", "server/data/q1.db")
    assert load_settings().db_path == EXPECTED_REPO_ROOT / "server" / "data" / "q1.db"


def test_db_path_absolute_kept_as_is_without_creating_files(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    absolute = tmp_path / "not-created" / "q1-absolute.db"
    monkeypatch.setenv("Q1_DB_PATH", str(absolute))
    settings = load_settings()
    assert settings.db_path == absolute
    assert settings.db_path.is_absolute()
    assert not absolute.exists()
    assert not absolute.parent.exists()


# ---------- 统一错误格式 ----------


@pytest.mark.parametrize("path", ["/api/v1/nope", "/nope", "/api/v1"])
def test_unknown_path_returns_unified_not_found(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/json")
    payload = response.json()
    assert set(payload) == {"error"}
    assert "detail" not in payload
    error = payload["error"]
    assert set(error) == {"code", "message", "details"}
    assert error["code"] == "NOT_FOUND"
    assert error["details"] == {}
    assert isinstance(error["message"], str) and error["message"]
    assert "Traceback" not in response.text
    assert "site-packages" not in response.text


def test_method_not_allowed_returns_unified_error(client: TestClient) -> None:
    response = client.post("/api/v1/health")
    assert response.status_code == 405
    payload = response.json()
    assert set(payload) == {"error"}
    assert "detail" not in payload
    assert payload["error"]["code"] == "METHOD_NOT_ALLOWED"
    assert payload["error"]["details"] == {}
    assert "GET" in response.headers.get("allow", "")


def test_unhandled_exception_returns_unified_500_without_internal_details() -> None:
    from app.main import create_app

    application = create_app()

    @application.get("/api/v1/_test/boom")
    def _boom() -> None:
        raise RuntimeError("sensitive internal detail: C:/private/q1.db")

    with TestClient(application, raise_server_exceptions=False) as error_client:
        response = error_client.get("/api/v1/_test/boom")

    assert response.status_code == 500
    assert response.json() == {
        "error": {
            "code": "INTERNAL_ERROR",
            "message": "Internal server error",
            "details": {},
        }
    }
    assert "sensitive" not in response.text
    assert "Traceback" not in response.text

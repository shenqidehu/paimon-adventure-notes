"""S3 后置：管理员账户管理 API（GET /admin/users、PATCH /admin/users/{user_id}）测试。

全部使用 ``tmp_path`` 独立数据库；不触碰 ``server/data``。
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.s3_ai_support import assert_error, audit_rows, query_all, seed_user

BASE = "/api/v1"
ADMIN_ID = "usr_admin_0001"
MEMBER_ID = "usr_member_0002"
OTHER_ID = "usr_member_0003"


@pytest.fixture()
def env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolate_q1_env: None
) -> Iterator[SimpleNamespace]:
    db_path = tmp_path / "admin-users.db"
    monkeypatch.setenv("Q1_DB_PATH", str(db_path))
    monkeypatch.setenv("Q1_FILES_DIR", str(tmp_path / "files"))
    from app.main import create_app

    admin = seed_user(db_path, ADMIN_ID, role="admin", username="boss")
    member = seed_user(db_path, MEMBER_ID, role="member", username="alice")
    other = seed_user(db_path, OTHER_ID, role="member", username="bob")
    with TestClient(create_app()) as client:
        yield SimpleNamespace(
            client=client, db_path=db_path, admin=admin, member=member, other=other
        )


def _user_keys() -> set[str]:
    return {"id", "username", "display_name", "role", "created_at", "updated_at"}


def test_admin_users_requires_admin_and_rejects_anonymous(env: SimpleNamespace) -> None:
    assert_error(env.client.get(f"{BASE}/admin/users"), 401, "UNAUTHENTICATED")
    assert_error(env.client.get(f"{BASE}/admin/users", headers=env.member), 403, "FORBIDDEN")
    assert_error(
        env.client.patch(
            f"{BASE}/admin/users/{MEMBER_ID}", json={"role": "admin"}, headers=env.member
        ),
        403,
        "FORBIDDEN",
    )
    assert_error(
        env.client.patch(f"{BASE}/admin/users/{MEMBER_ID}", json={"role": "admin"}),
        401,
        "UNAUTHENTICATED",
    )
    # 未被提升：仍可检测为 member。
    rows = query_all(env.db_path, "SELECT id, role FROM users ORDER BY id")
    assert {row["id"]: row["role"] for row in rows} == {
        ADMIN_ID: "admin",
        MEMBER_ID: "member",
        OTHER_ID: "member",
    }


def test_admin_users_list_fields_pagination_and_no_password_hash(env: SimpleNamespace) -> None:
    response = env.client.get(f"{BASE}/admin/users", headers=env.admin)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"items", "total"}
    assert body["total"] == 3
    assert [item["id"] for item in body["items"]] == sorted([ADMIN_ID, MEMBER_ID, OTHER_ID])
    for item in body["items"]:
        assert set(item) == _user_keys()
        assert item["role"] in ("admin", "member")
        assert "password" not in json.dumps(item)
    assert "password_hash" not in response.text
    assert "test-only-password-hash" not in response.text

    page = env.client.get(f"{BASE}/admin/users", params={"limit": 1}, headers=env.admin)
    assert page.status_code == 200
    page_body = page.json()
    assert len(page_body["items"]) == 1 and page_body["total"] == 3
    second = env.client.get(
        f"{BASE}/admin/users", params={"limit": 1, "offset": 1}, headers=env.admin
    ).json()
    assert len(second["items"]) == 1 and second["total"] == 3
    assert second["items"][0]["id"] != page_body["items"][0]["id"]
    empty = env.client.get(
        f"{BASE}/admin/users", params={"limit": 50, "offset": 99}, headers=env.admin
    ).json()
    assert empty == {"items": [], "total": 3}

    for bad in ({"limit": 0}, {"limit": 201}, {"offset": -1}, {"limit": "x"}):
        assert_error(
            env.client.get(f"{BASE}/admin/users", params=bad, headers=env.admin),
            422,
            "VALIDATION_ERROR",
        )


def test_admin_can_change_role_and_cannot_demote_last_admin(env: SimpleNamespace) -> None:
    # member → admin：200，返回更新后的对象（不含 password_hash），写审计。
    promoted = env.client.patch(
        f"{BASE}/admin/users/{MEMBER_ID}", json={"role": "admin"}, headers=env.admin
    )
    assert promoted.status_code == 200, promoted.text
    promoted_body = promoted.json()
    assert set(promoted_body) == _user_keys()
    assert promoted_body["id"] == MEMBER_ID and promoted_body["role"] == "admin"
    assert "password_hash" not in promoted.text
    assert query_all(env.db_path, "SELECT role FROM users WHERE id = ?", (MEMBER_ID,)) == [
        {"role": "admin"}
    ]
    audits = audit_rows(env.db_path, target_type="other")
    assert len(audits) == 1
    audit = audits[0]
    assert audit["action"] == "update_user_role"
    assert audit["target_id"] == MEMBER_ID
    assert audit["submitted_by"] == ADMIN_ID
    assert audit["decision"] == "not_applicable"
    assert json.loads(audit["details"]) == {
        "target": "user",
        "from_role": "member",
        "to_role": "admin",
    }

    # 角色变更立即生效：被提升的 member 会话现在可访问管理员接口。
    assert env.client.get(f"{BASE}/admin/users", headers=env.member).status_code == 200

    # 已有 2 个 admin → 允许降级其中一个。
    demoted = env.client.patch(
        f"{BASE}/admin/users/{ADMIN_ID}", json={"role": "member"}, headers=env.member
    )
    assert demoted.status_code == 200, demoted.text
    assert demoted.json()["role"] == "member"
    assert env.client.get(f"{BASE}/admin/users", headers=env.admin).status_code == 403

    # 仅剩 MEMBER_ID 一个 admin → 降级它 409 LAST_ADMIN_FORBIDDEN，数据不变、不写新审计。
    audits_before = len(audit_rows(env.db_path, target_type="other"))
    refused = env.client.patch(
        f"{BASE}/admin/users/{MEMBER_ID}", json={"role": "member"}, headers=env.member
    )
    error = assert_error(refused, 409, "LAST_ADMIN_FORBIDDEN")
    assert error["details"] == {}
    rows = query_all(env.db_path, "SELECT id, role FROM users ORDER BY id")
    assert {row["id"]: row["role"] for row in rows}[MEMBER_ID] == "admin"
    assert len(audit_rows(env.db_path, target_type="other")) == audits_before


def test_admin_patch_validation_idempotency_and_not_found(env: SimpleNamespace) -> None:
    for bad in (
        {},
        {"role": "superuser"},
        {"role": "admin", "extra": 1},
        {"role": None},
    ):
        assert_error(
            env.client.patch(f"{BASE}/admin/users/{OTHER_ID}", json=bad, headers=env.admin),
            422,
            "VALIDATION_ERROR",
        )
    assert_error(
        env.client.patch(
            f"{BASE}/admin/users/usr_missing", json={"role": "admin"}, headers=env.admin
        ),
        404,
        "USER_NOT_FOUND",
    )

    # 角色未变化：幂等 200，不刷新 updated_at、不写审计。
    before = env.client.get(f"{BASE}/admin/users", headers=env.admin).json()["items"]
    target = next(item for item in before if item["id"] == OTHER_ID)
    same = env.client.patch(
        f"{BASE}/admin/users/{OTHER_ID}", json={"role": "member"}, headers=env.admin
    )
    assert same.status_code == 200
    assert same.json() == target
    assert audit_rows(env.db_path, target_type="other") == []


def test_admin_users_patch_endpoint_in_openapi() -> None:
    from app.main import create_app

    schema = create_app().openapi()
    assert "get" in schema["paths"]["/api/v1/admin/users"]
    assert "patch" in schema["paths"]["/api/v1/admin/users/{user_id}"]
    patch_op: dict[str, Any] = schema["paths"]["/api/v1/admin/users/{user_id}"]["patch"]
    assert patch_op["tags"] == ["auth"]
    schemas = schema["components"]["schemas"]
    assert "AdminUserOut" in schemas and "AdminUserListOut" in schemas

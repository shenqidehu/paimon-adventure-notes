"""内置 MemoryStore 离线测试：写入确认、账号隔离、编辑/停用、删除同步索引、清空/导出、策略与统计。

覆盖：
- 写入默认 pending（实例 require_confirmation=true），确认后才进入检索；confirm=true 直接确认；
- FTS5 检索只返回本人已确认且 active 的记忆 + 项目级只读种子；pending/disabled 不出现；
- 按账号隔离：他人/管理员都读不到别人的原文（404），管理员统计只含计数；
- 编辑内容同步更新 FTS（旧词不再命中、新词命中）；停用后不参与检索、启用后恢复；
- 删除同步移除确认行与 FTS 索引（触发器），integrity-check 通过；
- 清空（须 confirm=true、不触碰种子）、导出（须 confirm=true、仅本人、含 pending）；
- 项目级种子只读（PATCH/DELETE/confirm 403；clear 不删；重复加载幂等）；
- 实例记忆策略仅管理员可改，MVP 仅 builtin + 无向量；统计只含计数；
- 校验/分页/过滤器/LIKE 转义。
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.db import apply_migrations, connect
from app.errors import NotFoundError
from app.repositories.s3_ai import SqliteMemoryStore
from tests.s3_ai_support import (
    assert_error,
    audit_rows,
    query_all,
    query_scalar,
    seed_user,
    table_dump_contains,
)

BASE = "/api/v1"


@pytest.fixture()
def env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isolate_q1_env: None
) -> Iterator[SimpleNamespace]:
    db_path = tmp_path / "s3-ai-memory.db"
    files_dir = tmp_path / "files"
    monkeypatch.setenv("Q1_DB_PATH", str(db_path))
    monkeypatch.setenv("Q1_FILES_DIR", str(files_dir))
    monkeypatch.delenv("Q1_AI_MASTER_KEY", raising=False)
    monkeypatch.delenv("Q1_AI_BASELINE_HMAC_KEY", raising=False)
    from app.main import create_app

    with TestClient(create_app()) as client:
        yield SimpleNamespace(
            client=client, db_path=db_path, files_dir=files_dir, tmp_path=tmp_path
        )


@pytest.fixture()
def admin(env: SimpleNamespace) -> dict[str, str]:
    return seed_user(env.db_path, "usr_admin", role="admin")


@pytest.fixture()
def member(env: SimpleNamespace) -> dict[str, str]:
    return seed_user(env.db_path, "usr_member", role="member")


@pytest.fixture()
def other(env: SimpleNamespace) -> dict[str, str]:
    return seed_user(env.db_path, "usr_other", role="member")


def _add(
    env: SimpleNamespace, headers: dict[str, str], content: str, **overrides: object
) -> dict[str, object]:
    payload: dict[str, object] = {"content": content, "type": "fact"}
    payload.update(overrides)
    response = env.client.post(f"{BASE}/me/memories", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return dict(response.json())


def _ids(items: list[dict[str, object]]) -> list[str]:
    return [str(item["id"]) for item in items]


def _search(
    env: SimpleNamespace, headers: dict[str, str], q: str, **params: object
) -> list[dict[str, object]]:
    response = env.client.get(
        f"{BASE}/me/memories/search", params={"q": q, **params}, headers=headers
    )
    assert response.status_code == 200, response.text
    return [dict(item) for item in response.json()["items"]]


def _fts_count(env: SimpleNamespace, phrase: str) -> int:
    value = query_scalar(
        env.db_path,
        "SELECT COUNT(*) FROM memories_fts WHERE memories_fts MATCH ?",
        ('"' + phrase + '"',),
    )
    return int(value or 0)


# ---------------------------------------------------------------------------
# 写入确认与检索
# ---------------------------------------------------------------------------


def test_memory_write_requires_confirmation_and_search_only_confirmed(
    env: SimpleNamespace, member: dict[str, str]
) -> None:
    content = "我在动量题上容易出错，需要先画受力图"
    created = _add(env, member, content, type="weak_point")
    assert created["id"].startswith("mem_")
    assert created["owner_account_id"] == "usr_member"
    assert created["scope"] == "account" and created["type"] == "weak_point"
    assert created["source"] == "user" and created["status"] == "active"
    assert created["confirmation_state"] == "pending"
    assert created["confirmed_at"] is None
    assert created["readonly"] is False
    assert created["confidence"] == pytest.approx(0.8)
    memory_id = str(created["id"])

    listed = env.client.get(f"{BASE}/me/memories", params={"scope": "account"}, headers=member)
    assert listed.status_code == 200
    assert _ids(listed.json()["items"]) == [memory_id]
    assert listed.json()["items"][0]["confirmation_state"] == "pending"
    assert listed.json()["next_cursor"] is None

    # 未确认的 pending 记忆不参与检索（短词 LIKE 与长词 FTS 都不返回）。
    assert _search(env, member, "受力图") == []
    assert _search(env, member, "动量") == []
    # 数据库里 FTS 索引已建立（内容被索引），但检索按确认状态过滤。
    assert _fts_count(env, "受力图") == 1

    confirmed = env.client.post(f"{BASE}/me/memories/{memory_id}/confirm", headers=member)
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["confirmation_state"] == "confirmed"
    confirmed_at = confirmed.json()["confirmed_at"]
    assert confirmed_at is not None and confirmed_at.endswith("+00:00")
    again = env.client.post(f"{BASE}/me/memories/{memory_id}/confirm", headers=member)
    assert again.status_code == 200
    assert again.json()["confirmation_state"] == "confirmed"
    assert again.json()["confirmed_at"] == confirmed_at  # 幂等，不改确认时间

    assert _ids(_search(env, member, "受力图")) == [memory_id]  # 3 字：FTS trigram
    assert _ids(_search(env, member, "动量题")) == [memory_id]  # 3 字：FTS trigram
    assert _ids(_search(env, member, "受力图")) == [memory_id]
    assert _ids(_search(env, member, "动量")) == [memory_id]  # 2 字：LIKE 回退
    assert _search(env, member, "完全不存在的关键词") == []

    # 关闭 require_confirmation 前：confirm=true 表示调用方已获用户确认，直接 confirmed。
    direct = _add(env, member, "偏好先看例题再做题", type="preference", confirm=True)
    assert direct["confirmation_state"] == "confirmed" and direct["confirmed_at"] is not None
    # 默认（未传 confirm）：仍为 pending。
    assert (
        _add(env, member, "学习目标：本周复习动量", type="goal")["confirmation_state"] == "pending"
    )

    # 数据库确认行。
    states = {
        row["memory_id"]: row["state"]
        for row in query_all(
            env.db_path, "SELECT memory_id, state, confirmed_at FROM memory_confirmations"
        )
    }
    assert states[memory_id] == "confirmed"
    assert states[str(direct["id"])] == "confirmed"
    assert sorted(states.values()) == ["confirmed", "confirmed", "pending"]

    # 审计脱敏：create/confirm 只记标识/枚举；不写记忆原文。
    audits = audit_rows(env.db_path, target_type="memory_item")
    assert [a["action"] for a in audits] == ["create", "confirm", "create", "create"]
    assert "确认" not in audits[1]["details"] and "scope" in audits[1]["details"]
    for fragment in ("受力图", "动量题", "例题", "本周复习"):
        assert table_dump_contains(env.db_path, "audit_logs", fragment) is False


# ---------------------------------------------------------------------------
# 账号隔离与管理员不读他人原文
# ---------------------------------------------------------------------------


def test_memory_isolation_and_admin_cannot_read_others(
    env: SimpleNamespace, admin: dict[str, str], member: dict[str, str], other: dict[str, str]
) -> None:
    member_note = _add(
        env, member, "仅属于 member 的机密学习笔记：动量守恒", type="fact", confirm=True
    )
    other_note = _add(env, other, "other 的偏好：先做基础题", type="preference", confirm=True)
    admin_note = _add(env, admin, "admin 自己的偏好：简洁回答", type="preference", confirm=True)
    member_id, other_id, admin_id = (
        str(member_note["id"]),
        str(other_note["id"]),
        str(admin_note["id"]),
    )

    # other 只看到自己的 + 种子；看不到/改不了/删不了 member 的记忆。
    other_list = env.client.get(
        f"{BASE}/me/memories", params={"scope": "account"}, headers=other
    ).json()["items"]
    assert _ids(other_list) == [other_id]
    assert "动量守恒" not in env.client.get(f"{BASE}/me/memories", headers=other).text
    assert_error(
        env.client.get(f"{BASE}/me/memories/{member_id}", headers=other), 404, "AI_MEMORY_NOT_FOUND"
    )
    assert_error(
        env.client.patch(
            f"{BASE}/me/memories/{member_id}", json={"content": "篡改"}, headers=other
        ),
        404,
        "AI_MEMORY_NOT_FOUND",
    )
    assert_error(
        env.client.delete(f"{BASE}/me/memories/{member_id}", headers=other),
        404,
        "AI_MEMORY_NOT_FOUND",
    )
    assert_error(
        env.client.post(f"{BASE}/me/memories/{member_id}/confirm", headers=other),
        404,
        "AI_MEMORY_NOT_FOUND",
    )
    assert _search(env, other, "动量守恒") == []
    assert _ids(_search(env, other, "基础题")) == [other_id]

    # 管理员通过 /me/memories 只能读自己的；没有任何读他人原文的管理接口。
    admin_list = env.client.get(
        f"{BASE}/me/memories", params={"scope": "account"}, headers=admin
    ).json()["items"]
    assert _ids(admin_list) == [admin_id]
    admin_all = env.client.get(f"{BASE}/me/memories", headers=admin)
    assert "机密学习笔记" not in admin_all.text and "先做基础题" not in admin_all.text
    assert_error(
        env.client.get(f"{BASE}/me/memories/{member_id}", headers=admin), 404, "AI_MEMORY_NOT_FOUND"
    )
    assert_error(
        env.client.patch(
            f"{BASE}/me/memories/{member_id}", json={"status": "disabled"}, headers=admin
        ),
        404,
        "AI_MEMORY_NOT_FOUND",
    )
    assert_error(
        env.client.delete(f"{BASE}/me/memories/{member_id}", headers=admin),
        404,
        "AI_MEMORY_NOT_FOUND",
    )
    assert _search(env, admin, "机密学习笔记") == []
    assert _search(env, admin, "学习笔记") == []
    # 管理统计只含计数与分布，不含任何账号标识或原文。
    stats = env.client.get(f"{BASE}/admin/ai/memory/stats", headers=admin)
    assert stats.status_code == 200, stats.text
    data = stats.json()
    assert data["project_seed_items"] == 6
    assert data["account_items"] == 3
    assert data["total_items"] == 9
    assert data["owners_with_items"] == 3
    assert data["by_scope"] == {"project": 6, "account": 3}
    assert data["by_status"] == {"active": 9}
    assert data["by_confirmation"] == {"confirmed": 9}
    assert "usr_member" not in stats.text and "usr_admin" not in stats.text
    for fragment in ("机密学习笔记", "先做基础题", "简洁回答"):
        assert fragment not in stats.text

    # 本人可以检索自己的已确认记忆；不会检索到别人的。
    mine = _search(env, member, "机密学习")
    assert _ids(mine) == [member_id]
    assert all(item["owner_account_id"] == "usr_member" for item in mine)


# ---------------------------------------------------------------------------
# 编辑、停用与索引同步
# ---------------------------------------------------------------------------


def test_memory_edit_disable_and_index_rollover(
    env: SimpleNamespace, member: dict[str, str]
) -> None:
    created = _add(env, member, "旧内容：我偏好先看例题", type="preference", confirm=True)
    memory_id = str(created["id"])
    assert _ids(_search(env, member, "先看例题")) == [memory_id]

    updated = env.client.patch(
        f"{BASE}/me/memories/{memory_id}",
        json={"content": "新内容：我偏好先看概念", "confidence": 0.9},
        headers=member,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["content"] == "新内容：我偏好先看概念"
    assert updated.json()["confidence"] == pytest.approx(0.9)
    assert updated.json()["confirmation_state"] == "confirmed"
    # FTS 触发器同步：旧词不再命中，新词命中。
    assert _search(env, member, "先看例题") == []
    assert _ids(_search(env, member, "先看概念")) == [memory_id]
    assert _fts_count(env, "先看例题") == 0 and _fts_count(env, "先看概念") == 1

    # 停用后不参与检索；重新启用后恢复。
    disabled = env.client.patch(
        f"{BASE}/me/memories/{memory_id}", json={"status": "disabled"}, headers=member
    )
    assert disabled.status_code == 200 and disabled.json()["status"] == "disabled"
    assert _search(env, member, "先看概念") == []
    enabled = env.client.patch(
        f"{BASE}/me/memories/{memory_id}", json={"status": "active"}, headers=member
    )
    assert enabled.status_code == 200 and _ids(_search(env, member, "先看概念")) == [memory_id]

    # type 可编辑；expires_at 可设置与清空（显式 null）。
    typed = env.client.patch(
        f"{BASE}/me/memories/{memory_id}",
        json={"type": "goal", "expires_at": "2030-01-01T00:00:00+00:00"},
        headers=member,
    )
    assert typed.status_code == 200 and typed.json()["type"] == "goal"
    assert typed.json()["expires_at"] == "2030-01-01T00:00:00+00:00"
    cleared = env.client.patch(
        f"{BASE}/me/memories/{memory_id}", json={"expires_at": None}, headers=member
    )
    assert cleared.status_code == 200 and cleared.json()["expires_at"] is None

    # 校验：空 PATCH 400；显式 null 422；空内容/非法枚举/越界/未知字段 422。
    assert_error(
        env.client.patch(f"{BASE}/me/memories/{memory_id}", json={}, headers=member),
        400,
        "EMPTY_UPDATE",
    )
    assert_error(
        env.client.patch(f"{BASE}/me/memories/{memory_id}", json={"content": None}, headers=member),
        422,
        "VALIDATION_ERROR",
    )
    for bad in (
        {"content": ""},
        {"content": "   "},
        {"content": "x" * 4001},
        {"type": "unknown"},
        {"status": "deleted"},
        {"confidence": 1.5},
        {"expires_at": "2030-01-01"},
        {"expires_at": "not-a-date"},
        {"owner_account_id": "usr_other"},
    ):
        assert_error(
            env.client.patch(f"{BASE}/me/memories/{memory_id}", json=bad, headers=member),
            422,
            "VALIDATION_ERROR",
        )
    assert_error(
        env.client.patch(f"{BASE}/me/memories/mem_missing", json={"content": "x"}, headers=member),
        404,
        "AI_MEMORY_NOT_FOUND",
    )
    # 审计不写新/旧原文。
    for fragment in ("旧内容", "新内容", "先看例题", "先看概念"):
        assert table_dump_contains(env.db_path, "audit_logs", fragment) is False
    updates = [
        a for a in audit_rows(env.db_path, target_type="memory_item") if a["action"] == "update"
    ]
    assert len(updates) >= 5
    assert all("fields" in a["details"] for a in updates)


# ---------------------------------------------------------------------------
# 删除同步索引
# ---------------------------------------------------------------------------


def test_memory_delete_syncs_fts_and_confirm_rows(
    env: SimpleNamespace, member: dict[str, str]
) -> None:
    created = _add(env, member, "要删除的独特词汇甲乙丙丁", type="fact", confirm=True)
    memory_id = str(created["id"])
    assert _fts_count(env, "独特词汇") == 1
    assert (
        query_scalar(
            env.db_path,
            "SELECT COUNT(*) FROM memory_confirmations WHERE memory_id = ?",
            (memory_id,),
        )
        == 1
    )
    assert _ids(_search(env, member, "独特词汇")) == [memory_id]

    deleted = env.client.delete(f"{BASE}/me/memories/{memory_id}", headers=member)
    assert deleted.status_code == 204 and deleted.content == b""
    assert_error(
        env.client.get(f"{BASE}/me/memories/{memory_id}", headers=member),
        404,
        "AI_MEMORY_NOT_FOUND",
    )
    assert (
        query_scalar(env.db_path, "SELECT COUNT(*) FROM memories WHERE id = ?", (memory_id,)) == 0
    )
    assert (
        query_scalar(
            env.db_path,
            "SELECT COUNT(*) FROM memory_confirmations WHERE memory_id = ?",
            (memory_id,),
        )
        == 0
    )
    assert _fts_count(env, "独特词汇") == 0
    assert _search(env, member, "独特词汇") == []
    # FTS 外部内容表完整性检查通过。
    conn = connect(env.db_path)
    try:
        conn.execute("INSERT INTO memories_fts(memories_fts) VALUES('integrity-check')")
    finally:
        conn.close()
    assert_error(
        env.client.delete(f"{BASE}/me/memories/{memory_id}", headers=member),
        404,
        "AI_MEMORY_NOT_FOUND",
    )
    deletes = [
        a for a in audit_rows(env.db_path, target_type="memory_item") if a["action"] == "delete"
    ]
    assert len(deletes) == 1
    assert "独特词汇" not in str(deletes)


# ---------------------------------------------------------------------------
# 清空与导出
# ---------------------------------------------------------------------------


def test_memory_clear_and_export_require_confirmation_and_keep_seeds(
    env: SimpleNamespace, member: dict[str, str]
) -> None:
    first = _add(env, member, "导出用记忆一：立体几何辅助线", type="weak_point", confirm=True)
    second = _add(
        env, member, "导出用记忆二：会话摘要", type="session_summary", scope="session", confirm=True
    )
    third = _add(env, member, "导出用记忆三：待确认内容", type="preference")
    ids = {str(first["id"]), str(second["id"]), str(third["id"])}

    # 导出须 confirm=true。
    for body in ({}, {"confirm": False}):
        assert_error(
            env.client.post(f"{BASE}/me/memories/export", json=body, headers=member),
            422,
            "CONFIRMATION_REQUIRED",
        )
    exported = env.client.post(f"{BASE}/me/memories/export", json={"confirm": True}, headers=member)
    assert exported.status_code == 200, exported.text
    payload = exported.json()
    assert payload["account_id"] == "usr_member"
    assert payload["count"] == 3
    assert payload["exported_at"].endswith("+00:00")
    # 导出包含本人全部账号/会话记忆（含 pending 与 session）；不含项目种子与他人数据。
    assert {m["id"] for m in payload["memories"]} == ids
    assert all(m["owner_account_id"] == "usr_member" for m in payload["memories"])
    assert all(
        m["scope"] in ("account", "session") and m["readonly"] is False for m in payload["memories"]
    )
    states = {m["id"]: m["confirmation_state"] for m in payload["memories"]}
    assert states[str(third["id"])] == "pending" and states[str(first["id"])] == "confirmed"

    # 清空须 confirm=true。
    for body in ({}, {"confirm": False}):
        assert_error(
            env.client.post(f"{BASE}/me/memories/clear", json=body, headers=member),
            422,
            "CONFIRMATION_REQUIRED",
        )
    cleared_account = env.client.post(
        f"{BASE}/me/memories/clear", json={"confirm": True, "scope": "account"}, headers=member
    )
    assert cleared_account.status_code == 200, cleared_account.text
    assert cleared_account.json() == {"deleted": 2, "scope": "account"}
    remaining = env.client.get(
        f"{BASE}/me/memories", params={"scope": "account"}, headers=member
    ).json()["items"]
    assert remaining == []
    session_items = env.client.get(
        f"{BASE}/me/memories", params={"scope": "session"}, headers=member
    ).json()["items"]
    assert _ids(session_items) == [str(second["id"])]
    assert query_scalar(env.db_path, "SELECT COUNT(*) FROM memory_confirmations") == 1

    cleared_all = env.client.post(
        f"{BASE}/me/memories/clear", json={"confirm": True, "scope": "all"}, headers=member
    )
    assert cleared_all.status_code == 200
    assert cleared_all.json() == {"deleted": 1, "scope": "all"}
    left = env.client.get(f"{BASE}/me/memories", headers=member).json()["items"]
    assert len(left) == 6
    assert all(item["scope"] == "project" and item["readonly"] is True for item in left)
    assert (
        query_scalar(
            env.db_path, "SELECT COUNT(*) FROM memories WHERE owner_account_id IS NOT NULL"
        )
        == 0
    )
    assert query_scalar(env.db_path, "SELECT COUNT(*) FROM memory_confirmations") == 0
    assert query_scalar(env.db_path, "SELECT COUNT(*) FROM memories WHERE source = 'baseline'") == 6
    assert _search(env, member, "导出用记忆") == []
    assert _search(env, member, "立体几何") == []
    # 二次清空：0 条被删，不报错。
    again = env.client.post(f"{BASE}/me/memories/clear", json={"confirm": True}, headers=member)
    assert again.status_code == 200 and again.json()["deleted"] == 0
    # 审计只记计数/范围，不含原文。
    item_audits = audit_rows(env.db_path, target_type="memory_item")
    clear_audits = [a for a in item_audits if a["action"] == "clear"]
    assert len(clear_audits) == 3
    assert "deleted" in clear_audits[0]["details"] and "scope" in clear_audits[0]["details"]
    for fragment in ("立体几何", "会话摘要", "待确认内容"):
        assert table_dump_contains(env.db_path, "audit_logs", fragment) is False
        assert table_dump_contains(env.db_path, "memories", fragment) is False


# ---------------------------------------------------------------------------
# 项目级种子记忆只读
# ---------------------------------------------------------------------------


def test_project_seed_memories_are_readonly_and_materialized_once(
    env: SimpleNamespace, admin: dict[str, str], member: dict[str, str]
) -> None:
    listed = env.client.get(f"{BASE}/me/memories", params={"scope": "project"}, headers=member)
    assert listed.status_code == 200, listed.text
    seeds = listed.json()["items"]
    assert len(seeds) == 6
    assert [s["id"] for s in seeds] == ["bm_001", "bm_002", "bm_003", "bm_004", "bm_005", "bm_006"]
    for seed in seeds:
        assert seed["scope"] == "project" and seed["source"] == "baseline"
        assert seed["owner_account_id"] is None and seed["readonly"] is True
        assert seed["confirmation_state"] == "confirmed" and seed["status"] == "active"
        assert seed["confidence"] == 1.0
    assert "问派蒙" in str(seeds[0]["content"])
    assert "teaching_principle" not in str(seeds)  # 基线类型映射为 memories.type 7 类
    types = {s["id"]: s["type"] for s in seeds}
    assert types == {
        "bm_001": "fact",
        "bm_002": "preference",
        "bm_003": "fact",
        "bm_004": "preference",
        "bm_005": "preference",
        "bm_006": "preference",
    }
    db_types = {
        row["id"]: row["type"]
        for row in query_all(env.db_path, "SELECT id, type FROM memories WHERE source = 'baseline'")
    }
    assert db_types == types
    assert (
        query_scalar(
            env.db_path, "SELECT COUNT(*) FROM memory_confirmations WHERE memory_id LIKE 'bm_%'"
        )
        == 0
    )

    # 种子只读：PATCH / DELETE / confirm 都 403；GET 可读。
    assert env.client.get(f"{BASE}/me/memories/bm_001", headers=member).json()["readonly"] is True
    assert_error(
        env.client.patch(
            f"{BASE}/me/memories/bm_001", json={"content": "篡改种子"}, headers=member
        ),
        403,
        "AI_MEMORY_READONLY",
    )
    assert_error(
        env.client.patch(f"{BASE}/me/memories/bm_001", json={"status": "disabled"}, headers=admin),
        403,
        "AI_MEMORY_READONLY",
    )
    assert_error(
        env.client.delete(f"{BASE}/me/memories/bm_001", headers=member), 403, "AI_MEMORY_READONLY"
    )
    assert_error(
        env.client.delete(f"{BASE}/me/memories/bm_001", headers=admin), 403, "AI_MEMORY_READONLY"
    )
    assert_error(
        env.client.post(f"{BASE}/me/memories/bm_001/confirm", headers=member),
        403,
        "AI_MEMORY_READONLY",
    )
    assert (
        query_scalar(env.db_path, "SELECT content FROM memories WHERE id = 'bm_001'")
        == seeds[0]["content"]
    )

    # 用户不能经 /me/memories 创建 project/baseline 记忆。
    assert_error(
        env.client.post(
            f"{BASE}/me/memories",
            json={"content": "x", "type": "fact", "scope": "project"},
            headers=member,
        ),
        422,
        "VALIDATION_ERROR",
    )
    assert_error(
        env.client.post(
            f"{BASE}/me/memories",
            json={"content": "x", "type": "fact", "source": "baseline"},
            headers=member,
        ),
        422,
        "VALIDATION_ERROR",
    )
    # 种子可被检索（已确认；project 可见）。
    assert "bm_001" in _ids(_search(env, member, "问派蒙"))

    # 本人在有种子时新建/清空：种子不受影响。
    own = _add(env, member, "普通学习偏好", type="preference", confirm=True)
    env.client.post(f"{BASE}/me/memories/clear", json={"confirm": True}, headers=member)
    assert query_scalar(env.db_path, "SELECT COUNT(*) FROM memories WHERE source = 'baseline'") == 6
    assert env.client.get(f"{BASE}/me/memories/{own['id']}", headers=member).status_code == 404

    # 管理员显式加载：幂等（种子已存在 → unchanged 6）。
    loaded = env.client.post(f"{BASE}/admin/ai/baseline/load", headers=admin)
    assert loaded.status_code == 200, loaded.text
    assert loaded.json() == {
        "version": "ai-baseline-v1.0.0",
        "inserted": 0,
        "updated": 0,
        "unchanged": 6,
        "removed": 0,
    }
    # 种子没有写入用户确认表；删除索引仍与 memories 一致。
    assert (
        query_scalar(
            env.db_path, "SELECT COUNT(*) FROM memory_confirmations WHERE memory_id LIKE 'bm_%'"
        )
        == 0
    )
    conn = connect(env.db_path)
    try:
        conn.execute("INSERT INTO memories_fts(memories_fts) VALUES('integrity-check')")
    finally:
        conn.close()
    load_audits = [
        a
        for a in audit_rows(env.db_path, target_type="ai_baseline_package")
        if a["action"] == "load_seeds"
    ]
    assert len(load_audits) == 2  # 懒加载 1 次 + 显式加载 1 次
    assert all('"unchanged"' in a["details"] or "unchanged" in a["details"] for a in load_audits)
    # 种子正文不进审计。
    for seed in seeds:
        assert str(seed["content"])[:12] not in str(load_audits)


# ---------------------------------------------------------------------------
# 实例记忆策略（仅管理员）与统计
# ---------------------------------------------------------------------------


def test_memory_settings_admin_only_and_effect_on_writes(
    env: SimpleNamespace, admin: dict[str, str], member: dict[str, str], other: dict[str, str]
) -> None:
    assert_error(env.client.get(f"{BASE}/admin/ai/memory/settings"), 401, "UNAUTHENTICATED")
    assert_error(
        env.client.get(f"{BASE}/admin/ai/memory/settings", headers=member), 403, "FORBIDDEN"
    )
    assert_error(
        env.client.put(
            f"{BASE}/admin/ai/memory/settings", json={"require_confirmation": False}, headers=member
        ),
        403,
        "FORBIDDEN",
    )
    defaults = env.client.get(f"{BASE}/admin/ai/memory/settings", headers=admin)
    assert defaults.status_code == 200
    data = defaults.json()
    assert data["enabled"] is True and data["provider"] == "builtin"
    assert data["auto_extract"] is False and data["require_confirmation"] is True
    assert data["retention_days"] == 180 and data["max_items"] == 500
    assert data["top_k"] == 6 and data["inject_token_budget"] == 800
    assert data["vector_enabled"] is False and data["embedding_provider_id"] is None
    assert data["sensitive_filter"] == ["name", "school", "api_key", "image"]
    assert query_scalar(env.db_path, "SELECT COUNT(*) FROM memory_settings") == 1

    # 关闭写入确认 → 新记忆直接 confirmed（策略生效）。
    put = env.client.put(
        f"{BASE}/admin/ai/memory/settings", json={"require_confirmation": False}, headers=admin
    )
    assert put.status_code == 200 and put.json()["require_confirmation"] is False
    created = _add(env, member, "策略关闭确认后直接写入", type="preference")
    assert created["confirmation_state"] == "confirmed"
    # 恢复默认：再写仍 pending。
    env.client.put(
        f"{BASE}/admin/ai/memory/settings", json={"require_confirmation": True}, headers=admin
    )
    assert _add(env, member, "恢复确认后写入", type="preference")["confirmation_state"] == "pending"

    # 不支持的后端/向量能力显式拒绝；非法范围 422；空更新 400；未知字段 422。
    assert_error(
        env.client.put(
            f"{BASE}/admin/ai/memory/settings", json={"provider": "mem0"}, headers=admin
        ),
        422,
        "AI_MEMORY_PROVIDER_UNAVAILABLE",
    )
    assert_error(
        env.client.put(
            f"{BASE}/admin/ai/memory/settings", json={"provider": "langmem_eval"}, headers=admin
        ),
        422,
        "AI_MEMORY_PROVIDER_UNAVAILABLE",
    )
    assert_error(
        env.client.put(
            f"{BASE}/admin/ai/memory/settings", json={"vector_enabled": True}, headers=admin
        ),
        422,
        "AI_MEMORY_VECTOR_UNAVAILABLE",
    )
    for bad in (
        {"max_items": 0},
        {"top_k": 51},
        {"retention_days": 3651},
        {"inject_token_budget": 0},
        {"enabled": None},
        {"unknown": 1},
    ):
        assert_error(
            env.client.put(f"{BASE}/admin/ai/memory/settings", json=bad, headers=admin),
            422,
            "VALIDATION_ERROR",
        )
    assert_error(
        env.client.put(f"{BASE}/admin/ai/memory/settings", json={}, headers=admin),
        400,
        "EMPTY_UPDATE",
    )
    assert_error(
        env.client.put(
            f"{BASE}/admin/ai/memory/settings",
            json={"embedding_provider_id": "aip_missing"},
            headers=admin,
        ),
        404,
        "AI_PROVIDER_NOT_FOUND",
    )
    # 合法更新并回显。
    updated = env.client.put(
        f"{BASE}/admin/ai/memory/settings",
        json={
            "top_k": 3,
            "retention_days": 30,
            "inject_token_budget": 200,
            "auto_extract": True,
            "sensitive_filter": ["name", "school"],
        },
        headers=admin,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["top_k"] == 3 and updated.json()["retention_days"] == 30
    assert updated.json()["inject_token_budget"] == 200 and updated.json()["auto_extract"] is True
    assert updated.json()["sensitive_filter"] == ["name", "school"]

    # 关闭总开关 → 新增被拒 422 AI_MEMORY_DISABLED；已存在的仍可读。
    env.client.put(f"{BASE}/admin/ai/memory/settings", json={"enabled": False}, headers=admin)
    assert_error(
        env.client.post(
            f"{BASE}/me/memories", json={"content": "关停后写入", "type": "fact"}, headers=member
        ),
        422,
        "AI_MEMORY_DISABLED",
    )
    assert env.client.get(f"{BASE}/me/memories", headers=member).status_code == 200
    env.client.put(
        f"{BASE}/admin/ai/memory/settings", json={"enabled": True, "max_items": 1}, headers=admin
    )

    # max_items 上限：other 账号已有 0 条 → 第 1 条成功、第 2 条被拒；删后可再写。
    first = _add(env, other, "other 的第一条记忆", type="fact")
    assert (
        query_scalar(
            env.db_path, "SELECT COUNT(*) FROM memories WHERE owner_account_id = 'usr_other'"
        )
        == 1
    )
    assert_error(
        env.client.post(
            f"{BASE}/me/memories",
            json={"content": "other 的第二条记忆", "type": "fact"},
            headers=other,
        ),
        422,
        "AI_MEMORY_LIMIT_REACHED",
    )
    env.client.delete(f"{BASE}/me/memories/{first['id']}", headers=other)
    assert _add(env, other, "删除后重新写入", type="fact")["confirmation_state"] == "pending"

    # 审计：other 表 target_type='other'，只记字段名；不含记忆原文。
    audits = [
        a
        for a in audit_rows(env.db_path, target_type="other")
        if a["target_id"] == "memory_settings"
    ]
    assert len(audits) == 5
    assert all(a["action"] == "update" and "fields" in a["details"] for a in audits)
    for fragment in ("策略关闭", "恢复确认", "other 的第一条"):
        assert table_dump_contains(env.db_path, "audit_logs", fragment) is False


# ---------------------------------------------------------------------------
# 校验、过滤器与分页
# ---------------------------------------------------------------------------


def test_memory_create_and_search_validation(env: SimpleNamespace, member: dict[str, str]) -> None:
    for bad in (
        {"content": "", "type": "fact"},
        {"content": "   ", "type": "fact"},
        {"content": "x" * 4001, "type": "fact"},
        {"content": "x", "type": "unknown"},
        {"content": "x", "type": "fact", "scope": "project"},
        {"content": "x", "type": "fact", "source": "baseline"},
        {"content": "x", "type": "fact", "confidence": -0.1},
        {"content": "x", "type": "fact", "confidence": 1.1},
        {"content": "x", "type": "fact", "expires_at": "2030-01-01"},
        {"content": "x", "type": "fact", "expires_at": "bad-value"},
        {"content": "x", "type": "fact", "owner_account_id": "usr_other"},
        {"type": "fact"},
    ):
        response = env.client.post(f"{BASE}/me/memories", json=bad, headers=member)
        assert_error(response, 422, "VALIDATION_ERROR")
        assert "x" * 100 not in response.text
    # 合法变体：session 作用域、imported 来源、带 Z 的过期时间、待确认默认。
    ok = _add(
        env,
        member,
        "会话级记忆：这次先复习函数",
        type="session_summary",
        scope="session",
        source="imported",
        confidence=0.5,
        expires_at="2030-01-01T00:00:00Z",
    )
    assert (
        ok["scope"] == "session"
        and ok["source"] == "imported"
        and ok["confidence"] == pytest.approx(0.5)
    )
    assert ok["confirmation_state"] == "pending"
    # 搜索参数校验。
    assert_error(
        env.client.get(f"{BASE}/me/memories/search", headers=member), 422, "VALIDATION_ERROR"
    )
    assert_error(
        env.client.get(f"{BASE}/me/memories/search", params={"q": "   "}, headers=member),
        400,
        "EMPTY_QUERY",
    )
    assert_error(
        env.client.get(f"{BASE}/me/memories/search", params={"q": "x" * 101}, headers=member),
        422,
        "VALIDATION_ERROR",
    )
    assert_error(
        env.client.get(
            f"{BASE}/me/memories/search", params={"q": "合法", "limit": 0}, headers=member
        ),
        422,
        "VALIDATION_ERROR",
    )
    assert_error(
        env.client.get(
            f"{BASE}/me/memories/search", params={"q": "合法", "limit": 51}, headers=member
        ),
        422,
        "VALIDATION_ERROR",
    )
    # 非法枚举过滤值。
    assert_error(
        env.client.get(f"{BASE}/me/memories", params={"scope": "world"}, headers=member),
        422,
        "VALIDATION_ERROR",
    )
    assert_error(
        env.client.get(f"{BASE}/me/memories", params={"confirmation": "maybe"}, headers=member),
        422,
        "VALIDATION_ERROR",
    )
    assert_error(
        env.client.get(f"{BASE}/me/memories", params={"limit": 0}, headers=member),
        422,
        "VALIDATION_ERROR",
    )
    assert_error(
        env.client.get(f"{BASE}/me/memories", params={"limit": 201}, headers=member),
        422,
        "VALIDATION_ERROR",
    )
    # LIKE 通配符转义：查询字面 "%" / "_" 不匹配所有记录。
    percent = _add(env, member, "完成度 100% 的练习记录", type="learning_state", confirm=True)
    assert _ids(_search(env, member, "%")) == [str(percent["id"])]
    assert _search(env, member, "_") == []


def test_memory_list_filters_and_cursor_pagination(
    env: SimpleNamespace, member: dict[str, str]
) -> None:
    a = _add(env, member, "记忆甲：账号级事实", type="fact", confirm=True)
    b = _add(env, member, "记忆乙：会话级目标", type="goal", scope="session", confirm=True)
    c = _add(env, member, "记忆丙：账号级偏好", type="preference")
    # 首次 list 会懒加载 6 条项目种子；按 id 升序。
    everything = env.client.get(f"{BASE}/me/memories", headers=member).json()["items"]
    assert len(everything) == 9
    assert _ids(everything) == sorted(_ids(everything))

    # 过滤器。
    by_scope = env.client.get(
        f"{BASE}/me/memories", params={"scope": "account"}, headers=member
    ).json()["items"]
    assert {item["id"] for item in by_scope} == {a["id"], c["id"]}
    by_type = env.client.get(f"{BASE}/me/memories", params={"type": "goal"}, headers=member).json()[
        "items"
    ]
    assert _ids(by_type) == [b["id"]]
    by_pending = env.client.get(
        f"{BASE}/me/memories", params={"confirmation": "pending"}, headers=member
    ).json()["items"]
    assert _ids(by_pending) == [c["id"]]
    by_confirmed = env.client.get(
        f"{BASE}/me/memories", params={"confirmation": "confirmed"}, headers=member
    ).json()["items"]
    assert {item["id"] for item in by_confirmed} == {
        a["id"],
        b["id"],
        *[f"bm_00{i}" for i in range(1, 7)],
    }
    by_disabled = env.client.get(
        f"{BASE}/me/memories", params={"status": "disabled"}, headers=member
    ).json()["items"]
    assert by_disabled == []
    seeds_only = env.client.get(
        f"{BASE}/me/memories", params={"scope": "project"}, headers=member
    ).json()["items"]
    assert len(seeds_only) == 6 and all(item["readonly"] for item in seeds_only)

    # 游标分页：limit=2，遍历全部 9 条，不重不漏。
    collected: list[str] = []
    cursor: str | None = None
    pages = 0
    while True:
        params: dict[str, object] = {"limit": 2}
        if cursor is not None:
            params["cursor"] = cursor
        page = env.client.get(f"{BASE}/me/memories", params=params, headers=member).json()
        collected.extend(_ids(page["items"]))
        pages += 1
        cursor = page["next_cursor"]
        if cursor is None:
            break
        assert pages < 10
    assert pages == 5
    assert collected == _ids(everything)
    # 最后一页只剩 1 条时 next_cursor 为 None。
    last_page = env.client.get(
        f"{BASE}/me/memories", params={"limit": 2, "cursor": collected[-2]}, headers=member
    ).json()
    assert _ids(last_page["items"]) == [collected[-1]] and last_page["next_cursor"] is None
    # 过滤 + 分页组合。
    p1 = env.client.get(
        f"{BASE}/me/memories", params={"scope": "account", "limit": 1}, headers=member
    ).json()
    assert len(p1["items"]) == 1 and p1["next_cursor"] is not None
    p2 = env.client.get(
        f"{BASE}/me/memories",
        params={"scope": "account", "limit": 1, "cursor": p1["next_cursor"]},
        headers=member,
    ).json()
    assert len(p2["items"]) == 1 and p2["next_cursor"] is None
    assert {p1["items"][0]["id"], p2["items"][0]["id"]} == {a["id"], c["id"]}


# ---------------------------------------------------------------------------
# 内置 MemoryStore 统一接口（契约 2.3：add/search/update/delete/list/clear）
# ---------------------------------------------------------------------------


def test_sqlite_memory_store_class_interface(tmp_path: Path) -> None:
    conn = connect(tmp_path / "memory-store.db")
    try:
        apply_migrations(conn)
        store = SqliteMemoryStore(conn)
        assert store.backend == "builtin"
        created = store.add(
            "usr_a",
            {
                "content": "类接口记忆：先复习错题本",
                "type": "preference",
                "scope": "account",
                "source": "user",
                "confidence": 0.8,
                "expires_at": None,
                "confirm": False,
            },
        )
        memory_id = str(created["id"])
        assert created["confirmation_state"] == "pending"
        items, next_cursor, _total = store.list("usr_a", scope="account")
        assert [item["id"] for item in items] == [memory_id] and next_cursor is None
        assert store.search("usr_a", "错题本") == []
        # 确认后才可检索。
        assert store.confirm("usr_a", memory_id)["confirmation_state"] == "confirmed"
        assert [item["id"] for item in store.search("usr_a", "错题本")] == [memory_id]
        # 编辑同步索引。
        updated = store.update("usr_a", memory_id, {"content": "类接口记忆：先复习例题本"})
        assert updated["content"].endswith("例题本")
        assert store.search("usr_a", "错题本") == []
        assert [item["id"] for item in store.search("usr_a", "例题本")] == [memory_id]
        # 账号隔离与导出。
        assert store.get("usr_a", memory_id)["id"] == memory_id
        with pytest.raises(NotFoundError):
            store.get("usr_b", memory_id)
        assert store.search("usr_b", "例题本") == []
        assert [item["id"] for item in store.export("usr_a")] == [memory_id]
        assert store.export("usr_b") == []
        # 删除同步索引与确认行；clear 不触碰种子（此库无种子，仅验证清空本人）。
        store.delete("usr_a", memory_id)
        assert store.list("usr_a", scope="account") == ([], None, 0)
        assert (
            query_scalar(
                tmp_path / "memory-store.db",
                "SELECT COUNT(*) FROM memories_fts WHERE memories_fts MATCH ?",
                ('"例题本"',),
            )
            == 0
        )
        assert store.clear("usr_a") == 0
        second = store.add("usr_a", {"content": "待清空记忆", "type": "fact", "confirm": True})
        assert store.clear("usr_a") == 1
        assert (
            query_scalar(
                tmp_path / "memory-store.db",
                "SELECT COUNT(*) FROM memories WHERE id = ?",
                (second["id"],),
            )
            == 0
        )
    finally:
        conn.close()

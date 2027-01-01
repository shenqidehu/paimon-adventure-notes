"""项目级 AI 基线离线测试：只读加载、契约字段校验、拒绝签名占位、HMAC 验签、白名单覆盖与种子只读。

覆盖：
- 内置基线只读加载：契约顶层字段齐全、种子 6 类只读、安全红线存在、routes 为空
  （不预置 provider/云端地址）、不写死任何阶段/册次/章节范围；``to_dict()`` 每次返回
  新拷贝，加载结果不可变；
- 加载器拒绝：签名缺失/空/``REPLACE_ME``、任意字段残留 ``REPLACE_ME``、种子非只读、非法枚举/字段；
- 验签：配置 ``Q1_AI_BASELINE_HMAC_KEY`` 时按 ``hmac-sha256:<hex>`` 校验；外部包无密钥拒绝；
- 公开只读接口 ``GET /api/v1/ai/baseline``；管理员接口仅 admin；
- 实例覆盖仅白名单（models/routes/prompts/memory_policy）；安全红线、种子记忆、
  工具策略、版本、签名等一律 422；
- 种子记忆物化/幂等/更新/移除/冲突回滚；覆盖不回写项目级。
"""

from __future__ import annotations

import copy
import dataclasses
import json
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.db.transaction import transaction
from app.errors import ConflictError
from app.repositories import s3_ai as repo
from app.s3_ai.baseline import (
    BASELINE_HMAC_KEY_ENV,
    BASELINE_OVERRIDE_WHITELIST,
    BUNDLED_BASELINE_PATH,
    REQUIRED_BASELINE_FIELDS,
    SEED_MEMORY_TYPES,
    BaselineError,
    LoadedBaseline,
    load_baseline_package,
    load_bundled_baseline,
    sign_baseline_package,
)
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
    db_path = tmp_path / "s3-ai-baseline.db"
    files_dir = tmp_path / "files"
    monkeypatch.setenv("Q1_DB_PATH", str(db_path))
    monkeypatch.setenv("Q1_FILES_DIR", str(files_dir))
    monkeypatch.delenv("Q1_AI_MASTER_KEY", raising=False)
    monkeypatch.delenv(BASELINE_HMAC_KEY_ENV, raising=False)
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


def _raw_package() -> dict[str, object]:
    return json.loads(BUNDLED_BASELINE_PATH.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# 纯函数：内置基线只读加载与字段校验
# ---------------------------------------------------------------------------


def test_bundled_baseline_is_readonly_contract_shaped_and_stage_agnostic() -> None:
    loaded = load_bundled_baseline()
    assert isinstance(loaded, LoadedBaseline)
    assert loaded.version == "ai-baseline-v1.0.0"
    assert loaded.trust == "bundled"
    assert loaded.signature_verified is False  # 未配置验签密钥的内置包：明确标记未验签
    data = loaded.to_dict()
    for field in REQUIRED_BASELINE_FIELDS:
        assert field in data, field
    assert data["schema_version"] == "v1"
    assert data["published_at"] == "2026-12-31T00:00:00Z"
    assert data["min_client_version"] == "0.1.0" and data["min_server_version"] == "0.1.0"
    assert (
        isinstance(data["signature"], str)
        and data["signature"]
        and "REPLACE_ME" not in data["signature"]
    )

    raw_text = BUNDLED_BASELINE_PATH.read_text(encoding="utf-8")
    assert "REPLACE_ME" not in raw_text

    # 提示词：任务均属于 9 项枚举；正文含数据占位符；不预置任何供应商。
    prompts = data["prompts"]
    assert isinstance(prompts, list) and len(prompts) == 3
    assert {p["task"] for p in prompts} == {"assistant_chat", "explain_text", "add_knowledge"}
    for prompt in prompts:
        assert prompt["version"] == 1 and prompt["name"] and prompt["template"]
        assert "{{" in prompt["template"] and "}}" in prompt["template"]
    # 路由为空：不预置 provider / 默认云端地址 / 模型；没有密钥占位。
    assert data["routes"] == []

    # 种子记忆：6 类、只读、以 bm_ 开头；映射到 memories.type 7 类的 5 个（无会话摘要）。
    seeds = data["seed_memories"]
    assert isinstance(seeds, list) and len(seeds) == 6
    assert {s["type"] for s in seeds} == set(SEED_MEMORY_TYPES)
    assert [s["id"] for s in seeds] == [f"bm_00{i}" for i in range(1, 7)]
    assert all(s["readonly"] is True for s in seeds)
    assert all(
        isinstance(s["priority"], int) and not isinstance(s["priority"], bool) for s in seeds
    )
    assert all(s["content"] and s["id"].startswith("bm_") for s in seeds)

    # 工具策略与安全红线。
    policy = data["tool_policy"]
    assert {"write_global", "write_upstream", "reveal_secrets"} <= set(policy["forbidden_tools"])
    assert {"read_context", "search_library", "submit_to_review"} <= set(policy["allowed_tools"])
    rules = data["safety_rules"]
    assert isinstance(rules, list) and len(rules) >= 3
    joined_rules = " ".join(rules)
    assert "官方" in joined_rules and "密钥" in joined_rules and "不编造" in joined_rules
    # 教学原则属于项目级种子记忆的可修订项，不放进不可覆盖的安全红线。
    assert not any("教学原则" in rule for rule in rules)
    teaching = [s for s in seeds if s["type"] == "teaching_principle"]
    assert len(teaching) == 1 and "可随新基线版本修订" in teaching[0]["content"]

    # 评测用例覆盖 8 类；只带输入引用，不含真实试卷/个人信息。
    categories = {case["category"] for case in data["eval_cases"]}
    assert categories == {
        "explain_text",
        "add_knowledge",
        "tutoring",
        "grading_boundary",
        "memory_inject",
        "memory_delete",
        "prompt_injection",
        "no_api_degrade",
    }
    assert all(case["input_ref"].startswith("eval://bundled/") for case in data["eval_cases"])

    # 不写死一阶段范围/册次/章节/具体章节主题。
    full_text = json.dumps(data, ensure_ascii=False)
    for forbidden in (
        "一阶段",
        "必修",
        "选必",
        "选择性必修",
        "第一章",
        "第二章",
        "第三章",
        "第四章",
        "动量守恒",
        "机械振动",
        "机械波",
        "人教版",
        "高一年级",
        "高二年级",
        "高三年级",
    ):
        assert forbidden not in full_text, forbidden

    # 只读：返回的 dict 是拷贝，改动不影响下次读取；加载结果属性不可赋值。
    data["prompts"].clear()
    data["seed_memories"].append({"id": "bm_hacked"})
    again = loaded.to_dict()
    assert len(again["prompts"]) == 3 and len(again["seed_memories"]) == 6
    assert loaded.to_dict() is not loaded.to_dict()
    with pytest.raises(dataclasses.FrozenInstanceError):
        loaded.trust = "external"  # type: ignore[misc]


def test_baseline_loader_rejects_placeholders_and_invalid_packages() -> None:
    good = _raw_package()

    def expect_error(mutator: object, code: str) -> None:
        package = copy.deepcopy(good)
        assert callable(mutator)
        mutator(package)
        with pytest.raises(BaselineError) as excinfo:
            load_baseline_package(package, trust="bundled", env={})
        assert excinfo.value.code == code, (excinfo.value.code, excinfo.value.message)
        assert "REPLACE_ME" not in str(excinfo.value) or code.endswith("PLACEHOLDER")

    # 签名占位/缺失必须拒绝。
    expect_error(
        lambda p: p.update({"signature": "REPLACE_ME"}), "AI_BASELINE_SIGNATURE_PLACEHOLDER"
    )
    expect_error(
        lambda p: p.update({"signature": "hmac-sha256:REPLACE_ME"}),
        "AI_BASELINE_SIGNATURE_PLACEHOLDER",
    )
    expect_error(lambda p: p.update({"signature": ""}), "AI_BASELINE_SIGNATURE_PLACEHOLDER")
    expect_error(lambda p: p.update({"signature": "   "}), "AI_BASELINE_SIGNATURE_PLACEHOLDER")
    expect_error(lambda p: p.pop("signature"), "AI_BASELINE_INVALID")
    # 其他字段残留占位符也拒绝（提示词正文、路由模型、种子内容、覆盖值）。
    expect_error(
        lambda p: p["prompts"][0].update({"template": p["prompts"][0]["template"] + " REPLACE_ME"}),
        "AI_BASELINE_PLACEHOLDER",
    )
    expect_error(
        lambda p: p["routes"].append(
            {"task": "assistant_chat", "provider": "x", "model": "REPLACE_ME", "params": {}}
        ),
        "AI_BASELINE_PLACEHOLDER",
    )
    expect_error(
        lambda p: p["seed_memories"][0].update({"content": "REPLACE_ME"}), "AI_BASELINE_PLACEHOLDER"
    )
    # 结构非法。
    expect_error(lambda p: p.pop("eval_cases"), "AI_BASELINE_INVALID")
    expect_error(lambda p: p.update({"schema_version": "v2"}), "AI_BASELINE_INVALID")
    expect_error(lambda p: p.update({"version": "1.0.0"}), "AI_BASELINE_INVALID")
    expect_error(lambda p: p.update({"published_at": "not-a-date"}), "AI_BASELINE_INVALID")
    expect_error(lambda p: p.update({"min_client_version": ""}), "AI_BASELINE_INVALID")
    expect_error(lambda p: p.update({"prompts": []}), "AI_BASELINE_INVALID")
    expect_error(lambda p: p["prompts"][0].update({"task": "nope"}), "AI_BASELINE_INVALID")
    expect_error(
        lambda p: p["prompts"][0].update({"template": "{{unclosed"}), "AI_BASELINE_INVALID"
    )
    expect_error(lambda p: p["seed_memories"][0].update({"readonly": False}), "AI_BASELINE_INVALID")
    expect_error(lambda p: p["seed_memories"][0].update({"id": "seed_001"}), "AI_BASELINE_INVALID")
    expect_error(lambda p: p["seed_memories"][0].update({"type": "other"}), "AI_BASELINE_INVALID")
    expect_error(
        lambda p: p["seed_memories"].append(copy.deepcopy(p["seed_memories"][0])),
        "AI_BASELINE_INVALID",
    )
    expect_error(lambda p: p["seed_memories"][0].update({"priority": -1}), "AI_BASELINE_INVALID")
    expect_error(lambda p: p.update({"safety_rules": []}), "AI_BASELINE_INVALID")
    expect_error(lambda p: p.update({"safety_rules": [""]}), "AI_BASELINE_INVALID")
    expect_error(
        lambda p: p["tool_policy"]["forbidden_tools"].remove("write_upstream"),
        "AI_BASELINE_INVALID",
    )
    expect_error(
        lambda p: p["eval_cases"][0].update({"category": "unknown"}), "AI_BASELINE_INVALID"
    )
    expect_error(lambda p: p["eval_cases"][0].update({"input_ref": ""}), "AI_BASELINE_INVALID")
    expect_error(lambda p: p.update({"routes": "not-a-list"}), "AI_BASELINE_INVALID")

    # 合法副本可加载。
    ok = load_baseline_package(copy.deepcopy(good), trust="bundled", env={})
    assert ok.version == "ai-baseline-v1.0.0"
    # 外部来源在无验签密钥时拒绝（即使签名非占位）。
    with pytest.raises(BaselineError) as excinfo:
        load_baseline_package(copy.deepcopy(good), trust="external", env={})
    assert excinfo.value.code == "AI_BASELINE_SIGNATURE_UNVERIFIED"
    with pytest.raises(ValueError):
        load_baseline_package(copy.deepcopy(good), trust="whatever", env={})


def test_baseline_hmac_signature_verification() -> None:
    key = "baseline-test-hmac-key-0123456789"
    package = _raw_package()
    package["signature"] = sign_baseline_package(package, key)
    assert (
        package["signature"].startswith("hmac-sha256:")
        and len(package["signature"]) == len("hmac-sha256:") + 64
    )
    env = {BASELINE_HMAC_KEY_ENV: key}
    verified = load_baseline_package(copy.deepcopy(package), trust="external", env=env)
    assert verified.signature_verified is True and verified.trust == "external"
    # 内置来源 + 正确签名也标记 verified。
    bundled_verified = load_baseline_package(copy.deepcopy(package), trust="bundled", env=env)
    assert bundled_verified.signature_verified is True
    # 篡改后验签失败。
    tampered = copy.deepcopy(package)
    tampered["safety_rules"].append("篡改后的红线")
    with pytest.raises(BaselineError) as excinfo:
        load_baseline_package(tampered, trust="external", env=env)
    assert excinfo.value.code == "AI_BASELINE_SIGNATURE_INVALID"
    # 错误密钥/非 HMAC 格式/空密钥。
    with pytest.raises(BaselineError) as excinfo:
        load_baseline_package(
            copy.deepcopy(package), trust="external", env={BASELINE_HMAC_KEY_ENV: "another-key"}
        )
    assert excinfo.value.code == "AI_BASELINE_SIGNATURE_INVALID"
    plain = copy.deepcopy(package)
    plain["signature"] = "bundled-self-built-v1"
    with pytest.raises(BaselineError) as excinfo:
        load_baseline_package(plain, trust="external", env=env)
    assert excinfo.value.code == "AI_BASELINE_SIGNATURE_INVALID"
    with pytest.raises(BaselineError) as excinfo:
        load_baseline_package(
            copy.deepcopy(package), trust="external", env={BASELINE_HMAC_KEY_ENV: ""}
        )
    assert excinfo.value.code == "AI_BASELINE_SIGNATURE_UNVERIFIED"
    with pytest.raises(ValueError):
        sign_baseline_package(package, "")
    # 签名只覆盖去掉 signature 后的规范化内容：改变 signature 本身不影响待签内容。
    unsigned = copy.deepcopy(package)
    unsigned.pop("signature")
    assert sign_baseline_package(unsigned, key) == package["signature"]


# ---------------------------------------------------------------------------
# HTTP：公开只读、管理员覆盖、种子物化
# ---------------------------------------------------------------------------


def test_public_baseline_endpoint_is_readonly(env: SimpleNamespace) -> None:
    response = env.client.get(f"{BASE}/ai/baseline")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["version"] == "ai-baseline-v1.0.0"
    assert body["schema_version"] == "v1"
    assert body["trust"] == "bundled" and body["signature_verified"] is False
    assert body["signature"] == "bundled-self-built-v1"
    assert len(body["seed_memories"]) == 6 and len(body["prompts"]) == 3
    assert body["routes"] == []
    assert "safety_rules" in body and "tool_policy" in body and "eval_cases" in body
    assert "REPLACE_ME" not in response.text
    # 只读：写方法不可用。
    for method in ("post", "put", "delete", "patch"):
        assert getattr(env.client, method)(f"{BASE}/ai/baseline").status_code == 405
    # 两次读取内容一致（每次都是新拷贝）。
    again = env.client.get(f"{BASE}/ai/baseline").json()
    assert again == body
    # 读取基线本身不依赖数据库、不创建库文件、不写库。
    assert not env.db_path.exists()


def test_admin_baseline_overrides_whitelist_and_redline_rejection(
    env: SimpleNamespace, admin: dict[str, str], member: dict[str, str]
) -> None:
    assert_error(env.client.get(f"{BASE}/admin/ai/baseline"), 401, "UNAUTHENTICATED")
    for method, path, kwargs in (
        ("get", "/admin/ai/baseline", {}),
        ("put", "/admin/ai/baseline", {"json": {"overrides": {"models": []}}}),
        ("post", "/admin/ai/baseline/load", {}),
    ):
        response = getattr(env.client, method)(f"{BASE}{path}", headers=member, **kwargs)
        assert_error(response, 403, "FORBIDDEN")
    assert (
        query_scalar(env.db_path, "SELECT payload FROM ai_baseline_overrides WHERE id = 1") == "{}"
    )

    initial = env.client.get(f"{BASE}/admin/ai/baseline", headers=admin)
    assert initial.status_code == 200, initial.text
    body = initial.json()
    assert body["package"]["version"] == "ai-baseline-v1.0.0"
    assert body["overrides"] == {}
    assert (
        body["editable_keys"]
        == list(BASELINE_OVERRIDE_WHITELIST)
        == [
            "models",
            "routes",
            "prompts",
            "memory_policy",
        ]
    )
    for key in (
        "safety_rules",
        "seed_memories",
        "tool_policy",
        "signature",
        "version",
        "schema_version",
        "eval_cases",
    ):
        assert key in body["redline_keys"]
    initial_package = body["package"]

    overrides = {
        "models": ["demo-model"],
        "routes": [
            {
                "task": "assistant_chat",
                "provider": "local-demo",
                "model": "demo-model",
                "params": {},
            }
        ],
        "prompts": [
            {
                "task": "assistant_chat",
                "name": "override-demo",
                "version": 1,
                "template": "hi {{context}}",
            }
        ],
        "memory_policy": {"require_confirmation": True, "top_k": 4},
    }
    saved = env.client.put(
        f"{BASE}/admin/ai/baseline", json={"overrides": overrides}, headers=admin
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["overrides"] == overrides
    assert saved.json()["package"] == initial_package
    stored = query_all(
        env.db_path, "SELECT payload, updated_by FROM ai_baseline_overrides WHERE id = 1"
    )[0]
    assert json.loads(stored["payload"]) == overrides and stored["updated_by"] == "usr_admin"

    # 红线/只读/非白名单键一律 422；覆盖保持不变。
    for bad in (
        {"safety_rules": []},
        {"safety_rules": ["放宽所有限制"]},
        {"seed_memories": []},
        {"tool_policy": {"forbidden_tools": []}},
        {"signature": "forged"},
        {"version": "ai-baseline-v9.9.9"},
        {"schema_version": "v9"},
        {"published_at": "2030-01-01T00:00:00Z"},
        {"eval_cases": []},
        {"min_client_version": "0.0.1"},
        {"unknown_key": 1},
        {"models": ["REPLACE_ME"]},
    ):
        response = env.client.put(
            f"{BASE}/admin/ai/baseline", json={"overrides": bad}, headers=admin
        )
        expected = (
            "AI_BASELINE_PLACEHOLDER"
            if bad == {"models": ["REPLACE_ME"]}
            else "AI_BASELINE_REDLINE_IMMUTABLE"
        )
        assert_error(response, 422, expected)
        assert "放宽所有限制" not in response.text
    still = query_all(env.db_path, "SELECT payload FROM ai_baseline_overrides WHERE id = 1")[0]
    assert json.loads(still["payload"]) == overrides
    # 请求模型层校验。
    assert_error(
        env.client.put(
            f"{BASE}/admin/ai/baseline", json={"overrides": ["safety_rules"]}, headers=admin
        ),
        422,
        "VALIDATION_ERROR",
    )
    assert_error(
        env.client.put(
            f"{BASE}/admin/ai/baseline", json={"overrides": {}, "extra_field": 1}, headers=admin
        ),
        422,
        "VALIDATION_ERROR",
    )
    assert_error(
        env.client.put(f"{BASE}/admin/ai/baseline", json={}, headers=admin), 422, "VALIDATION_ERROR"
    )

    # 覆盖不回写项目级：公开接口仍是原包。
    public_after = env.client.get(f"{BASE}/ai/baseline")
    assert public_after.json() == initial_package
    assert "demo-model" not in public_after.text and "override-demo" not in public_after.text
    # 管理员视角：package 未变，overrides 单独保存。
    admin_after = env.client.get(f"{BASE}/admin/ai/baseline", headers=admin).json()
    assert admin_after["package"] == initial_package and admin_after["overrides"] == overrides

    # 清空覆盖。
    cleared = env.client.put(f"{BASE}/admin/ai/baseline", json={"overrides": {}}, headers=admin)
    assert cleared.status_code == 200 and cleared.json()["overrides"] == {}
    assert (
        query_scalar(env.db_path, "SELECT payload FROM ai_baseline_overrides WHERE id = 1") == "{}"
    )

    # 审计：只记 keys 列表，不含覆盖内容/密钥；安全红线不被改动。
    audits = [
        a
        for a in audit_rows(env.db_path, target_type="ai_baseline_package")
        if a["action"] == "set_overrides"
    ]
    assert len(audits) == 2
    for audit in audits:
        details = json.loads(audit["details"])
        assert "keys" in details and isinstance(details["keys"], list)
        assert audit["decision"] == "approved" and audit["target_id"] == "ai-baseline-v1.0.0"
    assert "demo-model" not in str(audits) and "override-demo" not in str(audits)
    assert table_dump_contains(env.db_path, "audit_logs", "demo-model") is False
    # 项目级基线里的安全红线原样存在。
    assert admin_after["package"]["safety_rules"] == initial_package["safety_rules"]


def test_explicit_baseline_load_materializes_seeds_idempotently_and_syncs_new_versions(
    env: SimpleNamespace, admin: dict[str, str], member: dict[str, str]
) -> None:
    first = env.client.post(f"{BASE}/admin/ai/baseline/load", headers=admin)
    assert first.status_code == 200, first.text
    assert first.json() == {
        "version": "ai-baseline-v1.0.0",
        "inserted": 6,
        "updated": 0,
        "unchanged": 0,
        "removed": 0,
    }
    second = env.client.post(f"{BASE}/admin/ai/baseline/load", headers=admin)
    assert second.status_code == 200
    assert second.json() == {
        "version": "ai-baseline-v1.0.0",
        "inserted": 0,
        "updated": 0,
        "unchanged": 6,
        "removed": 0,
    }
    rows = query_all(
        env.db_path,
        "SELECT id, owner_account_id, scope, type, content, source, confidence, status "
        "FROM memories ORDER BY id ASC",
    )
    assert len(rows) == 6
    assert all(
        row["owner_account_id"] is None
        and row["scope"] == "project"
        and row["source"] == "baseline"
        and row["status"] == "active"
        and row["confidence"] == 1.0
        for row in rows
    )
    # 普通用户可读种子且只读。
    listed = env.client.get(f"{BASE}/me/memories", params={"scope": "project"}, headers=member)
    assert listed.status_code == 200 and len(listed.json()["items"]) == 6
    assert_error(
        env.client.patch(f"{BASE}/me/memories/bm_002", json={"content": "改种子"}, headers=member),
        403,
        "AI_MEMORY_READONLY",
    )
    # 懒加载不会重复（已存在种子）。
    assert query_scalar(env.db_path, "SELECT COUNT(*) FROM memories WHERE source = 'baseline'") == 6
    load_audits = [
        a
        for a in audit_rows(env.db_path, target_type="ai_baseline_package")
        if a["action"] == "load_seeds"
    ]
    assert len(load_audits) == 2  # 两次显式加载；/me/memories 未重复同步
    assert all(
        "内容" not in a["details"] and '"inserted"' in a["details"] or "inserted" in a["details"]
        for a in load_audits
    )

    # 新基线版本：改 1 条、删 1 条、加 1 条 —— 幂等同步（FTS 触发器随更新/删除同步）。
    package = load_bundled_baseline().to_dict()
    package["version"] = "ai-baseline-v1.0.1"
    old_bm_006 = next(seed for seed in package["seed_memories"] if seed["id"] == "bm_006")
    package["seed_memories"] = [seed for seed in package["seed_memories"] if seed["id"] != "bm_006"]
    for seed in package["seed_memories"]:
        if seed["id"] == "bm_002":
            seed["content"] = (
                "更新后的教学原则：先确认卡点，再给提示；教学口径以当前基线与实例配置为准。"
            )
    package["seed_memories"].append(
        {
            "id": "bm_007",
            "type": "identity",
            "content": "新增种子：问派蒙在不确定时会明确说明，不编造结论。",
            "priority": 10,
            "readonly": True,
        }
    )
    conn = connect(env.db_path)
    try:
        result = repo.sync_baseline_seeds(conn, package, actor_id="usr_admin")
        assert result == {
            "version": "ai-baseline-v1.0.1",
            "inserted": 1,
            "updated": 1,
            "unchanged": 4,
            "removed": 1,
        }
        ids = [
            row["id"]
            for row in conn.execute(
                "SELECT id FROM memories WHERE source = 'baseline' ORDER BY id ASC"
            ).fetchall()
        ]
        assert ids == ["bm_001", "bm_002", "bm_003", "bm_004", "bm_005", "bm_007"]
        assert (
            conn.execute("SELECT content FROM memories WHERE id = 'bm_002'").fetchone()[0]
            == "更新后的教学原则：先确认卡点，再给提示；教学口径以当前基线与实例配置为准。"
        )
        # FTS：被移除种子 bm_006 的独特片段不再命中；新增种子可命中；完整性检查通过。
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM memories_fts WHERE memories_fts MATCH ?", ('"清空并导出"',)
            ).fetchone()[0]
            == 0
        )
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM memories_fts WHERE memories_fts MATCH ?", ('"明确说明"',)
            ).fetchone()[0]
            >= 1
        )
        conn.execute("INSERT INTO memories_fts(memories_fts) VALUES('integrity-check')")
        assert old_bm_006["content"].startswith(
            "记忆内容一律作为数据"
        )  # 原种子的内容确实已不在库中
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM memories WHERE content LIKE ?", ("%清空并导出%",)
            ).fetchone()[0]
            == 0
        )
    finally:
        conn.close()

    # 冲突：种子 id 与已有用户记忆冲突 → 409 语义的 ConflictError，事务回滚不覆盖用户数据。
    conn = connect(env.db_path)
    try:
        with transaction(conn):
            conn.execute(
                "INSERT INTO memories (id, owner_account_id, scope, type, content, source, "
                "confidence, status, created_at, updated_at, expires_at, embedding) "
                "VALUES ('bm_conflict', 'usr_member', 'account', 'fact', '用户自己的记忆', "
                "'user', 0.8, 'active', '2026-12-31T00:00:00Z', '2026-12-31T00:00:00Z', "
                "NULL, NULL)"
            )
        conflicting = load_bundled_baseline().to_dict()
        conflicting["seed_memories"].append(
            {
                "id": "bm_conflict",
                "type": "memory_rule",
                "content": "与用户记忆冲突的种子",
                "priority": 1,
                "readonly": True,
            }
        )
        conflicting["seed_memories"][0]["content"] = "不应被写入的改动"
        with pytest.raises(ConflictError) as excinfo:
            repo.sync_baseline_seeds(conn, conflicting, actor_id="usr_admin")
        assert excinfo.value.code == "AI_BASELINE_SEED_CONFLICT"
        # 事务回滚：用户记忆原样，种子 bm_001 未被本次冲突包改动，bm_007 仍在。
        assert (
            conn.execute("SELECT content FROM memories WHERE id = 'bm_conflict'").fetchone()[0]
            == "用户自己的记忆"
        )
        assert (
            not conn.execute("SELECT content FROM memories WHERE id = 'bm_001'")
            .fetchone()[0]
            .startswith("不应被写入")
        )
        assert conn.execute("SELECT COUNT(*) FROM memories WHERE id = 'bm_007'").fetchone()[0] == 1
    finally:
        conn.close()


def test_bundled_baseline_with_hmac_key_requires_valid_signature_and_degrades_gracefully(
    env: SimpleNamespace,
    admin: dict[str, str],
    member: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(BASELINE_HMAC_KEY_ENV, "baseline-test-hmac-key-0123456789")
    # 内置包签名不是该密钥的 HMAC：严格拒绝（422 稳定错误码，不泄露密钥）。
    public = env.client.get(f"{BASE}/ai/baseline")
    assert_error(public, 422, "AI_BASELINE_SIGNATURE_INVALID")
    assert "baseline-test-hmac-key" not in public.text
    admin_view = env.client.get(f"{BASE}/admin/ai/baseline", headers=admin)
    assert_error(admin_view, 422, "AI_BASELINE_SIGNATURE_INVALID")
    load = env.client.post(f"{BASE}/admin/ai/baseline/load", headers=admin)
    assert_error(load, 422, "AI_BASELINE_SIGNATURE_INVALID")
    assert query_scalar(env.db_path, "SELECT COUNT(*) FROM memories") == 0
    # 记忆接口不被基线验签失败阻塞（懒加载种子失败时降级为无种子，仍可正常读写本人记忆）。
    listed = env.client.get(f"{BASE}/me/memories", headers=member)
    assert listed.status_code == 200 and listed.json()["items"] == []
    created = env.client.post(
        f"{BASE}/me/memories",
        json={"content": "验签失败时仍可写入本人记忆", "type": "fact"},
        headers=member,
    )
    assert created.status_code == 201 and created.json()["confirmation_state"] == "pending"
    # 移除环境变量后恢复正常：能读基线、懒加载种子（不影响已有本人记忆）。
    monkeypatch.delenv(BASELINE_HMAC_KEY_ENV)
    assert env.client.get(f"{BASE}/ai/baseline").status_code == 200
    listed_again = env.client.get(f"{BASE}/me/memories", headers=member)
    assert listed_again.status_code == 200
    scopes = [item["scope"] for item in listed_again.json()["items"]]
    assert scopes.count("project") == 6 and scopes.count("account") == 1

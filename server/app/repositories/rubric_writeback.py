"""评分细则（rubric）审核通过后回写题目内联 ``questions.rubric``。

规则
----
- 触发：把关台对 ``rubric`` 目标 ``decide`` 且决定为 ``approved`` 或
  ``approved_with_changes`` 时，在 :func:`app.repositories.reviews.apply_transition` 的
  同一 ``BEGIN IMMEDIATE`` 事务内调用 :func:`sync_inline_rubric`（本模块**不**自行开启
  事务，必须由调用方在事务内调用）。
- 目标题目：``rubrics.question_id`` 绑定的题目 + 所有内联 ``rubric.rubric_id`` 已指向该
  rubric 的题目（去重）。
- 写入内容：``{"rubric_id": rubric_id, "total_points": total_points,
  "scoring_points": scoring_points}``，与 ``tools/content_pack`` 的 ``question_links``
  口径一致；不覆盖题目的其他字段（题干/答案/选项/标签等），``content_hash`` 只由
  subject/question_form/stem/options/answer 计算，不受影响。
- 幂等：内联 rubric 已与目标内容一致时不更新、不递增 ``version``、不写审计。
- 每次实际更新：``questions.version = version + 1``、刷新 ``updated_at``，并写一条
  ``audit_logs``（``target_type="question"``、``action="link_content"``、
  ``submitted_by=`` 审核人 ID、``details`` 含 ``rubric_id``/``source``/``review_decision``/
  ``from_version``）。
- 驳回（``rejected``）与下架/撤回/提交等动作不触发回写。
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

#: 通过类决定（触发回写的审核结果）。
APPROVED_DECISIONS: frozenset[str] = frozenset({"approved", "approved_with_changes"})


def _json_load(raw: object, default: Any) -> Any:
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except ValueError:
            return default
    return raw if raw is not None else default


def _canonical(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def sync_inline_rubric(
    conn: sqlite3.Connection,
    rubric_id: str,
    *,
    actor_id: str,
    now: str,
    decision: str | None = None,
) -> list[str]:
    """把已通过的 rubric 内容回写到引用它的题目内联 ``rubric``（调用方事务内）。

    返回实际被更新的题目 ID 列表（按 ID 升序）；无 rubric、无目标题或已是目标内容时
    返回空列表。不修改 rubric 本身，也不修改题目的任何其他列。
    """
    if not conn.in_transaction:
        raise RuntimeError("sync_inline_rubric must be called inside a transaction")
    row = conn.execute(
        "SELECT id, question_id, scoring_points, total_points FROM rubrics WHERE id = ?",
        (rubric_id,),
    ).fetchone()
    if row is None:
        return []
    scoring_points = _json_load(row["scoring_points"], [])
    total_points = row["total_points"]
    payload: dict[str, object] = {
        "rubric_id": rubric_id,
        "total_points": total_points,
        "scoring_points": scoring_points,
    }
    payload_canonical = _canonical(payload)

    target_ids: set[str] = set()
    bound_question = row["question_id"]
    if isinstance(bound_question, str) and bound_question:
        target_ids.add(bound_question)
    referenced = conn.execute(
        "SELECT id FROM questions WHERE json_extract(rubric, '$.rubric_id') = ?",
        (rubric_id,),
    ).fetchall()
    for item in referenced:
        target_ids.add(str(item["id"]))

    updated_ids: list[str] = []
    for question_id in sorted(target_ids):
        question = conn.execute(
            "SELECT id, rubric, version FROM questions WHERE id = ?", (question_id,)
        ).fetchone()
        if question is None:
            continue
        current = _json_load(question["rubric"], {})
        if isinstance(current, dict) and _canonical(current) == payload_canonical:
            continue
        old_version = int(question["version"])
        new_version = old_version + 1
        cursor = conn.execute(
            "UPDATE questions SET rubric = ?, version = ?, updated_at = ? "
            "WHERE id = ? AND version = ?",
            (
                json.dumps(payload, ensure_ascii=False, allow_nan=False),
                new_version,
                now,
                question_id,
                old_version,
            ),
        )
        if cursor.rowcount != 1:  # pragma: no cover - 同一写事务内已读最新行
            raise RuntimeError("评分细则回写题目失败")
        conn.execute(
            "INSERT INTO audit_logs (id, target_type, target_id, action, submitted_by, "
            "reviewed_by, decision, comment, details, target_version, created_at) "
            "VALUES (?, 'question', ?, 'link_content', ?, NULL, 'not_applicable', NULL, ?, ?, ?)",
            (
                f"al_{uuid.uuid4().hex}",
                question_id,
                actor_id,
                json.dumps(
                    {
                        "rubric_id": rubric_id,
                        "source": "review_decision",
                        "review_decision": decision,
                        "from_version": old_version,
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                ),
                new_version,
                now,
            ),
        )
        updated_ids.append(question_id)
    return updated_ids


__all__ = ["APPROVED_DECISIONS", "sync_inline_rubric"]

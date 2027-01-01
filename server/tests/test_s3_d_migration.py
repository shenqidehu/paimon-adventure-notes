"""S3-D 迁移 0009_s3_d 离线测试：建表/索引/约束/级联、up-down-up 往返与注册表。

全部数据库为 pytest ``tmp_path`` 下的独立 SQLite 文件或内存库；不读写真实
``server/data``、``corpus/``。直插行仅用于验证表约束与级联（自建占位数据）。
"""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

import pytest

from app.db import apply_migrations, connect, load_migrations, rollback_last
from app.db.migrations import MIGRATIONS_DIR

_NOW = "2026-12-31T00:00:00.000+00:00"
_S3D_TABLES: frozenset[str] = frozenset(
    {
        "echo_items",
        "echo_events",
        "practice_sessions",
        "practice_answers",
        "grading_sessions",
        "grading_points",
        "selection_sheets",
        "selection_sheet_items",
        "new_question_types",
    }
)
_S3D_INDEXES: frozenset[str] = frozenset(
    {
        "uq_echo_items_active",
        "idx_echo_items_user_status",
        "idx_echo_items_user_stage",
        "idx_echo_events_item",
        "idx_echo_events_user",
        "idx_practice_sessions_user",
        "idx_practice_answers_session",
        "idx_grading_sessions_user",
        "idx_grading_sessions_question",
        "idx_grading_points_session",
        "idx_selection_sheets_user",
        "idx_selection_sheet_items_order",
        "idx_new_question_types_status",
        "idx_new_question_types_chapter",
    }
)


def _tables(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {str(row["name"]) for row in rows}


def _indexes(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'index'").fetchall()
    return {str(row["name"]) for row in rows}


def _migrate(conn: sqlite3.Connection) -> list[int]:
    return apply_migrations(conn)


def _insert_user(conn: sqlite3.Connection, user_id: str = "usr_mig_1") -> None:
    conn.execute(
        "INSERT INTO users (id, username, password_hash, role, display_name, created_at, "
        "updated_at) VALUES (?, ?, 'x', 'member', NULL, ?, ?)",
        (user_id, f"name_{user_id}", _NOW, _NOW),
    )


def _insert_question(conn: sqlite3.Connection, question_id: str = "q_mig_1") -> None:
    digest = hashlib.sha256(question_id.encode("utf-8")).hexdigest()
    conn.execute(
        "INSERT INTO questions (id, subject, question_form, stem, options, answer, analysis, "
        "rubric, knowledge_points, question_types, thinking_methods, literacies, difficulty, "
        "sources, variation, ai_info, status, ownership, owner_account_id, content_hash, "
        "original_image_refs, version, created_at, updated_at) VALUES (?, 'physics', 'choice', "
        '\'{"text":"t","latex":[],"figure_refs":[]}\', \'[]\', \'A\', '
        '\'{"steps":[],"note":null}\', '
        "'{\"rubric_id\":null,\"total_points\":null,\"scoring_points\":[]}', '[]', '[]', '[]', "
        "'[]', 'basic', '[]', NULL, '{}', 'approved', 'local', NULL, ?, '[]', 1, ?, ?)",
        (question_id, digest, _NOW, _NOW),
    )


def _insert_echo(
    conn: sqlite3.Connection,
    item_id: str,
    *,
    user_id: str = "usr_mig_1",
    question_id: str = "q_mig_1",
    stage: int = 1,
    status: str = "pending",
    source: str = "manual",
) -> None:
    conn.execute(
        "INSERT INTO echo_items (id, user_id, question_id, source, stage, status, reason, "
        "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, NULL, ?, ?)",
        (item_id, user_id, question_id, source, stage, status, _NOW, _NOW),
    )


def test_migration_registry_has_0009_pair() -> None:
    """迁移注册表包含 0009_s3_d 成对 up/down；编号 0005 未被占用（沿用现状）。"""
    migrations = load_migrations(MIGRATIONS_DIR)
    versions = [item.version for item in migrations]
    assert versions[:8] == [1, 2, 3, 4, 6, 7, 8, 9]
    assert 10 in versions  # 0010_review_new_question_type（新题型接入把关台）
    nine = next(item for item in migrations if item.version == 9)
    assert nine.name == "0009_s3_d"
    assert "CREATE TABLE echo_items" in nine.up_sql
    assert "CREATE TABLE new_question_types" in nine.up_sql
    assert "DROP TABLE IF EXISTS echo_items" in nine.down_sql
    for label in ("BEGIN", "COMMIT", "ROLLBACK"):
        assert label not in nine.up_sql.upper().split("CREATE")[0]
    # 成对文件真实存在。
    assert (MIGRATIONS_DIR / "0009_s3_d.up.sql").is_file()
    assert (MIGRATIONS_DIR / "0009_s3_d.down.sql").is_file()


def test_migration_up_down_up_roundtrip(tmp_path: Path) -> None:
    """up 建 9 张表与 14 个索引；down 回滚 0009 全部表；再 up 恢复；重复 apply 幂等。"""
    conn = connect(tmp_path / "s3d-migration.db")
    try:
        applied = _migrate(conn)
        assert applied[:8] == [1, 2, 3, 4, 6, 7, 8, 9]
        assert 10 in applied
        tables = _tables(conn)
        assert _S3D_TABLES <= tables
        # 既有表未被破坏。
        assert {"users", "questions", "rubrics", "assets", "notes", "print_jobs"} <= tables
        indexes = _indexes(conn)
        assert _S3D_INDEXES <= indexes
        record = conn.execute(
            "SELECT version, name FROM schema_migrations WHERE version = 9"
        ).fetchone()
        assert record["name"] == "0009_s3_d"
        # 幂等：第二次 apply 无新迁移。
        assert _migrate(conn) == []

        # 先回滚最新的 0010（audit_logs 重建），再回滚 0009：9 张表全部消失，0008 及之前保留。
        assert rollback_last(conn) == 10
        assert rollback_last(conn) == 9
        tables = _tables(conn)
        assert not (_S3D_TABLES & tables)
        assert {"users", "questions", "rubrics", "assets", "notes", "print_jobs"} <= tables
        indexes = _indexes(conn)
        assert not (_S3D_INDEXES & indexes)
        assert conn.execute("SELECT 1 FROM schema_migrations WHERE version = 9").fetchone() is None

        # 再 up：应用 9、10，表恢复。
        assert _migrate(conn) == [9, 10]
        assert _S3D_TABLES <= _tables(conn)
        # 继续回滚到 8 再 up 回来。
        assert rollback_last(conn) == 10
        assert rollback_last(conn) == 9
        assert rollback_last(conn) == 8
        assert "print_jobs" not in _tables(conn)
        assert _migrate(conn) == [8, 9, 10]
        assert _S3D_TABLES <= _tables(conn)
    finally:
        conn.close()


def test_echo_partial_unique_index_and_checks() -> None:
    """回响：同账号同题至多一条 active（部分唯一索引）；dropped 不占位；stage/status CHECK。"""
    conn = connect(":memory:")
    _migrate(conn)
    _insert_user(conn)
    _insert_question(conn)

    _insert_echo(conn, "ei_1")
    with pytest.raises(sqlite3.IntegrityError):
        _insert_echo(conn, "ei_2")  # 同 user+question 第二条 active → 唯一索引冲突
    # 另一账号同题允许。
    _insert_user(conn, "usr_mig_2")
    _insert_echo(conn, "ei_other", user_id="usr_mig_2")
    # 另一题同账号允许。
    _insert_question(conn, "q_mig_2")
    _insert_echo(conn, "ei_q2", question_id="q_mig_2")

    # 把 ei_1 置 dropped 后可再建一条 active；两条 dropped 也允许。
    conn.execute("UPDATE echo_items SET status = 'dropped' WHERE id = 'ei_1'")
    _insert_echo(conn, "ei_2")
    conn.execute("UPDATE echo_items SET status = 'dropped' WHERE id = 'ei_2'")
    _insert_echo(conn, "ei_3", status="dropped")
    rows = conn.execute(
        "SELECT COUNT(*) AS n FROM echo_items "
        "WHERE user_id = 'usr_mig_1' AND question_id = 'q_mig_1'"
    ).fetchone()
    assert rows["n"] == 3

    # CHECK：stage 1..4；status/source 枚举。
    for bad_stage in (0, 5):
        with pytest.raises(sqlite3.IntegrityError):
            _insert_echo(conn, f"ei_bad_stage_{bad_stage}", question_id="q_mig_2", stage=bad_stage)
    with pytest.raises(sqlite3.IntegrityError):
        _insert_echo(conn, "ei_bad_status", question_id="q_mig_2", status="bogus")
    with pytest.raises(sqlite3.IntegrityError):
        _insert_echo(conn, "ei_bad_source", question_id="q_mig_2", source="bogus")
    # 外键：题目不存在 → IntegrityError。
    with pytest.raises(sqlite3.IntegrityError):
        _insert_echo(conn, "ei_bad_q", question_id="q_missing", status="dropped")
    # 级联：删回响条目 → echo_events 级联。
    conn.execute(
        "INSERT INTO echo_events (id, item_id, user_id, event_type, created_at) "
        "VALUES ('ee_1', 'ei_2', 'usr_mig_1', 'created', ?)",
        (_NOW,),
    )
    conn.execute("DELETE FROM echo_items WHERE id = 'ei_2'")
    assert conn.execute("SELECT COUNT(*) AS n FROM echo_events").fetchone()["n"] == 0
    # 删账号 → 该账号回响条目级联删除。
    conn.execute("DELETE FROM users WHERE id = 'usr_mig_2'")
    assert (
        conn.execute("SELECT COUNT(*) AS n FROM echo_items WHERE user_id = 'usr_mig_2'").fetchone()[
            "n"
        ]
        == 0
    )
    conn.close()


def _insert_practice_session(
    conn: sqlite3.Connection,
    session_id: str,
    *,
    mode: str = "warmup",
    status: str = "active",
    question_ids: str = '["q_mig_1"]',
) -> None:
    conn.execute(
        "INSERT INTO practice_sessions (id, user_id, mode, title, question_ids, status, "
        "created_at, finished_at) VALUES (?, 'usr_mig_1', ?, '热身小练', ?, ?, ?, NULL)",
        (session_id, mode, question_ids, status, _NOW),
    )


def test_practice_tables_constraints_and_cascade() -> None:
    """练习：mode/status CHECK；question_ids 必须 JSON 数组；作答唯一约束与外键级联。"""
    conn = connect(":memory:")
    _migrate(conn)
    _insert_user(conn)
    _insert_question(conn)
    _insert_practice_session(conn, "ps_1")
    conn.execute(
        "INSERT INTO practice_answers (id, session_id, question_id, answer_json, is_correct, "
        "submitted_at, order_index) VALUES ('pa_1', 'ps_1', 'q_mig_1', ?, 1, ?, 1)",
        ('{"value":"A"}', _NOW),
    )
    # 同会话同题唯一。
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO practice_answers (id, session_id, question_id, answer_json, is_correct, "
            "submitted_at, order_index) VALUES ('pa_2', 'ps_1', 'q_mig_1', 'null', NULL, ?, 2)",
            (_NOW,),
        )
    # answer_json 必须是合法 JSON；is_correct 只能是 0/1/NULL。
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO practice_answers (id, session_id, question_id, answer_json, is_correct, "
            "submitted_at, order_index) VALUES ('pa_bad_json', 'ps_1', 'q_mig_1', 'not-json', "
            "0, ?, 2)",
            (_NOW,),
        )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO practice_answers (id, session_id, question_id, answer_json, is_correct, "
            "submitted_at, order_index) VALUES ('pa_bad_flag', 'ps_1', 'q_mig_1', 'null', "
            "2, ?, 2)",
            (_NOW,),
        )
    # question_ids 必须是 JSON 数组（对象拒绝）。
    with pytest.raises(sqlite3.IntegrityError):
        _insert_practice_session(conn, "ps_bad_json", question_ids="{}")
    # mode/status 枚举。
    with pytest.raises(sqlite3.IntegrityError):
        _insert_practice_session(conn, "ps_bad_mode", mode="bogus")
    with pytest.raises(sqlite3.IntegrityError):
        _insert_practice_session(conn, "ps_bad_status", status="bogus")
    # 删会话 → 作答级联。
    conn.execute("DELETE FROM practice_sessions WHERE id = 'ps_1'")
    assert conn.execute("SELECT COUNT(*) AS n FROM practice_answers").fetchone()["n"] == 0
    conn.close()


def test_grading_tables_constraints_and_cascade() -> None:
    """批阅：采分点得分不超过满分 CHECK；状态枚举；唯一 (session, point)；级联。"""
    conn = connect(":memory:")
    _migrate(conn)
    _insert_user(conn)
    _insert_question(conn)
    conn.execute(
        "INSERT INTO grading_sessions (id, user_id, question_id, rubric_id, asset_id, "
        "recognized_text, status, has_rubric, score, full_score, summary, echo_item_id, "
        "writeback_at, created_at, updated_at, finalized_at) VALUES ('gs_1', 'usr_mig_1', "
        "'q_mig_1', NULL, NULL, '识别文本', 'draft', 1, NULL, 10.0, '{}', NULL, NULL, ?, ?, NULL)",
        (_NOW, _NOW),
    )
    conn.execute(
        "INSERT INTO grading_points (id, session_id, point_id, order_index, name, max_score, "
        "awarded_score, status, note, basis, updated_at) VALUES ('gp_1', 'gs_1', 'sp1', 1, "
        "'采分点', 5.0, 3.5, 'hit', NULL, NULL, ?)",
        (_NOW,),
    )
    # 得分超过满分 → CHECK。
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO grading_points (id, session_id, point_id, order_index, name, max_score, "
            "awarded_score, status, note, basis, updated_at) VALUES ('gp_over', 'gs_1', 'sp2', 2, "
            "'x', 5.0, 6.0, 'hit', NULL, NULL, ?)",
            (_NOW,),
        )
    # 负分 → CHECK。
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO grading_points (id, session_id, point_id, order_index, name, max_score, "
            "awarded_score, status, note, basis, updated_at) VALUES ('gp_neg', 'gs_1', 'sp2', 2, "
            "'x', 5.0, -1.0, 'hit', NULL, NULL, ?)",
            (_NOW,),
        )
    # 同会话同 point_id 唯一。
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO grading_points (id, session_id, point_id, order_index, name, max_score, "
            "awarded_score, status, note, basis, updated_at) VALUES ('gp_dup', 'gs_1', 'sp1', 2, "
            "'x', 5.0, NULL, 'pending', NULL, NULL, ?)",
            (_NOW,),
        )
    # 状态枚举。
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO grading_points (id, session_id, point_id, order_index, name, max_score, "
            "awarded_score, status, note, basis, updated_at) VALUES ('gp_bad', 'gs_1', 'sp3', 2, "
            "'x', 5.0, NULL, 'bogus', NULL, NULL, ?)",
            (_NOW,),
        )
    # pending 时 awarded_score 可 NULL；写入后改分合法。
    conn.execute(
        "INSERT INTO grading_points (id, session_id, point_id, order_index, name, max_score, "
        "awarded_score, status, note, basis, updated_at) VALUES ('gp_2', 'gs_1', 'sp2', 2, "
        "'x', 5.0, NULL, 'pending', NULL, NULL, ?)",
        (_NOW,),
    )
    # 删会话 → 采分点级联。
    conn.execute("DELETE FROM grading_sessions WHERE id = 'gs_1'")
    assert conn.execute("SELECT COUNT(*) AS n FROM grading_points").fetchone()["n"] == 0
    conn.close()


def test_selection_sheet_and_new_question_type_constraints() -> None:
    """选题单：条目主键唯一、删单级联；新题型：JSON 列/状态/版本 CHECK、默认值。"""
    conn = connect(":memory:")
    _migrate(conn)
    _insert_user(conn)
    _insert_question(conn)
    conn.execute(
        "INSERT INTO selection_sheets (id, user_id, title, status, created_at, updated_at) "
        "VALUES ('ss_1', 'usr_mig_1', '选题单', 'draft', ?, ?)",
        (_NOW, _NOW),
    )
    conn.execute(
        "INSERT INTO selection_sheet_items (sheet_id, question_id, order_index, added_at) "
        "VALUES ('ss_1', 'q_mig_1', 1, ?)",
        (_NOW,),
    )
    # 主键 (sheet_id, question_id) 唯一。
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO selection_sheet_items (sheet_id, question_id, order_index, added_at) "
            "VALUES ('ss_1', 'q_mig_1', 2, ?)",
            (_NOW,),
        )
    # 外键：题目不存在。
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO selection_sheet_items (sheet_id, question_id, order_index, added_at) "
            "VALUES ('ss_1', 'q_missing', 2, ?)",
            (_NOW,),
        )
    # 删选题单 → 条目级联。
    conn.execute("DELETE FROM selection_sheets WHERE id = 'ss_1'")
    assert conn.execute("SELECT COUNT(*) AS n FROM selection_sheet_items").fetchone()["n"] == 0

    # 新题型默认值：status=draft、version=1、JSON 列默认空数组/空对象。
    conn.execute(
        "INSERT INTO new_question_types (id, title, new_where, test_what, how_to_solve, "
        "created_at, updated_at) VALUES ('nqt_1', '新题型', '新在哪', '考什么', '怎么做', ?, ?)",
        (_NOW, _NOW),
    )
    row = conn.execute("SELECT * FROM new_question_types WHERE id = 'nqt_1'").fetchone()
    assert row["status"] == "draft"
    assert row["version"] == 1
    assert row["chapter"] is None and row["category"] is None
    assert row["source_question_ids"] == "[]"
    assert row["related_question_type_ids"] == "[]"
    assert row["sources"] == "[]"
    assert row["ai_info"] == "{}"
    assert row["created_by"] is None

    # 非法状态 / 版本 / JSON 类型。
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO new_question_types (id, title, new_where, test_what, how_to_solve, "
            "status, created_at, updated_at) VALUES ('nqt_bad_status', 't', 'a', 'b', 'c', "
            "'bogus', ?, ?)",
            (_NOW, _NOW),
        )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO new_question_types (id, title, new_where, test_what, how_to_solve, "
            "version, created_at, updated_at) VALUES ('nqt_bad_ver', 't', 'a', 'b', 'c', 0, ?, ?)",
            (_NOW, _NOW),
        )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO new_question_types (id, title, source_question_ids, new_where, "
            "test_what, how_to_solve, created_at, updated_at) VALUES ('nqt_bad_json', 't', '{}', "
            "'a', 'b', 'c', ?, ?)",
            (_NOW, _NOW),
        )
    # 标题/三段正文非空。
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO new_question_types (id, title, new_where, test_what, how_to_solve, "
            "created_at, updated_at) VALUES ('nqt_empty_title', '', 'a', 'b', 'c', ?, ?)",
            (_NOW, _NOW),
        )
    conn.close()

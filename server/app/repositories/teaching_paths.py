"""教学路径配置（teaching_paths）仓储层。

本模块只依赖 ``sqlite3.Connection``、应用异常与事务上下文，不依赖 FastAPI；所有 SQL
参数化（表名/列名只来自本模块硬编码常量），写操作都在
:func:`app.db.transaction.transaction` 的 ``BEGIN IMMEDIATE`` 事务内完成。

- :func:`create`：新建配置（``id="tp_"+uuid4().hex``、``status="draft"``、``version=1``）；
  ``is_default=True`` 时同 ``subject`` + ``stage`` 的其他行置 0（互斥）。
- :func:`get` / :func:`list`：读取单条 / ``id`` 升序游标分页列表（可按 subject/stage/status
  过滤，limit 1..200）。
- :func:`update`：单事务“读行 → 合并 → 互斥处理 → version+1 → updated_at → 回读”；
  空 patch 抛 ``ValueError``（API 层在调用前返回 400 ``EMPTY_UPDATE``）；行不存在返回 None。
  合并后该行 ``is_default`` 为真时，按合并后的 ``subject`` + ``stage`` 把同组其他行置 0。
- :func:`delete`：删除单行，返回是否命中。
- :func:`apply`：单事务读取配置、查询同 ``subject`` + ``stage`` 的全部知识节点，先按
  ``volume_rules``（``volume`` 精确匹配，后出现覆盖先出现）再按 ``node_overrides``
  （``node_id`` 精确匹配，后出现覆盖先出现）计算目标 ``teaching_path`` 与备注；仅对
  “目标标记或目标备注与当前值不同”的节点执行 UPDATE（``version+1``、``updated_at`` 刷新），
  写一条 ``audit_logs``（``target_type="other"``、``action="apply_teaching_path"``、
  ``decision="not_applicable"``），配置行 ``version+1`` 并刷新 ``updated_at``。重复 apply
  时节点全部 unchanged，配置版本与审计仍各推进一次。配置不存在抛
  :class:`app.errors.NotFoundError`（``TEACHING_PATH_NOT_FOUND``，404）。

JSON 列（``volume_rules``/``node_overrides``）以 ``ensure_ascii=False`` 序列化，读取时
反序列化；``is_default`` 在库中为 0/1 整数，读出时转为布尔。时间统一使用
:func:`app.repositories.sources.now_utc_iso` 的 UTC ISO 8601 毫秒字符串。
"""

from __future__ import annotations

import builtins
import json
import sqlite3
import uuid

from app.db.transaction import transaction
from app.errors import NotFoundError
from app.repositories.sources import now_utc_iso

#: ``teaching_paths`` 表的全部列（13 列，顺序与 ``0004_week2_pipeline.up.sql`` 一致）。
TEACHING_PATH_COLUMNS: tuple[str, ...] = (
    "id",
    "name",
    "subject",
    "stage",
    "description",
    "volume_rules",
    "node_overrides",
    "is_default",
    "status",
    "version",
    "created_by",
    "created_at",
    "updated_at",
)

#: PATCH 允许更新的列（白名单；SET 片段只从这些固定列名生成）。
UPDATABLE_COLUMNS: tuple[str, ...] = (
    "name",
    "subject",
    "stage",
    "description",
    "volume_rules",
    "node_overrides",
    "is_default",
)

#: 以 TEXT 存储 JSON、读出时反序列化、写入时序列化的列。
_JSON_COLUMNS: frozenset[str] = frozenset({"volume_rules", "node_overrides"})

_COLUMN_LIST: str = ", ".join(TEACHING_PATH_COLUMNS)
_PLACEHOLDERS: str = ", ".join("?" for _ in TEACHING_PATH_COLUMNS)
_SELECT_SQL: str = f"SELECT {_COLUMN_LIST} FROM teaching_paths"
_INSERT_SQL: str = f"INSERT INTO teaching_paths ({_COLUMN_LIST}) VALUES ({_PLACEHOLDERS})"

_AUDIT_COLUMNS: tuple[str, ...] = (
    "id",
    "target_type",
    "target_id",
    "action",
    "submitted_by",
    "reviewed_by",
    "decision",
    "comment",
    "details",
    "target_version",
    "created_at",
)
_AUDIT_INSERT_SQL: str = (
    f"INSERT INTO audit_logs ({', '.join(_AUDIT_COLUMNS)}) "
    f"VALUES ({', '.join('?' for _ in _AUDIT_COLUMNS)})"
)

#: 配置不存在时的统一 404 文案（英文短句，不含请求 ID 或内部细节）。
NOT_FOUND_MESSAGE: str = "Teaching path not found"

#: ``list`` 每页条数的上下限（与 API 层 Query 校验一致）。
MIN_LIMIT: int = 1
MAX_LIMIT: int = 200


def new_teaching_path_id() -> str:
    """生成不可猜测的教学路径配置 ID：``tp_`` 加 32 位小写十六进制（uuid4）。"""
    return f"tp_{uuid.uuid4().hex}"


def new_audit_id() -> str:
    """生成不可猜测的审计记录 ID：``al_`` 加 32 位小写十六进制（uuid4，与把关台同口径）。"""
    return f"al_{uuid.uuid4().hex}"


def _json_dump(value: object, column: str) -> str:
    """把 JSON 列的值序列化为文本（``ensure_ascii=False`` 保留中文，禁止 NaN/Infinity）。"""
    try:
        return json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"列 {column} 的值无法序列化为 JSON") from exc


def _decode_row(row: sqlite3.Row) -> dict[str, object]:
    """把配置行转换为字典：JSON 列解析为 Python 对象，``is_default`` 由 0/1 转为 bool。"""
    item: dict[str, object] = {column: row[column] for column in TEACHING_PATH_COLUMNS}
    for column in _JSON_COLUMNS:
        raw = item[column]
        if isinstance(raw, str):
            item[column] = json.loads(raw)
    item["is_default"] = bool(item["is_default"])
    return item


def _insert_values(
    path_id: str, now: str, data: dict[str, object], created_by: str | None
) -> tuple[object, ...]:
    """按 :data:`TEACHING_PATH_COLUMNS` 顺序组装 INSERT 参数。

    新行固定 ``status='draft'``、``version=1``。
    """
    return (
        path_id,
        data["name"],
        str(data["subject"]),
        str(data["stage"]),
        data.get("description"),
        _json_dump(data.get("volume_rules", []), "volume_rules"),
        _json_dump(data.get("node_overrides", []), "node_overrides"),
        1 if data.get("is_default", False) else 0,
        "draft",
        1,
        created_by,
        now,
        now,
    )


def create(
    conn: sqlite3.Connection, data: dict[str, object], created_by: str | None
) -> dict[str, object]:
    """在单个写事务内新建教学路径配置并回读完整行。

    ``data`` 必须含 ``name``、``subject``、``stage``；其余创建字段省略时按 Schema 默认值
    补齐（``description=None``、``volume_rules=[]``、``node_overrides=[]``、``is_default=False``）。
    初始 ``status="draft"``、``version=1``、``created_at=updated_at=now``。``is_default`` 为真时，
    先把同 ``subject`` + ``stage`` 的既有行 ``is_default`` 置 0，再插入新行（同一事务）。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        data: 已校验的创建字段字典（枚举用字符串值，布尔用 bool，JSON 列用 Python 对象）。
        created_by: 创建者用户 ID（可为 None）。

    返回:
        完整的配置行字典（JSON 列已反序列化、``is_default`` 为 bool）。

    异常:
        ``ValueError``：JSON 列无法序列化。
        ``sqlite3.IntegrityError``：违反数据库约束（如非法枚举）。
    """
    path_id = new_teaching_path_id()
    now = now_utc_iso()
    values = _insert_values(path_id, now, data, created_by)
    with transaction(conn):
        if data.get("is_default", False):
            conn.execute(
                "UPDATE teaching_paths SET is_default = 0 WHERE subject = ? AND stage = ?",
                (str(data["subject"]), str(data["stage"])),
            )
        conn.execute(_INSERT_SQL, values)
        row = conn.execute(f"{_SELECT_SQL} WHERE id = ?", (path_id,)).fetchone()
    if row is None:  # pragma: no cover - 同一事务内刚插入的行必定可读
        raise RuntimeError("新建的教学路径配置回读失败")
    return _decode_row(row)


def get(conn: sqlite3.Connection, path_id: str) -> dict[str, object] | None:
    """按 ID 读取教学路径配置；不存在时返回 ``None``。"""
    row = conn.execute(f"{_SELECT_SQL} WHERE id = ?", (path_id,)).fetchone()
    return _decode_row(row) if row is not None else None


def list(
    conn: sqlite3.Connection,
    *,
    subject: str | None = None,
    stage: str | None = None,
    status: str | None = None,
    limit: int = 50,
    cursor: str | None = None,
) -> tuple[list[dict[str, object]], str | None, int]:
    """按过滤条件列出教学路径配置（``id`` 升序，游标分页），返回 ``(items, next_cursor,
    total)``。

    过滤片段只由固定白名单列名生成，值一律通过 ``?`` 绑定；``cursor`` 为上一页返回的
    最后一项 ID，下一页取 ``id > cursor``；``LIMIT limit + 1`` 用于判断是否还有下一页，
    只有存在下一页时 ``next_cursor`` 才是本页最后一项的 ``id``。

    参数:
        conn: SQLite 连接。
        subject: 按学科过滤；None 不过滤。
        stage: 按学段过滤；None 不过滤。
        status: 按配置状态过滤；None 不过滤。
        limit: 每页条数，范围 1..200（默认 50）。
        cursor: 可选游标（上一页最后一项的 id）。

    返回:
        ``(items, next_cursor, total)``；无匹配项时为 ``([], None, 0)``；``total`` 为满足
        过滤条件的总条数（不受 ``cursor``/``limit`` 影响）。

    异常:
        ``ValueError``：``limit`` 不在 1..200 之间。
    """
    if limit < MIN_LIMIT or limit > MAX_LIMIT:
        raise ValueError("limit 必须在 1..200 之间")
    filters: list[str] = []
    params: list[object] = []
    for column, value in (("subject", subject), ("stage", stage), ("status", status)):
        if value is not None:
            filters.append(f"{column} = ?")
            params.append(value)
    count_where = f" WHERE {' AND '.join(filters)}" if filters else ""
    count_row = conn.execute(
        f"SELECT COUNT(*) AS n FROM teaching_paths{count_where}", params
    ).fetchone()
    total = int(count_row["n"]) if count_row is not None else 0
    if cursor is not None:
        filters.append("id > ?")
        params.append(cursor)
    where_clause = f" WHERE {' AND '.join(filters)}" if filters else ""
    sql = f"{_SELECT_SQL}{where_clause} ORDER BY id ASC LIMIT ?"
    params.append(limit + 1)
    rows = conn.execute(sql, params).fetchall()
    items = [_decode_row(row) for row in rows]
    if len(items) <= limit:
        return items, None, total
    page = items[:limit]
    last_id = page[-1]["id"]
    return page, str(last_id), total


def _build_assignments(patch: dict[str, object]) -> tuple[str, list[object]]:
    """校验 ``patch`` 并生成 UPDATE 的 SET 片段与参数列表。

    ``patch`` 必须非空且键全部属于 :data:`UPDATABLE_COLUMNS`；SET 片段只由白名单列名
    生成，值放进参数列表。JSON 列写入前序列化（不可为 None）；``is_default`` 必须是
    bool 并转为 0/1；``description`` 可为 None（SQL NULL）；其余文本列必须为 str。

    异常:
        ``ValueError``：``patch`` 为空、含白名单之外的列，或列值类型不合法。
    """
    if not patch:
        raise ValueError("patch 不能为空")
    if set(patch) - set(UPDATABLE_COLUMNS):
        raise ValueError("patch 含不可更新的列")
    assignments: list[str] = []
    values: list[object] = []
    for column in UPDATABLE_COLUMNS:
        if column not in patch:
            continue
        value = patch[column]
        if column in _JSON_COLUMNS:
            if value is None:
                raise ValueError(f"列 {column} 不可为 null")
            value = _json_dump(value, column)
        elif column == "is_default":
            if not isinstance(value, bool):
                raise ValueError("列 is_default 必须是布尔值")
            value = 1 if value else 0
        elif column == "description":
            if value is not None and not isinstance(value, str):
                raise ValueError("列 description 必须是字符串或 null")
        elif not isinstance(value, str):
            raise ValueError(f"列 {column} 必须是字符串")
        assignments.append(f"{column} = ?")
        values.append(value)
    return ", ".join(assignments), values


def update(
    conn: sqlite3.Connection, path_id: str, patch: dict[str, object]
) -> dict[str, object] | None:
    """在单个写事务内部分更新教学路径配置并回读整行。

    ``patch`` 的键必须属于 :data:`UPDATABLE_COLUMNS` 且非空；事务内先读取当前行，不存在
    返回 ``None``（不执行 UPDATE）。合并后该行 ``is_default`` 为真时，按合并后的
    ``subject`` + ``stage`` 把同组其他行的 ``is_default`` 置 0；随后刷新 ``updated_at``、
    自增 ``version``、执行白名单列 UPDATE 并回读。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        path_id: 教学路径配置 ID。
        patch: 仅含要修改的列（``description`` 的 None 表示清空）。

    返回:
        更新后的完整行字典；配置不存在时为 ``None``。

    异常:
        ``ValueError``：``patch`` 为空、含白名单之外的列或列值类型不合法。
    """
    set_clause, values = _build_assignments(patch)
    with transaction(conn):
        current = conn.execute(f"{_SELECT_SQL} WHERE id = ?", (path_id,)).fetchone()
        if current is None:
            return None
        existing = _decode_row(current)
        merged = {**existing, **patch}
        if merged.get("is_default") is True:
            conn.execute(
                "UPDATE teaching_paths SET is_default = 0 "
                "WHERE subject = ? AND stage = ? AND id <> ?",
                (str(merged["subject"]), str(merged["stage"]), path_id),
            )
        now = now_utc_iso()
        conn.execute(
            f"UPDATE teaching_paths SET {set_clause}, version = version + 1, updated_at = ? "
            "WHERE id = ?",
            (*values, now, path_id),
        )
        row = conn.execute(f"{_SELECT_SQL} WHERE id = ?", (path_id,)).fetchone()
    return _decode_row(row) if row is not None else None


def delete(conn: sqlite3.Connection, path_id: str) -> bool:
    """在单个写事务内删除教学路径配置，返回是否删到了存在的行。"""
    with transaction(conn):
        cursor = conn.execute("DELETE FROM teaching_paths WHERE id = ?", (path_id,))
        deleted = cursor.rowcount > 0
    return deleted


def _as_dict_list(value: object) -> list[dict[str, object]]:
    """把库中 JSON 列的值收敛为 dict 列表（非列表/非对象项忽略，防止脏数据中断 apply）。"""
    if not isinstance(value, builtins.list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _compute_targets(
    conn: sqlite3.Connection, config: dict[str, object]
) -> list[dict[str, object]]:
    """按配置规则计算同 ``subject`` + ``stage`` 全部知识节点的目标标记与备注（只读）。

    规则计算顺序（每个节点独立，与 :func:`apply` 完全一致）：

    1. 初始目标为节点当前的 ``teaching_path`` 与 ``teaching_path_note``；
    2. 按 ``volume_rules`` 顺序遍历：``volume`` 精确匹配时覆盖目标标记与备注（后出现覆盖
       先出现）；
    3. 按 ``node_overrides`` 顺序遍历：``node_id`` 精确匹配时覆盖目标标记与备注（后出现
       覆盖先出现，整体优先于册次规则）；未匹配的覆盖忽略。

    返回按节点 ``id`` 升序的字典列表，每项含 ``node_id``/``name``/``volume``/
    ``from_path``/``from_note``/``to_path``/``to_note``/``changed``；不写任何表。
    """
    subject = str(config["subject"])
    stage = str(config["stage"])
    node_rows = conn.execute(
        "SELECT id, name, volume, teaching_path, teaching_path_note FROM knowledge_nodes "
        "WHERE subject = ? AND stage = ? ORDER BY id ASC",
        (subject, stage),
    ).fetchall()
    volume_rules = _as_dict_list(config["volume_rules"])
    node_overrides = _as_dict_list(config["node_overrides"])

    targets: list[dict[str, object]] = []
    for node in node_rows:
        node_id = str(node["id"])
        node_volume = node["volume"]
        current_path = str(node["teaching_path"])
        current_note = node["teaching_path_note"]
        target_path = current_path
        target_note = current_note
        if isinstance(node_volume, str):
            for rule in volume_rules:
                if rule.get("volume") == node_volume:
                    target_path = str(rule.get("teaching_path"))
                    target_note = rule.get("note")
        for override in node_overrides:
            if override.get("node_id") == node_id:
                target_path = str(override.get("teaching_path"))
                target_note = override.get("note")
        changed = target_path != current_path or target_note != current_note
        targets.append(
            {
                "node_id": node_id,
                "name": str(node["name"]),
                "volume": node_volume if isinstance(node_volume, str) else None,
                "from_path": current_path,
                "from_note": current_note,
                "to_path": target_path,
                "to_note": target_note,
                "changed": changed,
            }
        )
    return targets


def apply(conn: sqlite3.Connection, path_id: str, actor_id: str) -> dict[str, object]:
    """在单个写事务内把教学路径配置应用到同 ``subject`` + ``stage`` 的全部知识节点。

    规则计算顺序（每个节点独立）：

    1. 初始目标为节点当前的 ``teaching_path`` 与 ``teaching_path_note``；
    2. 按 ``volume_rules`` 顺序遍历：``volume`` 与节点 ``volume`` 字符串精确相等时，
       目标标记取规则的 ``teaching_path``、目标备注取规则的 ``note``（缺省为 None）；
       同一节点命中多条规则时后出现的覆盖先出现的；
    3. 按 ``node_overrides`` 顺序遍历：``node_id`` 与节点 ID 精确相等时，目标标记取覆盖的
       ``teaching_path``、目标备注取覆盖的 ``note``（缺省为 None）；后出现的覆盖先出现的；
       未匹配到本次查询节点的覆盖被忽略；``node_overrides`` 整体优先于 ``volume_rules``。

    目标标记或目标备注与当前值不同才 UPDATE 节点（``teaching_path``、``teaching_path_note``、
    ``version+1``、``updated_at``），相同则 ``changed=False`` 不写。随后插入一条
    ``audit_logs`` 并让配置行 ``version+1``、刷新 ``updated_at``。

    参数:
        conn: ``isolation_level=None`` 的 SQLite 连接（不得处于事务中）。
        path_id: 教学路径配置 ID。
        actor_id: 执行应用操作的用户 ID（写入审计 ``submitted_by``）。

    返回:
        与 ``ApplyResultOut`` 字段一致的字典：``id``、``applied``、``unchanged``、
        ``version``（配置行新版本号）、``nodes``（本次查询到的全部节点按 id 升序的变更记录）。

    异常:
        :class:`app.errors.NotFoundError`：配置不存在（``TEACHING_PATH_NOT_FOUND``，404），
            事务回滚、不写任何数据。
        ``sqlite3.IntegrityError``：违反数据库约束（脏规则值等）。
    """
    with transaction(conn):
        row = conn.execute(f"{_SELECT_SQL} WHERE id = ?", (path_id,)).fetchone()
        if row is None:
            raise NotFoundError("TEACHING_PATH_NOT_FOUND", NOT_FOUND_MESSAGE)
        config = _decode_row(row)
        targets = _compute_targets(conn, config)

        now = now_utc_iso()
        applied = 0
        unchanged = 0
        nodes: list[dict[str, object]] = []
        for target in targets:
            if target["changed"]:
                conn.execute(
                    "UPDATE knowledge_nodes SET teaching_path = ?, teaching_path_note = ?, "
                    "version = version + 1, updated_at = ? WHERE id = ?",
                    (target["to_path"], target["to_note"], now, target["node_id"]),
                )
                applied += 1
            else:
                unchanged += 1
            nodes.append(
                {
                    "node_id": target["node_id"],
                    "name": target["name"],
                    "volume": target["volume"],
                    "from_path": target["from_path"],
                    "to_path": target["to_path"],
                    "changed": target["changed"],
                }
            )

        new_version = int(config["version"]) + 1
        audit_details = json.dumps(
            {"applied": applied, "unchanged": unchanged}, ensure_ascii=False, allow_nan=False
        )
        conn.execute(
            _AUDIT_INSERT_SQL,
            (
                new_audit_id(),
                "other",
                path_id,
                "apply_teaching_path",
                actor_id,
                None,
                "not_applicable",
                None,
                audit_details,
                new_version,
                now,
            ),
        )
        updated = conn.execute(
            "UPDATE teaching_paths SET version = version + 1, updated_at = ? WHERE id = ?",
            (now, path_id),
        )
        if updated.rowcount != 1:  # pragma: no cover - 写锁下配置行已确认存在
            raise RuntimeError("教学路径配置更新失败")
    return {
        "id": path_id,
        "applied": applied,
        "unchanged": unchanged,
        "version": new_version,
        "nodes": nodes,
    }


def preview(conn: sqlite3.Connection, path_id: str) -> dict[str, object]:
    """只读预览 apply 结果：逐节点返回当前值与规则计算出的目标值，不写任何表。

    不开启写事务、不执行 UPDATE/INSERT、不推进配置或节点的 ``version``/``updated_at``、
    不写 ``audit_logs``。规则计算与 :func:`apply` 共用 :func:`_compute_targets`，因此
    ``changed``/``would_change``/``unchanged`` 与实际 apply 的 ``applied``/``unchanged``
    在配置与节点未变化时一致。

    参数:
        conn: SQLite 连接（只读查询）。
        path_id: 教学路径配置 ID。

    返回:
        与 ``ApplyPreviewOut`` 一致的字典：``id``、``version``（配置当前版本号，不递增）、
        ``would_change``、``unchanged``、``nodes``（按节点 id 升序；每项含 ``node_id``/
        ``name``/``volume``/``from_path``/``to_path``/``from_note``/``to_note``/``changed``）。

    异常:
        :class:`app.errors.NotFoundError`：配置不存在（``TEACHING_PATH_NOT_FOUND``，404）。
    """
    row = conn.execute(f"{_SELECT_SQL} WHERE id = ?", (path_id,)).fetchone()
    if row is None:
        raise NotFoundError("TEACHING_PATH_NOT_FOUND", NOT_FOUND_MESSAGE)
    config = _decode_row(row)
    targets = _compute_targets(conn, config)
    would_change = 0
    unchanged = 0
    nodes: list[dict[str, object]] = []
    for target in targets:
        changed = bool(target["changed"])
        if changed:
            would_change += 1
        else:
            unchanged += 1
        from_note = target["from_note"]
        to_note = target["to_note"]
        nodes.append(
            {
                "node_id": target["node_id"],
                "name": target["name"],
                "volume": target["volume"],
                "from_path": target["from_path"],
                "to_path": target["to_path"],
                "from_note": from_note if isinstance(from_note, str) else None,
                "to_note": to_note if isinstance(to_note, str) else None,
                "changed": changed,
            }
        )
    return {
        "id": path_id,
        "version": int(config["version"]),
        "would_change": would_change,
        "unchanged": unchanged,
        "nodes": nodes,
    }


__all__ = [
    "MAX_LIMIT",
    "MIN_LIMIT",
    "NOT_FOUND_MESSAGE",
    "TEACHING_PATH_COLUMNS",
    "UPDATABLE_COLUMNS",
    "apply",
    "create",
    "delete",
    "get",
    "list",
    "new_audit_id",
    "new_teaching_path_id",
    "preview",
    "update",
]

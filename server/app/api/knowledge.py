"""知识库节点与关系 HTTP 路由；``/api/v1`` 前缀由应用工厂挂载。

路由只做参数收集、业务规则校验与响应模型转换；SQL 与事务在
:mod:`app.repositories.knowledge` 中。父节点存在性、自父/环检测与边唯一性等校验通过
仓储的 ``*_checked`` 函数在同一个 ``BEGIN IMMEDIATE`` 事务内完成（基于写锁下的最新
状态）；数据库唯一/外键/CHECK 约束的 ``sqlite3.IntegrityError`` 作为并发兜底被转译为
固定错误码。错误 ``message`` 均为稳定英文短句，不回显请求 ID 或内部细节。
"""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from app.deps import get_db
from app.errors import AppError, BadRequestError, ConflictError, NotFoundError, UnprocessableError
from app.repositories import knowledge as repo
from app.schemas.knowledge import (
    KnowledgeEdgeCreate,
    KnowledgeEdgeListOut,
    KnowledgeEdgeOut,
    KnowledgeEdgeUpdate,
    KnowledgeNodeCreate,
    KnowledgeNodeListOut,
    KnowledgeNodeOut,
    KnowledgeNodeUpdate,
    KnowledgeSummaryCardBatchOut,
    KnowledgeSummaryCardBatchQuery,
    KnowledgeSummaryCardListOut,
    KnowledgeSummaryCardOut,
    NodeStatus,
    NodeType,
    RelationType,
    Stage,
    Subject,
    TeachingPath,
)

router = APIRouter(tags=["knowledge"])

_NODE_NOT_FOUND_MESSAGE = "Knowledge node not found"
_EDGE_NOT_FOUND_MESSAGE = "Knowledge edge not found"
_EMPTY_UPDATE_MESSAGE = "At least one updatable field must be provided"
_EDGE_EXISTS_MESSAGE = "Knowledge edge already exists"
_SELF_LOOP_EDGE_MESSAGE = "A knowledge edge cannot connect a node to itself"
_SELF_PARENT_MESSAGE = "A knowledge node cannot be its own parent"
_PARENT_CYCLE_MESSAGE = "Parent assignment would create a cycle"
_INVALID_FILTER_MESSAGE = "root_only and parent_id cannot be combined"

#: 环检测沿 ``parent_id`` 链向上查找的深度上限（防异常数据成环时死循环）。
PARENT_CHAIN_MAX_DEPTH: int = repo.PARENT_CHAIN_MAX_DEPTH


def _node_not_found(details: dict[str, object] | None = None) -> NotFoundError:
    """构造统一的知识节点 404 异常（不回显请求 ID、不含内部细节）。"""
    return NotFoundError("KNOWLEDGE_NODE_NOT_FOUND", _NODE_NOT_FOUND_MESSAGE, details)


def _edge_not_found() -> NotFoundError:
    """构造统一的知识关系 404 异常（不回显请求 ID、不含内部细节）。"""
    return NotFoundError("KNOWLEDGE_EDGE_NOT_FOUND", _EDGE_NOT_FOUND_MESSAGE)


def _translate_node_integrity_error(exc: sqlite3.IntegrityError) -> AppError:
    """把节点写入时数据库约束的 ``IntegrityError`` 转译为稳定错误码（并发兜底）。

    外键失败（例如父节点在检查后被并发删除）→ 404 ``KNOWLEDGE_NODE_NOT_FOUND``
    （``details={"field": "parent_id"}``）；其余约束失败 → 500 ``INTERNAL_ERROR``
    （不透传 SQL 细节）。
    """
    if "FOREIGN KEY constraint failed" in str(exc):
        return _node_not_found({"field": "parent_id"})
    return AppError("INTERNAL_ERROR", "Internal server error")


def _translate_edge_integrity_error(exc: sqlite3.IntegrityError) -> AppError:
    """把关系写入时数据库约束的 ``IntegrityError`` 转译为稳定错误码（并发兜底）。

    UNIQUE 失败 → 409 ``KNOWLEDGE_EDGE_EXISTS``；自环 CHECK 失败 → 422
    ``SELF_LOOP_EDGE``；外键失败（节点被并发删除）→ 404 ``KNOWLEDGE_NODE_NOT_FOUND``；
    其余约束失败 → 500 ``INTERNAL_ERROR``（不透传 SQL 细节）。
    """
    text = str(exc)
    if "UNIQUE constraint failed" in text:
        return ConflictError("KNOWLEDGE_EDGE_EXISTS", _EDGE_EXISTS_MESSAGE)
    if "CHECK constraint failed" in text:
        return UnprocessableError("SELF_LOOP_EDGE", _SELF_LOOP_EDGE_MESSAGE)
    if "FOREIGN KEY constraint failed" in text:
        return _node_not_found()
    return AppError("INTERNAL_ERROR", "Internal server error")


def _check_node_create_parent(conn: sqlite3.Connection, data: dict[str, object]) -> None:
    """创建节点前校验：非空 ``parent_id`` 必须指向已存在的节点（否则 404）。"""
    parent_id = data.get("parent_id")
    if parent_id is not None and not repo.node_exists(conn, str(parent_id)):
        raise _node_not_found({"field": "parent_id"})


def _check_node_update_parent(conn: sqlite3.Connection, merged: dict[str, object]) -> None:
    """PATCH 节点（显式提供 ``parent_id`` 时）在写事务内校验新父节点。

    规则顺序：``parent_id`` 为 null 表示清除父节点（变根，直接通过）；非空且不存在 →
    404 ``KNOWLEDGE_NODE_NOT_FOUND``（``details={"field": "parent_id"}``）；等于自身 →
    422 ``SELF_PARENT``；沿新父节点的 ``parent_id`` 链向上能走到当前节点（含把父节点设为
    自己的后代）→ 422 ``PARENT_CYCLE``。链查找带 :data:`PARENT_CHAIN_MAX_DEPTH` 深度上限。
    """
    new_parent_id = merged.get("parent_id")
    if new_parent_id is None:
        return
    node_id = str(merged["id"])
    if not isinstance(new_parent_id, str):
        raise _node_not_found({"field": "parent_id"})
    if not repo.node_exists(conn, new_parent_id):
        raise _node_not_found({"field": "parent_id"})
    if new_parent_id == node_id:
        raise UnprocessableError("SELF_PARENT", _SELF_PARENT_MESSAGE, {"field": "parent_id"})
    if repo.parent_chain_contains(conn, new_parent_id, node_id, max_depth=PARENT_CHAIN_MAX_DEPTH):
        raise UnprocessableError("PARENT_CYCLE", _PARENT_CYCLE_MESSAGE, {"field": "parent_id"})


def _check_edge_create(conn: sqlite3.Connection, data: dict[str, object]) -> None:
    """创建关系前在写事务内校验：自环 422、端点不存在 404、重复组合 409。"""
    from_node_id = str(data["from_node_id"])
    to_node_id = str(data["to_node_id"])
    relation_type = str(data["relation_type"])
    if from_node_id == to_node_id:
        raise UnprocessableError("SELF_LOOP_EDGE", _SELF_LOOP_EDGE_MESSAGE)
    if not repo.node_exists(conn, from_node_id):
        raise _node_not_found({"field": "from_node_id"})
    if not repo.node_exists(conn, to_node_id):
        raise _node_not_found({"field": "to_node_id"})
    if repo.edge_exists(conn, from_node_id, to_node_id, relation_type):
        raise ConflictError("KNOWLEDGE_EDGE_EXISTS", _EDGE_EXISTS_MESSAGE)


def _check_edge_update(conn: sqlite3.Connection, edge_id: str, merged: dict[str, object]) -> None:
    """PATCH 关系时校验：合并后的 ``(from, to, relation_type)`` 不得与另一条边重复。"""
    if repo.edge_exists(
        conn,
        str(merged["from_node_id"]),
        str(merged["to_node_id"]),
        str(merged["relation_type"]),
        exclude_edge_id=edge_id,
    ):
        raise ConflictError("KNOWLEDGE_EDGE_EXISTS", _EDGE_EXISTS_MESSAGE)


# ---------------------------------------------------------------------------
# 知识节点
# ---------------------------------------------------------------------------


@router.post(
    "/knowledge-nodes",
    status_code=201,
    response_model=KnowledgeNodeOut,
    summary="创建知识节点",
)
def create_knowledge_node(
    body: KnowledgeNodeCreate,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> KnowledgeNodeOut:
    """新建知识节点（201）。

    新节点固定 ``status="draft"``、``version=1``；``parent_id`` 非空但父节点不存在时
    返回 404 ``KNOWLEDGE_NODE_NOT_FOUND``（``details={"field": "parent_id"}``），不写入。
    """
    payload: dict[str, object] = body.model_dump(mode="json")
    try:
        row = repo.create_node_checked(db, payload, _check_node_create_parent)
    except sqlite3.IntegrityError as exc:
        raise _translate_node_integrity_error(exc) from exc
    return KnowledgeNodeOut.model_validate(row)


@router.get("/knowledge-nodes", response_model=KnowledgeNodeListOut, summary="列出知识节点")
def list_knowledge_nodes(
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    subject: Annotated[Subject | None, Query(description="按学科过滤")] = None,
    stage: Annotated[Stage | None, Query(description="按学段过滤")] = None,
    node_type: Annotated[NodeType | None, Query(description="按节点类型过滤")] = None,
    teaching_path: Annotated[TeachingPath | None, Query(description="按教学路径标记过滤")] = None,
    status: Annotated[NodeStatus | None, Query(description="按审核状态过滤")] = None,
    parent_id: Annotated[str | None, Query(description="按父节点 ID 过滤（直接子节点）")] = None,
    root_only: Annotated[
        bool, Query(description="只返回根节点（parent_id 为空）；不能与 parent_id 同时给出")
    ] = False,
    limit: Annotated[int, Query(ge=1, le=200, description="每页条数（1..200，默认 50）")] = 50,
    cursor: Annotated[str | None, Query(description="上一页返回的 next_cursor")] = None,
) -> KnowledgeNodeListOut:
    """按可选过滤条件列出知识节点：``id`` 升序，游标分页（limit 默认 50，范围 1..200）。

    ``root_only=true`` 与 ``parent_id`` 同时给出时返回 422 ``INVALID_FILTER``
    （``details={"field": "root_only"}``）。
    """
    if root_only and parent_id is not None:
        raise UnprocessableError("INVALID_FILTER", _INVALID_FILTER_MESSAGE, {"field": "root_only"})
    rows, next_cursor, total = repo.list_nodes(
        db,
        subject=subject.value if subject is not None else None,
        stage=stage.value if stage is not None else None,
        node_type=node_type.value if node_type is not None else None,
        teaching_path=teaching_path.value if teaching_path is not None else None,
        status=status.value if status is not None else None,
        parent_id=parent_id,
        root_only=root_only,
        limit=limit,
        cursor=cursor,
    )
    return KnowledgeNodeListOut(
        items=[KnowledgeNodeOut.model_validate(row) for row in rows],
        next_cursor=next_cursor,
        total=total,
    )


@router.get("/knowledge-nodes/{node_id}", response_model=KnowledgeNodeOut, summary="获取知识节点")
def get_knowledge_node(
    node_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> KnowledgeNodeOut:
    """按 ID 获取知识节点；不存在返回 404 ``KNOWLEDGE_NODE_NOT_FOUND``。"""
    row = repo.get_node(db, node_id)
    if row is None:
        raise _node_not_found()
    return KnowledgeNodeOut.model_validate(row)


@router.patch(
    "/knowledge-nodes/{node_id}",
    response_model=KnowledgeNodeOut,
    summary="部分更新知识节点",
)
def update_knowledge_node(
    node_id: str,
    body: KnowledgeNodeUpdate,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> KnowledgeNodeOut:
    """部分更新知识节点（200）：只有提供的字段被修改，``version`` 自增。

    错误顺序：先查存在性（不存在 404 ``KNOWLEDGE_NODE_NOT_FOUND``）→ 空更新（400
    ``EMPTY_UPDATE``）→ 在单个 ``BEGIN IMMEDIATE`` 事务内重新读取当前行、合并 patch、
    仅当显式提供 ``parent_id`` 时校验新父节点（不存在 404、自父 422 ``SELF_PARENT``、
    环 422 ``PARENT_CYCLE``）、写入并回读；校验失败整体回滚、数据不变。

    ``status`` 是服务端管理的审核状态，不能通过 PATCH 修改（模型层 ``extra="forbid"``
    → 422 ``VALIDATION_ERROR``，不落库），只能经把关台流转改变。
    """
    existing = repo.get_node(db, node_id)
    if existing is None:
        raise _node_not_found()
    if not body.model_fields_set:
        raise BadRequestError("EMPTY_UPDATE", _EMPTY_UPDATE_MESSAGE)
    patch: dict[str, object] = body.model_dump(mode="json", exclude_unset=True)

    def _check(conn: sqlite3.Connection, merged: dict[str, object]) -> None:
        """仅在 patch 显式包含 parent_id 时校验新父节点；其余字段只走模型校验。"""
        if "parent_id" not in patch:
            return
        _check_node_update_parent(conn, merged)

    try:
        updated = repo.update_node_checked(db, node_id, patch, _check)
    except sqlite3.IntegrityError as exc:
        raise _translate_node_integrity_error(exc) from exc
    if updated is None:
        raise _node_not_found()
    return KnowledgeNodeOut.model_validate(updated)


@router.delete("/knowledge-nodes/{node_id}", status_code=204, summary="删除知识节点")
def delete_knowledge_node(
    node_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> Response:
    """删除知识节点：成功返回 204 且无响应体；不存在 404；有直接子节点 409。

    有子节点时返回 409 ``KNOWLEDGE_NODE_HAS_CHILDREN`` 且不删除任何数据；无子节点时
    在同一写事务内删除，相关关系边由外键 ``ON DELETE CASCADE`` 自动删除。
    """
    if not repo.delete_node(db, node_id):
        raise _node_not_found()
    return Response(status_code=204)


# ---------------------------------------------------------------------------
# 知识总结卡正文（只读；S3-01-A，供手机 M-02 与电脑 D-03）
# ---------------------------------------------------------------------------


def _summary_card(row: dict[str, object]) -> KnowledgeSummaryCardOut:
    """把知识节点行裁剪为只读总结卡正文：``description`` 五字段 + 版本/状态/出处签。

    总库节点的 ``description`` 由 :func:`app.repositories.knowledge.get_node` 解码为
    对象；此处不写库、不改节点，只做只读投影。``description`` 缺子字段等外部坏行
    与既有节点读接口同口径（严格模型校验失败 → 统一 500，不泄露内部细节）。
    """
    return KnowledgeSummaryCardOut(
        node_id=str(row["id"]),
        name=str(row["name"]),
        node_type=row["node_type"],
        subject=row["subject"],
        stage=row["stage"],
        status=row["status"],
        version=int(row["version"]),
        description=row["description"],
        sources=row["sources"],
        updated_at=str(row["updated_at"]),
    )


@router.get(
    "/knowledge-nodes/{node_id}/summary-card",
    response_model=KnowledgeSummaryCardOut,
    summary="获取知识节点总结卡正文",
)
def get_knowledge_summary_card(
    node_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> KnowledgeSummaryCardOut:
    """按节点 ID 读取总结卡正文（概念 / 公式定理 / 适用条件 / 常见误区 / 备注）。

    只读接口（与既有知识节点读接口同口径，不要求认证）；不存在返回 404
    ``KNOWLEDGE_NODE_NOT_FOUND``。路径为 ``/knowledge-nodes/{node_id}/summary-card``
    （两段），不会被既有的 ``/knowledge-nodes/{node_id}`` 抢先匹配。
    """
    row = repo.get_node(db, node_id)
    if row is None:
        raise _node_not_found()
    return _summary_card(row)


@router.get(
    "/knowledge-summary-cards",
    response_model=KnowledgeSummaryCardListOut,
    summary="列出/聚合知识总结卡正文",
)
def list_knowledge_summary_cards(
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    subject: Annotated[Subject | None, Query(description="按学科过滤")] = None,
    stage: Annotated[Stage | None, Query(description="按学段过滤")] = None,
    node_type: Annotated[NodeType | None, Query(description="按节点类型过滤")] = None,
    status: Annotated[NodeStatus | None, Query(description="按审核状态过滤")] = None,
    parent_id: Annotated[str | None, Query(description="按父节点 ID 过滤（直接子节点）")] = None,
    root_only: Annotated[
        bool, Query(description="只返回根节点（parent_id 为空）；不能与 parent_id 同时给出")
    ] = False,
    limit: Annotated[int, Query(ge=1, le=200, description="每页条数（1..200，默认 50）")] = 50,
    cursor: Annotated[str | None, Query(description="上一页返回的 next_cursor")] = None,
) -> KnowledgeSummaryCardListOut:
    """按可选过滤条件聚合知识节点的总结卡正文（只读）。

    路径与既有的 ``/knowledge-nodes/{node_id}`` 动态路由不冲突（独立静态前缀
    ``/knowledge-summary-cards``），可安全供客户端批量拉取/导出使用。过滤口径与
    ``GET /knowledge-nodes`` 一致（``subject``/``stage``/``node_type``/``status``/
    ``parent_id``/``root_only``），``node_id`` 升序、游标分页（``limit`` 默认 50，
    范围 1..200）；``root_only=true`` 与 ``parent_id`` 同时给出 → 422 ``INVALID_FILTER``。
    """
    if root_only and parent_id is not None:
        raise UnprocessableError("INVALID_FILTER", _INVALID_FILTER_MESSAGE, {"field": "root_only"})
    rows, next_cursor, total = repo.list_nodes(
        db,
        subject=subject.value if subject is not None else None,
        stage=stage.value if stage is not None else None,
        node_type=node_type.value if node_type is not None else None,
        status=status.value if status is not None else None,
        parent_id=parent_id,
        root_only=root_only,
        limit=limit,
        cursor=cursor,
    )
    return KnowledgeSummaryCardListOut(
        items=[_summary_card(row) for row in rows],
        next_cursor=next_cursor,
        total=total,
    )


@router.post(
    "/knowledge-summary-cards/query",
    response_model=KnowledgeSummaryCardBatchOut,
    summary="按节点 ID 批量查询知识总结卡正文",
)
def query_knowledge_summary_cards(
    body: KnowledgeSummaryCardBatchQuery,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> KnowledgeSummaryCardBatchOut:
    """按节点 ID 批量查询总结卡正文（只读；POST 仅用于携带 ID 列表，不写库）。

    请求体 ``{"node_ids": [...]}``：1..200 个非空 ID（去重并保留首次出现顺序；空数组、
    超过 200 个或含空串 → 422 ``VALIDATION_ERROR``）。返回的 ``items`` 按请求顺序排列，
    不存在的 ID 放入 ``missing_ids``（不报 404、不泄露节点是否存在以外的信息）。
    静态路径 ``/knowledge-summary-cards/query`` 与 ``/knowledge-nodes/{node_id}`` 不冲突。
    """
    ordered_ids = list(dict.fromkeys(body.node_ids))
    rows = repo.get_nodes_by_ids(db, ordered_ids)
    items = [_summary_card(rows[node_id]) for node_id in ordered_ids if node_id in rows]
    missing_ids = [node_id for node_id in ordered_ids if node_id not in rows]
    return KnowledgeSummaryCardBatchOut(items=items, missing_ids=missing_ids)


# ---------------------------------------------------------------------------
# 知识关系
# ---------------------------------------------------------------------------


@router.post(
    "/knowledge-edges",
    status_code=201,
    response_model=KnowledgeEdgeOut,
    summary="创建知识关系",
)
def create_knowledge_edge(
    body: KnowledgeEdgeCreate,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> KnowledgeEdgeOut:
    """新建知识关系（201），``version=1``。

    规则：``from_node_id == to_node_id`` → 422 ``SELF_LOOP_EDGE``；端点任一不存在 →
    404 ``KNOWLEDGE_NODE_NOT_FOUND``（``details={"field": "from_node_id"}`` 或
    ``{"field": "to_node_id"}``）；``(from, to, relation_type)`` 已存在 → 409
    ``KNOWLEDGE_EDGE_EXISTS``。校验与写入在同一写事务内完成。
    """
    payload: dict[str, object] = body.model_dump(mode="json")
    try:
        row = repo.create_edge_checked(db, payload, _check_edge_create)
    except sqlite3.IntegrityError as exc:
        raise _translate_edge_integrity_error(exc) from exc
    return KnowledgeEdgeOut.model_validate(row)


@router.get("/knowledge-edges", response_model=KnowledgeEdgeListOut, summary="列出知识关系")
def list_knowledge_edges(
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    from_node_id: Annotated[str | None, Query(description="按起点节点 ID 过滤")] = None,
    to_node_id: Annotated[str | None, Query(description="按终点节点 ID 过滤")] = None,
    relation_type: Annotated[RelationType | None, Query(description="按关系类型过滤")] = None,
    limit: Annotated[int, Query(ge=1, le=200, description="每页条数（1..200，默认 50）")] = 50,
    cursor: Annotated[str | None, Query(description="上一页返回的 next_cursor")] = None,
) -> KnowledgeEdgeListOut:
    """按可选过滤条件列出知识关系：``id`` 升序，游标分页（limit 默认 50，范围 1..200）。"""
    rows, next_cursor, total = repo.list_edges(
        db,
        from_node_id=from_node_id,
        to_node_id=to_node_id,
        relation_type=relation_type.value if relation_type is not None else None,
        limit=limit,
        cursor=cursor,
    )
    return KnowledgeEdgeListOut(
        items=[KnowledgeEdgeOut.model_validate(row) for row in rows],
        next_cursor=next_cursor,
        total=total,
    )


@router.get("/knowledge-edges/{edge_id}", response_model=KnowledgeEdgeOut, summary="获取知识关系")
def get_knowledge_edge(
    edge_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> KnowledgeEdgeOut:
    """按 ID 获取知识关系；不存在返回 404 ``KNOWLEDGE_EDGE_NOT_FOUND``。"""
    row = repo.get_edge(db, edge_id)
    if row is None:
        raise _edge_not_found()
    return KnowledgeEdgeOut.model_validate(row)


@router.patch(
    "/knowledge-edges/{edge_id}",
    response_model=KnowledgeEdgeOut,
    summary="部分更新知识关系",
)
def update_knowledge_edge(
    edge_id: str,
    body: KnowledgeEdgeUpdate,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> KnowledgeEdgeOut:
    """部分更新知识关系（200）：可改 ``relation_type``/``description``/``sources``。

    错误顺序：不存在 404 ``KNOWLEDGE_EDGE_NOT_FOUND`` → 空更新 400 ``EMPTY_UPDATE`` →
    在单个写事务内重新读取、合并 patch、校验新 ``relation_type`` 不与另一条边的
    ``(from, to, relation_type)`` 重复（409 ``KNOWLEDGE_EDGE_EXISTS``）、写入并回读；
    ``version`` 自增、``updated_at`` 刷新。端点不可修改（模型层 422）。
    """
    existing = repo.get_edge(db, edge_id)
    if existing is None:
        raise _edge_not_found()
    if not body.model_fields_set:
        raise BadRequestError("EMPTY_UPDATE", _EMPTY_UPDATE_MESSAGE)
    patch: dict[str, object] = body.model_dump(mode="json", exclude_unset=True)
    try:
        updated = repo.update_edge_checked(db, edge_id, patch, _check_edge_update)
    except sqlite3.IntegrityError as exc:
        raise _translate_edge_integrity_error(exc) from exc
    if updated is None:
        raise _edge_not_found()
    return KnowledgeEdgeOut.model_validate(updated)


@router.delete("/knowledge-edges/{edge_id}", status_code=204, summary="删除知识关系")
def delete_knowledge_edge(
    edge_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
) -> Response:
    """删除知识关系：成功返回 204 且无响应体；不存在返回 404 ``KNOWLEDGE_EDGE_NOT_FOUND``。"""
    if not repo.delete_edge(db, edge_id):
        raise _edge_not_found()
    return Response(status_code=204)


__all__ = [
    "PARENT_CHAIN_MAX_DEPTH",
    "router",
]

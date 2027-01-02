"""S3-01-A 个人笔记与版本历史（notes / note_versions）的 Pydantic v2 模型与枚举。

个人数据边界
------------
- 笔记是**账号私有**的个人数据（按 ``owner_id`` 隔离），不写入总库，也不修改
  ``knowledge_nodes`` 等公开内容；``node_id`` 只是可选的只读关联（节点删除时置 NULL，
  不删除笔记）。
- 修改来源：``source`` 记录“最后一次修改由谁发起”——``manual``（用户本人）或
  ``ai``（AI 草稿/改写）。创建或修改时显式给 ``source="ai"`` 表示本次写入来自 AI。
- 草稿/确认语义：``status`` 为 ``draft``（草稿，待确认）或 ``confirmed``（已确认）。
  AI 写入只能落在草稿：``source="ai"`` 时若显式要求 ``status="confirmed"`` → 422
  ``AI_DRAFT_CONFIRM_REQUIRED``；AI 修改已确认的笔记会自动降级回 ``draft``，需要用户
  以人工来源（不传 ``source`` 或 ``source="manual"``）再次确认。
- 每次成功的创建/修改/恢复都会在 ``note_versions`` 追加一条完整快照（版本号自增），
  历史版本只读，可列出、读取、恢复。

所有模型 ``extra="forbid"`` 拒绝未知字段（含 ``owner_id``/``id``/``version`` 等服务端
管理字段）；PATCH 用 ``model_fields_set`` 区分“未提供”与“显式 null”：``title`` 与
``node_id`` 显式 null 表示清空/解除关联，``content``/``source``/``status`` 显式 null
被拒绝（422）。时间字段为存库的 UTC ISO 8601 毫秒字符串，原样读写。
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

#: 笔记正文长度上限（字符数；与迁移 0006 的 CHECK 一致）。
NOTE_CONTENT_MAX_LENGTH: int = 20000
#: 笔记标题长度上限（字符数；与迁移 0006 的 CHECK 一致）。
NOTE_TITLE_MAX_LENGTH: int = 200
#: 关联节点 ID 长度上限（防御性上限；正常节点 ID 远小于此值）。
NOTE_NODE_ID_MAX_LENGTH: int = 200


class NoteSource(StrEnum):
    """修改来源：manual=用户本人；ai=AI 写入（只能产生草稿）。"""

    MANUAL = "manual"
    AI = "ai"


class NoteStatus(StrEnum):
    """笔记状态：draft=草稿（待确认）；confirmed=已确认。"""

    DRAFT = "draft"
    CONFIRMED = "confirmed"


class NoteVersionOperation(StrEnum):
    """版本操作类型：创建/人工更新/AI 修改/人工确认/恢复历史版本。"""

    CREATE = "create"
    UPDATE = "update"
    AI_EDIT = "ai_edit"
    CONFIRM = "confirm"
    RESTORE = "restore"


class _StrictModel(BaseModel):
    """严格模型基类：``extra="forbid"`` 拒绝一切未知字段。"""

    model_config = ConfigDict(extra="forbid")


#: 笔记正文：至少 1 个字符，最多 :data:`NOTE_CONTENT_MAX_LENGTH` 个字符。
NoteContent = Annotated[str, Field(min_length=1, max_length=NOTE_CONTENT_MAX_LENGTH)]
#: 笔记标题：最多 :data:`NOTE_TITLE_MAX_LENGTH` 个字符（允许空串，null 表示无标题）。
NoteTitle = Annotated[str, Field(max_length=NOTE_TITLE_MAX_LENGTH)]
#: 关联知识节点 ID：非空、最多 :data:`NOTE_NODE_ID_MAX_LENGTH` 个字符。
NoteNodeId = Annotated[str, Field(min_length=1, max_length=NOTE_NODE_ID_MAX_LENGTH)]


class NoteCreate(_StrictModel):
    """创建个人笔记的请求体（201）。

    默认值：``node_id=None``（不关联节点）、``title=None``、``source=manual``、
    ``status=draft``。``content`` 必填（1..20000 字符）。不接受 ``id``/``owner_id``/
    ``version``/``created_at``/``updated_at`` 等服务端管理字段（``extra="forbid"`` → 422）。
    ``source="ai"`` 且 ``status="confirmed"`` → 422 ``AI_DRAFT_CONFIRM_REQUIRED``。
    ``node_id`` 非空时必须指向已存在的知识节点（否则 404 ``KNOWLEDGE_NODE_NOT_FOUND``）。
    """

    node_id: NoteNodeId | None = None
    title: NoteTitle | None = None
    content: NoteContent
    source: NoteSource = NoteSource.MANUAL
    status: NoteStatus = NoteStatus.DRAFT


#: 笔记 PATCH 中不可为 null 的字段（可省略，但显式 null 会被拒绝）。
_NOTE_NON_NULLABLE_UPDATE_FIELDS: tuple[str, ...] = ("content", "source", "status")


class NoteUpdate(_StrictModel):
    """PATCH 个人笔记的请求体：只有提供的字段会被更新（空 ``{}`` → 400 ``EMPTY_UPDATE``）。

    可空字段 ``title``/``node_id`` 显式 null 表示清空标题 / 解除节点关联；其余字段
    ``content``/``source``/``status`` 不可为 null。未提供 ``source`` 视为本次由用户
    本人修改（``manual``）；显式 ``source="ai"`` 表示 AI 修改：``status`` 自动落回
    ``draft``（若同时显式要求 ``confirmed`` → 422 ``AI_DRAFT_CONFIRM_REQUIRED``）。
    不允许 ``id``/``owner_id``/``version``/``created_at``/``updated_at``（422）。
    """

    node_id: NoteNodeId | None = None
    title: NoteTitle | None = None
    content: NoteContent | None = None
    source: NoteSource | None = None
    status: NoteStatus | None = None

    @model_validator(mode="after")
    def _reject_explicit_null_for_non_nullable(self) -> Self:
        """不可空字段被显式传 null 时拒绝（省略字段的默认 None 不受影响）。"""
        for field_name in _NOTE_NON_NULLABLE_UPDATE_FIELDS:
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} 不能为 null")
        return self


class NoteOut(_StrictModel):
    """个人笔记的响应表示（不含 ``owner_id`` 等账号内部标识）。"""

    id: str
    node_id: str | None
    title: str | None
    content: str
    source: NoteSource
    status: NoteStatus
    version: int
    created_at: str
    updated_at: str


class NoteListOut(_StrictModel):
    """笔记列表响应：``items`` 按 ``id`` 升序；``next_cursor`` 为下一页游标或 null；
    ``total`` 为过滤后的总条数（不受分页影响）。"""

    items: list[NoteOut]
    next_cursor: str | None = None
    total: int = Field(default=0, ge=0)


class NoteVersionOut(_StrictModel):
    """单个历史版本的完整快照（只读；``operation`` 说明该版本如何产生）。"""

    id: str
    note_id: str
    version: int
    title: str | None
    content: str
    source: NoteSource
    status: NoteStatus
    operation: NoteVersionOperation
    created_at: str


class NoteVersionListOut(_StrictModel):
    """版本历史列表：``items`` 按 ``version`` 降序（最新在前），``next_cursor`` 为下一页游标；
    ``total`` 为该笔记的版本总数（不受分页影响）。"""

    items: list[NoteVersionOut]
    next_cursor: str | None = None
    total: int = Field(default=0, ge=0)


__all__ = [
    "NOTE_CONTENT_MAX_LENGTH",
    "NOTE_NODE_ID_MAX_LENGTH",
    "NOTE_TITLE_MAX_LENGTH",
    "NoteContent",
    "NoteCreate",
    "NoteListOut",
    "NoteNodeId",
    "NoteOut",
    "NoteSource",
    "NoteStatus",
    "NoteTitle",
    "NoteUpdate",
    "NoteVersionListOut",
    "NoteVersionOperation",
    "NoteVersionOut",
]

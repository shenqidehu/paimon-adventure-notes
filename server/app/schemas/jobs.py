"""任务队列（jobs）的 Pydantic v2 请求/响应模型与枚举。

模型严格对应任务卡 TASK-S1-D7-01 的口径，所有模型 ``extra="forbid"`` 拒绝未知字段：

- :class:`JobStatus`：任务状态（``queued``/``running``/``done``/``failed``/``cancelled``），
  与 ``jobs.status`` 的 CHECK 约束一致。
- :class:`JobCreate`：创建请求体，只接受 ``type``/``payload_ref``/``idempotency_key``/
  ``model``/``prompt_version``；``id``/``status``/``attempts``/``result_ref``/``error``/
  ``tokens`` 与各时间戳等服务端管理字段一律拒绝（422）。
- :class:`JobOut`：与 ``jobs`` 表 15 列一一对应的响应模型；时间字段为 ``str``，原样
  保留存库的 UTC ISO 8601 毫秒字符串。
- :class:`JobListOut`：``id`` 升序游标分页列表（``items`` + ``next_cursor``）。
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

#: 创建任务时 ``type`` 的最大长度（字符）。
JOB_TYPE_MAX_LENGTH: int = 100
#: 创建任务时 ``payload_ref`` 的最大长度（字符）。
JOB_PAYLOAD_REF_MAX_LENGTH: int = 500
#: 创建任务时 ``idempotency_key`` 的最大长度（字符）。
JOB_IDEMPOTENCY_KEY_MAX_LENGTH: int = 200
#: 创建任务时 ``model`` / ``prompt_version`` 的最大长度（字符）。
JOB_MODEL_FIELD_MAX_LENGTH: int = 100


class JobStatus(StrEnum):
    """任务状态（5 项，与 ``jobs.status`` 的 CHECK 约束一致）。"""

    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


class _StrictModel(BaseModel):
    """严格模型基类：``extra="forbid"`` 拒绝一切未知字段。"""

    model_config = ConfigDict(extra="forbid")


class JobCreate(_StrictModel):
    """创建任务请求体：只有 ``type`` 必填，其余可选；服务端管理字段不可由客户端指定。

    字段约束（超限或未知字段由模型层拒绝，统一 422 ``VALIDATION_ERROR``）：

    - ``type``：1..100 字符，原样保存（不做 strip/归一化）；
    - ``payload_ref``：可为 null，最长 500 字符；
    - ``idempotency_key``：可为 null，非空时 1..200 字符；
    - ``model`` / ``prompt_version``：可为 null，最长 100 字符。
    """

    type: Annotated[str, Field(min_length=1, max_length=JOB_TYPE_MAX_LENGTH)]
    payload_ref: Annotated[str, Field(max_length=JOB_PAYLOAD_REF_MAX_LENGTH)] | None = None
    idempotency_key: (
        Annotated[str, Field(min_length=1, max_length=JOB_IDEMPOTENCY_KEY_MAX_LENGTH)] | None
    ) = None
    model: Annotated[str, Field(max_length=JOB_MODEL_FIELD_MAX_LENGTH)] | None = None
    prompt_version: Annotated[str, Field(max_length=JOB_MODEL_FIELD_MAX_LENGTH)] | None = None


class JobOut(_StrictModel):
    """任务响应模型：15 个字段与 ``jobs`` 表一一对应。

    时间字段为 ``str``：原样保留存库的 UTC ISO 8601 毫秒字符串（``+00:00`` 结尾），
    不在响应模型层做时区转换或重新格式化。
    """

    id: str
    type: str
    status: JobStatus
    attempts: int
    payload_ref: str | None
    result_ref: str | None
    error: str | None
    model: str | None
    prompt_version: str | None
    tokens: int
    idempotency_key: str | None
    created_at: str
    started_at: str | None
    finished_at: str | None
    updated_at: str


class JobListOut(_StrictModel):
    """任务列表（``id`` 升序游标分页）：``next_cursor`` 为末页时是 ``None``；
    ``total`` 为过滤后的任务总数（不受分页影响）。"""

    items: list[JobOut]
    next_cursor: str | None = None
    total: int = Field(default=0, ge=0)


__all__ = [
    "JOB_IDEMPOTENCY_KEY_MAX_LENGTH",
    "JOB_MODEL_FIELD_MAX_LENGTH",
    "JOB_PAYLOAD_REF_MAX_LENGTH",
    "JOB_TYPE_MAX_LENGTH",
    "JobCreate",
    "JobListOut",
    "JobOut",
    "JobStatus",
]

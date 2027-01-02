"""S3 运维（备份 HTTP / 打印任务与模板）的 Pydantic v2 严格模型。"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.s3_ops.backups import BACKUP_ID_PATTERN, TARGET_NAME_PATTERN

#: 备份 ID：服务端生成的固定格式（``q1-backup-YYYYMMDDTHHMMSSffffffZ``，可带 ``-N`` 后缀）。
BackupId = Annotated[
    str,
    StringConstraints(pattern=BACKUP_ID_PATTERN, min_length=1, max_length=48),
]
#: 恢复目标名：单段安全字符（字母/数字/下划线/连字符），不允许路径分隔符或点。
TargetName = Annotated[
    str,
    StringConstraints(pattern=TARGET_NAME_PATTERN, min_length=1, max_length=64),
]


class _StrictModel(BaseModel):
    """严格模型基类：``extra="forbid"`` 拒绝一切未知字段。"""

    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------------
# 备份 HTTP
# ---------------------------------------------------------------------------


class BackupDbOut(_StrictModel):
    """备份 manifest 的数据库摘要。"""

    size_bytes: int
    sha256: str
    schema_migrations: list[int]


class BackupSummaryOut(_StrictModel):
    """备份 manifest 安全摘要（不含 blob 明细、绝对路径或用户数据）。"""

    format: str
    created_at: str
    app_version: str
    db: BackupDbOut
    files_count: int
    files_size_bytes: int
    counts: dict[str, int]


class BackupCreateOut(_StrictModel):
    """创建备份响应（201）：ID、本地文件名、大小、SHA-256 与校验结果。"""

    id: str
    filename: str
    size_bytes: int
    sha256: str
    created_at: str
    verified: bool
    manifest: BackupSummaryOut


class BackupListItem(_StrictModel):
    """备份列表项（只含元数据，不含路径或内容）。"""

    id: str
    filename: str
    size_bytes: int
    created_at: str


class BackupListOut(_StrictModel):
    """备份列表（按 ID 升序、游标分页）；``total`` 为合法备份总数（不受分页影响）。"""

    items: list[BackupListItem]
    next_cursor: str | None = None
    total: int = Field(default=0, ge=0)


class BackupVerifyRequest(_StrictModel):
    """校验备份请求体。"""

    id: BackupId


class BackupVerifyOut(_StrictModel):
    """校验备份响应：损坏/篡改时 ``valid=false`` 并给出稳定错误码。"""

    id: str
    valid: bool
    error_code: str | None
    message: str | None
    manifest: BackupSummaryOut | None


class BackupRestoreRequest(_StrictModel):
    """恢复备份请求体：必须带确认短语 ``RESTORE`` 与可选单段目标名。"""

    id: BackupId
    confirm: Annotated[str, Field(max_length=32)]
    target_name: TargetName | None = None


class BackupRestoreOut(_StrictModel):
    """恢复备份响应：恢复到受控恢复目录内目标子目录的结果摘要（不含路径）。"""

    backup_id: str
    restored: bool
    target_name: str
    db_sha256: str
    files_count: int
    counts: dict[str, int]
    verified: bool


# ---------------------------------------------------------------------------
# 打印任务与模板
# ---------------------------------------------------------------------------


class PrintTarget(StrEnum):
    """打印目标：58mm 热敏位图模拟器 / A4 模板。"""

    THERMAL_58 = "thermal_58"
    A4 = "a4"


class PrintJobStatus(StrEnum):
    """打印任务状态（与 ``print_jobs.status`` CHECK 一致）。"""

    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


class PrintTemplateOut(_StrictModel):
    """内置打印模板摘要。"""

    id: str
    name: str
    description: str
    targets: list[PrintTarget]


class PrintTemplateListOut(_StrictModel):
    """内置打印模板列表。"""

    items: list[PrintTemplateOut]


class PrintPreviewRequest(_StrictModel):
    """无状态渲染预览请求。"""

    template_id: Annotated[str, Field(min_length=1, max_length=64)]
    target: PrintTarget
    payload: dict[str, Any] = Field(default_factory=dict)


class PrintPreviewOut(_StrictModel):
    """无状态渲染预览结果（按 target 填充对应字段；其余为 null）。"""

    template_id: str
    target: PrintTarget
    content_type: str
    byte_size: int
    sha256: str
    width_dots: int | None = None
    height_dots: int | None = None
    lines: list[str] | None = None
    escpos_base64: str | None = None
    png_base64: str | None = None
    html: str | None = None
    renderer: str | None = None
    pdf_browser_available: bool | None = None


class PrintJobCreate(_StrictModel):
    """创建打印任务请求体（可选幂等键；按创建者唯一）。"""

    template_id: Annotated[str, Field(min_length=1, max_length=64)]
    target: PrintTarget
    payload: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: Annotated[str, Field(min_length=1, max_length=200)] | None = None


class PrintJobOut(_StrictModel):
    """打印任务完整模型（含 payload 与渲染结果；仅创建者或 admin 可读）。"""

    id: str
    template_id: str
    target: PrintTarget
    status: PrintJobStatus
    payload: dict[str, Any]
    result: dict[str, Any] | None
    error: str | None
    idempotency_key: str | None
    created_by: str
    created_at: str
    started_at: str | None
    finished_at: str | None
    updated_at: str


class PrintJobListItem(_StrictModel):
    """打印任务列表项（不含 payload/result 大字段）。"""

    id: str
    template_id: str
    target: PrintTarget
    status: PrintJobStatus
    error: str | None
    idempotency_key: str | None
    created_by: str
    created_at: str
    started_at: str | None
    finished_at: str | None
    updated_at: str


class PrintJobListOut(_StrictModel):
    """打印任务列表（id 升序、游标分页）；``total`` 为当前身份可见且满足过滤条件的任务总数。"""

    items: list[PrintJobListItem]
    next_cursor: str | None = None
    total: int = Field(default=0, ge=0)


__all__ = [
    "BackupCreateOut",
    "BackupDbOut",
    "BackupId",
    "BackupListItem",
    "BackupListOut",
    "BackupRestoreOut",
    "BackupRestoreRequest",
    "BackupSummaryOut",
    "BackupVerifyOut",
    "BackupVerifyRequest",
    "PrintJobCreate",
    "PrintJobListItem",
    "PrintJobListOut",
    "PrintJobOut",
    "PrintJobStatus",
    "PrintPreviewOut",
    "PrintPreviewRequest",
    "PrintTarget",
    "PrintTemplateListOut",
    "PrintTemplateOut",
    "TargetName",
]

"""S3 运维 HTTP 路由：本地备份/恢复（仅 admin）与打印任务/模板基础。

路由清单（完整路径含 ``/api/v1`` 前缀）::

    POST /backups               201       创建本地备份并立即校验（仅 admin）
    GET  /backups               200       列出本地备份元数据（仅 admin）
    POST /backups/verify        200       校验指定备份（仅 admin；损坏仍 200 + valid=false）
    POST /backups/restore       200       恢复到受控恢复目录（仅 admin，需 confirm=RESTORE）

    GET  /print/templates       200       列出内置打印模板（公开）
    POST /print/preview         200       无状态渲染预览（Bearer）
    POST /print/jobs            201/200   创建打印任务（Bearer；按创建者 + 幂等键）
    GET  /print/jobs            200       列出打印任务摘要（Bearer；member 仅见自己）
    GET  /print/jobs/{job_id}   200/404   任务详情（Bearer；创建者或 admin）
    POST /print/jobs/{job_id}/render  200/404/409  模拟渲染（Bearer；创建者或 admin）
    POST /print/jobs/{job_id}/cancel  200/404/409  取消未渲染任务（Bearer；创建者或 admin）

备份文件只存在本地 ``<db_path.parent>/backups``，恢复只写入
``<db_path.parent>/restore/<target_name>``；响应不返回绝对路径、整库内容或密钥。
打印渲染不连接真实硬件：58mm 热敏输出 ESC/POS 字节（base64）与 1-bit 位图 PNG，
A4 输出自包含 HTML，可选调用本机 Chromium/Edge 生成 PDF（不可用时不伪造成功）。
错误响应统一 ``{"error": {"code", "message", "details"}}``。
"""

from __future__ import annotations

import sqlite3
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response

from app.config import Settings
from app.deps import get_current_user, get_db
from app.errors import AppError, ConflictError, ForbiddenError, NotFoundError, UnprocessableError
from app.repositories import s3_ops as repo
from app.s3_ops import backups, templates
from app.s3_ops.templates import TemplateError
from app.schemas.s3_ops import (
    BackupCreateOut,
    BackupListItem,
    BackupListOut,
    BackupRestoreOut,
    BackupRestoreRequest,
    BackupVerifyOut,
    BackupVerifyRequest,
    PrintJobCreate,
    PrintJobListItem,
    PrintJobListOut,
    PrintJobOut,
    PrintJobStatus,
    PrintPreviewOut,
    PrintPreviewRequest,
    PrintTarget,
    PrintTemplateListOut,
    PrintTemplateOut,
)

router = APIRouter()

_PRINT_JOB_NOT_FOUND_MESSAGE = "Print job not found"
_PRINT_JOB_NOT_RENDERABLE_MESSAGE = "Print job cannot be rendered in its current status"
_ADMIN_REQUIRED_MESSAGE = "Admin role required"
_PAYLOAD_REASONS: frozenset[str] = frozenset(
    {
        "payload_not_object",
        "unknown_field",
        "field_too_long",
        "payload_too_large",
        "payload_not_json",
    }
)
_LIST_FIELDS: tuple[str, ...] = tuple(PrintJobListItem.model_fields)


def _settings(request: Request) -> Settings:
    """取当前应用的 ``Settings``（由 ``create_app()`` 绑定）；缺失时抛 ``RuntimeError``。"""
    settings = getattr(request.app.state, "settings", None)
    if not isinstance(settings, Settings):
        raise RuntimeError("服务端配置尚未初始化")
    return settings


def require_admin(
    user: Annotated[dict[str, object], Depends(get_current_user)],
) -> dict[str, object]:
    """管理员依赖：先经 Bearer 会话认证（401），角色不是 admin 则 403 ``FORBIDDEN``。"""
    if user.get("role") != "admin":
        raise ForbiddenError("FORBIDDEN", _ADMIN_REQUIRED_MESSAGE)
    return user


AdminUser = Annotated[dict[str, object], Depends(require_admin)]
CurrentUser = Annotated[dict[str, object], Depends(get_current_user)]


# ---------------------------------------------------------------------------
# 备份 / 恢复（仅 admin）
# ---------------------------------------------------------------------------


@router.post(
    "/backups",
    status_code=201,
    response_model=BackupCreateOut,
    tags=["backups"],
    summary="创建本地备份（仅 admin）",
)
def create_backup_route(request: Request, admin: AdminUser) -> BackupCreateOut:
    """创建 SQLite + 资产目录的一致备份并立即校验；只返回元数据与 manifest 摘要。"""
    del admin
    return BackupCreateOut.model_validate(backups.create_backup_file(_settings(request)))


@router.get(
    "/backups",
    response_model=BackupListOut,
    tags=["backups"],
    summary="列出本地备份（仅 admin）",
)
def list_backups_route(
    request: Request,
    admin: AdminUser,
    limit: Annotated[int, Query(ge=1, le=200, description="每页条数（1..200，默认 50）")] = 50,
    cursor: Annotated[
        str | None, Query(max_length=128, description="上一页返回的 next_cursor")
    ] = None,
) -> BackupListOut:
    """列出本地备份目录中的合法备份（按备份 ID 升序、游标分页；不返回路径）。"""
    del admin
    rows, next_cursor, total = backups.list_backups(_settings(request), limit=limit, cursor=cursor)
    return BackupListOut(
        items=[BackupListItem.model_validate(row) for row in rows],
        next_cursor=next_cursor,
        total=total,
    )


@router.post(
    "/backups/verify",
    response_model=BackupVerifyOut,
    tags=["backups"],
    summary="校验本地备份（仅 admin）",
)
def verify_backup_route(
    body: BackupVerifyRequest, request: Request, admin: AdminUser
) -> BackupVerifyOut:
    """校验指定备份；备份不存在 404 ``BACKUP_NOT_FOUND``；包损坏返回 200 + ``valid=false``。"""
    del admin
    return BackupVerifyOut.model_validate(backups.verify_backup_file(_settings(request), body.id))


@router.post(
    "/backups/restore",
    response_model=BackupRestoreOut,
    tags=["backups"],
    summary="恢复本地备份到受控恢复目录（仅 admin，需确认短语）",
)
def restore_backup_route(
    body: BackupRestoreRequest, request: Request, admin: AdminUser
) -> BackupRestoreOut:
    """校验并恢复到 ``<db_path.parent>/restore/<target_name>``；绝不覆盖运行库。"""
    del admin
    return BackupRestoreOut.model_validate(
        backups.restore_backup_file(_settings(request), body.id, body.confirm, body.target_name)
    )


# ---------------------------------------------------------------------------
# 打印模板 / 预览
# ---------------------------------------------------------------------------


def _template_error(exc: TemplateError) -> AppError:
    """把模板/payload 校验错误映射为稳定错误码（details 只含安全 short reason）。"""
    if exc.reason == "template_not_found":
        return UnprocessableError("PRINT_TEMPLATE_NOT_FOUND", "Print template not found")
    if exc.reason == "unsupported_target":
        return UnprocessableError(
            "PRINT_TARGET_UNSUPPORTED", "Print target is not supported by this template"
        )
    return UnprocessableError(
        "PRINT_PAYLOAD_INVALID", "Print payload is invalid", {"reason": exc.reason}
    )


def _render_error_code(exc: TemplateError) -> str:
    """把渲染期间的模板错误压缩为安全短码（写入 print_jobs.error，不回显内容）。"""
    if exc.reason == "template_not_found":
        return "template_not_found"
    if exc.reason == "unsupported_target":
        return "unsupported_target"
    if exc.reason in _PAYLOAD_REASONS or exc.reason.startswith("field:"):
        return "payload_invalid"
    return "render_error"


@router.get(
    "/print/templates",
    response_model=PrintTemplateListOut,
    tags=["print"],
    summary="列出内置打印模板",
)
def list_print_templates_route() -> PrintTemplateListOut:
    """列出内置模板摘要（公开；不含任何用户数据）。"""
    return PrintTemplateListOut(
        items=[PrintTemplateOut.model_validate(item) for item in templates.list_templates()]
    )


@router.post(
    "/print/preview",
    response_model=PrintPreviewOut,
    tags=["print"],
    summary="无状态渲染预览（Bearer）",
)
def preview_print_route(body: PrintPreviewRequest, user: CurrentUser) -> PrintPreviewOut:
    """渲染预览：热敏返回位图/ESC-POS/PNG，A4 返回 HTML；不写库、不接硬件。"""
    del user
    try:
        result = templates.preview(body.template_id, body.target.value, body.payload)
    except TemplateError as exc:
        raise _template_error(exc) from exc
    return PrintPreviewOut.model_validate(result)


# ---------------------------------------------------------------------------
# 打印任务
# ---------------------------------------------------------------------------


def _job_not_found() -> NotFoundError:
    return NotFoundError("PRINT_JOB_NOT_FOUND", _PRINT_JOB_NOT_FOUND_MESSAGE)


def _list_item(row: dict[str, Any]) -> PrintJobListItem:
    return PrintJobListItem.model_validate({key: row[key] for key in _LIST_FIELDS})


@router.post(
    "/print/jobs",
    status_code=201,
    response_model=PrintJobOut,
    tags=["print"],
    summary="创建打印任务（支持幂等键）",
)
def create_print_job_route(
    body: PrintJobCreate,
    response: Response,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    user: CurrentUser,
) -> PrintJobOut:
    """创建打印任务：新建 201；同一用户相同 ``idempotency_key`` 命中返回 200 已有任务。"""
    try:
        templates.ensure_target(body.template_id, body.target.value)
        templates.validate_payload(body.template_id, body.payload)
    except TemplateError as exc:
        raise _template_error(exc) from exc
    row, created = repo.create_print_job(
        db,
        user_id=str(user["id"]),
        template_id=body.template_id,
        target=body.target.value,
        payload=body.payload,
        idempotency_key=body.idempotency_key,
    )
    response.status_code = 201 if created else 200
    return PrintJobOut.model_validate(row)


@router.get(
    "/print/jobs",
    response_model=PrintJobListOut,
    tags=["print"],
    summary="列出打印任务",
)
def list_print_jobs_route(
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    user: CurrentUser,
    status: Annotated[PrintJobStatus | None, Query(description="按状态过滤")] = None,
    template_id: Annotated[str | None, Query(max_length=64, description="按模板 ID 过滤")] = None,
    target: Annotated[PrintTarget | None, Query(description="按打印目标过滤")] = None,
    limit: Annotated[int, Query(ge=1, le=200, description="每页条数（1..200，默认 50）")] = 50,
    cursor: Annotated[
        str | None, Query(max_length=128, description="上一页返回的 next_cursor")
    ] = None,
) -> PrintJobListOut:
    """列出打印任务摘要（id 升序、游标分页）；member 只看到自己创建的任务。"""
    rows, next_cursor, total = repo.list_print_jobs(
        db,
        user_id=str(user["id"]),
        is_admin=user.get("role") == "admin",
        status=status.value if status is not None else None,
        template_id=template_id,
        target=target.value if target is not None else None,
        limit=limit,
        cursor=cursor,
    )
    return PrintJobListOut(
        items=[_list_item(row) for row in rows], next_cursor=next_cursor, total=total
    )


@router.get(
    "/print/jobs/{job_id}",
    response_model=PrintJobOut,
    tags=["print"],
    summary="获取打印任务详情",
)
def get_print_job_route(
    job_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    user: CurrentUser,
) -> PrintJobOut:
    """获取任务详情（含 payload 与渲染结果）；不存在或不可见统一 404。"""
    row = repo.get_print_job_for_user(
        db, job_id, user_id=str(user["id"]), is_admin=user.get("role") == "admin"
    )
    if row is None:
        raise _job_not_found()
    return PrintJobOut.model_validate(row)


@router.post(
    "/print/jobs/{job_id}/render",
    response_model=PrintJobOut,
    tags=["print"],
    summary="模拟渲染打印任务",
)
def render_print_job_route(
    job_id: str,
    request: Request,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    user: CurrentUser,
    pdf: Annotated[
        bool,
        Query(description="A4 任务是否同时生成本地 PDF（需本机 Chromium/Edge）"),
    ] = False,
) -> PrintJobOut:
    """执行模拟渲染：``queued``/``failed`` → ``done``（或 ``failed``）；已完成幂等返回。

    热敏结果含 384px 位图 ESC/POS（base64）、PNG 预览与文本行；A4 结果含自包含 HTML
    与 PDF 能力/生成结果。不连接真实硬件。已取消/渲染中的任务 409
    ``PRINT_JOB_NOT_RENDERABLE``。
    """
    user_id = str(user["id"])
    is_admin = user.get("role") == "admin"
    job = repo.get_print_job_for_user(db, job_id, user_id=user_id, is_admin=is_admin)
    if job is None:
        raise _job_not_found()
    if job["status"] == "done":
        return PrintJobOut.model_validate(job)
    if job["status"] in ("cancelled", "running"):
        raise ConflictError("PRINT_JOB_NOT_RENDERABLE", _PRINT_JOB_NOT_RENDERABLE_MESSAGE)
    settings = _settings(request)
    result_payload: dict[str, Any] | None = None
    error_code = "render_error"
    try:
        pdf_out = None
        if pdf and job["target"] == templates.TARGET_A4:
            out_dir = settings.db_path.parent / "print_out"
            out_dir.mkdir(parents=True, exist_ok=True)
            pdf_out = out_dir / f"{job['id']}.pdf"
        result_payload = templates.render_job_result(
            str(job["template_id"]),
            str(job["target"]),
            job["payload"],
            generate_pdf=pdf,
            pdf_out=pdf_out,
        )
    except TemplateError as exc:
        error_code = _render_error_code(exc)
    except Exception:
        error_code = "render_error"
    row = repo.finish_print_job(
        db,
        job_id,
        user_id=user_id,
        is_admin=is_admin,
        result=result_payload,
        error=error_code,
    )
    if row is None:
        raise _job_not_found()
    if row["status"] == "cancelled":
        raise ConflictError("PRINT_JOB_NOT_RENDERABLE", _PRINT_JOB_NOT_RENDERABLE_MESSAGE)
    return PrintJobOut.model_validate(row)


@router.post(
    "/print/jobs/{job_id}/cancel",
    response_model=PrintJobOut,
    tags=["print"],
    summary="取消未渲染的打印任务",
)
def cancel_print_job_route(
    job_id: str,
    db: Annotated[sqlite3.Connection, Depends(get_db)],
    user: CurrentUser,
) -> PrintJobOut:
    """取消任务：``queued`` → ``cancelled``；已取消幂等 200；已完成/失败 409。"""
    row = repo.cancel_print_job(
        db, job_id, user_id=str(user["id"]), is_admin=user.get("role") == "admin"
    )
    if row is None:
        raise _job_not_found()
    return PrintJobOut.model_validate(row)


__all__ = ["router"]

"""录入管线的常驻 worker handler：``make_ingest_handlers(settings)``。

``"ingest.recognize"`` handler 为同步函数：``ctx.payload_ref`` 为页面 ID，调用
:func:`app.repositories.ingest.recognize_page` 完成识别（单事务写任务记录、条目并推进
页面/批次状态），返回 ``JobResult(result_ref=f"ingest_page:{page_id}", tokens=0)``。
识别失败时 ``recognize_page`` 先提交页面/任务的失败状态再抛 500 ``RECOGNITION_FAILED``；
常驻 worker 按自身重试策略处理该异常（失败信息由 worker 脱敏记录）。
"""

from __future__ import annotations

from app.config import Settings
from app.repositories import ingest as repo
from app.worker import Handler, JobContext, JobResult

#: 识别任务类型（与 :data:`app.repositories.ingest.RECOGNIZE_JOB_TYPE` 一致）。
RECOGNIZE_JOB_TYPE: str = repo.RECOGNIZE_JOB_TYPE


def make_ingest_handlers(settings: Settings) -> dict[str, Handler]:
    """返回录入管线的 handler 映射（供 :class:`app.worker.JobWorker` 注册）。

    参数:
        settings: 服务端配置；识别时用 ``settings.files_dir`` 读取内容寻址资产。
    """

    def handle_recognize(ctx: JobContext) -> JobResult:
        """处理 ``ingest.recognize``：``ctx.payload_ref`` 为页面 ID。"""
        page_id = ctx.payload_ref
        if not isinstance(page_id, str) or not page_id:
            raise ValueError("ingest.recognize job requires payload_ref")
        repo.recognize_page(ctx.conn, page_id, settings)
        return JobResult(result_ref=f"ingest_page:{page_id}", tokens=0)

    return {RECOGNIZE_JOB_TYPE: handle_recognize}


__all__ = ["RECOGNIZE_JOB_TYPE", "make_ingest_handlers"]

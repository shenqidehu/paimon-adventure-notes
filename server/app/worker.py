"""SQLite ``jobs`` 表的 asyncio worker 骨架（无第三方依赖，不接入真实 AI/OCR）。

职责
----
:class:`JobWorker` 每次 :meth:`JobWorker.run_once` 新建一个 SQLite 连接（``connect`` +
幂等 ``apply_migrations``），用仓储 :func:`app.repositories.jobs.claim_next_job` 在单个
``BEGIN IMMEDIATE`` 事务内原子认领一个 ``queued`` 任务（按 ``created_at``、``id`` 升序），
调用对应类型的 handler，并按结果写回状态：

- **成功**：handler 返回 ``None``（``result_ref=None``、``tokens=0``）、``str``
  （作为 ``result_ref``）或 :class:`JobResult`（``result_ref`` + ``tokens``）；支持同步
  函数与 ``async def`` 函数（返回值 ``inspect.isawaitable`` 时 ``await``）。成功调用
  :func:`app.repositories.jobs.mark_done`（仅当任务仍为 ``running`` 时生效；执行期间被
  取消的任务保持 ``cancelled``，不写 ``result_ref``/``tokens``），并把 ``error`` 置为 NULL
  （清空此前失败尝试留下的错误信息），回读后返回任务字典。
- **失败**：handler 抛出 ``Exception``（不含 ``asyncio.CancelledError`` 等
  ``BaseException``），或返回了不符合约定的类型/非法 ``tokens``（含超出 SQLite INTEGER
  范围 ``0..2**63 - 1`` 的值，避免绑定时 ``OverflowError``）。``error`` 只记录
  ``"异常类型: 脱敏后的消息"`` 并截断到 :data:`ERROR_MAX_LENGTH`（500）字符：消息先经
  :func:`_sanitize_message` 基本脱敏（凭据键值、Windows 盘符路径、常见 Unix 绝对路径
  替换为 ``***``），不写堆栈、不写路径或密钥。调用
  :func:`app.repositories.jobs.mark_failed_attempt`：``attempts <
  max_attempts`` 时任务回 ``queued``，随后 ``await sleep(backoff_base_s * 2 ** (attempt - 1))``
  （第 1 次失败后 ``base``、第 2 次 ``2*base``、……）；达到 ``max_attempts`` 时任务置
  ``failed``、不 sleep。任务在执行期间被取消则保持 ``cancelled``、不 sleep。
- **未知类型**：没有注册 handler 时按失败处理，``error = f"Unknown job type: {type}"``，
  同样走退避与最大尝试次数逻辑。

``sleep`` 可注入（默认 ``asyncio.sleep``），测试用 fake sleep 记录退避序列；退避在
worker 进程内 ``await`` 实现，不写数据库列（``jobs`` 表没有 ``available_at``）。

:meth:`JobWorker.run_forever` 循环调用 :meth:`JobWorker.run_once`：每轮先检查
``stop_event``，空队列时 ``await self._sleep(poll_interval_s)``；有任务时连续处理。

并发：多个 worker（各自连接）同时认领同一 DB 时，``claim_next_job`` 的
``BEGIN IMMEDIATE`` 写锁使“选行 + 改状态”串行化，同一任务恰被一个 worker 认领。
同进程多线程 ``run_once`` 的 ``connect`` + ``apply_migrations`` 由模块级锁
:data:`_MIGRATION_LOCK` 串行化（覆盖首次 ``PRAGMA journal_mode=WAL`` 竞争）；锁在认领
与执行 handler 之前释放，不串行化 handler。跨进程首次并发迁移/首次 WAL 竞争仍属 D3
登记的基础层缺陷，不在本骨架保证范围内。

S1 骨架不保证 exactly-once 执行：handler 失败重试可能重复执行，只保证认领原子与状态机；
``asyncio.CancelledError`` 不转为失败尝试，直接向外传播（任务保持 ``running``，本骨架
不自动回收，属于已登记限制）。
"""

from __future__ import annotations

import asyncio
import inspect
import math
import os
import re
import sqlite3
import threading
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

from app.db import apply_migrations, connect
from app.repositories.jobs import DEFAULT_MAX_ATTEMPTS as _REPO_DEFAULT_MAX_ATTEMPTS
from app.repositories.jobs import (
    MAX_SQLITE_INTEGER,
    claim_next_job,
    get_job,
    is_cancelled,
    mark_done,
    mark_failed_attempt,
    now_utc_iso,
)
from app.schemas.jobs import JobStatus

#: ``jobs.error`` 的最大长度（字符）：worker 写入前截断，只保留异常类型与消息。
ERROR_MAX_LENGTH: int = 500
#: 默认最大尝试次数（与 :func:`app.repositories.jobs.mark_failed_attempt` 默认一致）。
DEFAULT_MAX_ATTEMPTS: int = _REPO_DEFAULT_MAX_ATTEMPTS
#: 默认退避基数（秒）：第 n 次失败后等待 ``base * 2 ** (n - 1)``。
DEFAULT_BACKOFF_BASE_S: float = 0.5
#: ``run_forever`` 空队列时的默认轮询间隔（秒）。
DEFAULT_POLL_INTERVAL_S: float = 0.5
#: 内置默认 handler 的任务类型。
DEFAULT_HANDLER_TYPE: str = "noop"

#: 同进程多线程 ``run_once`` 的 ``connect`` + ``apply_migrations`` 串行化（覆盖首次 WAL
#: PRAGMA 竞争）；只在建连/迁移期间持有，认领与执行 handler 在锁外；不覆盖跨进程并发。
_MIGRATION_LOCK = threading.Lock()


@dataclass
class JobContext:
    """传给 handler 的只读任务上下文（由 worker 在认领后构造）。

    属性:
        job_id: 任务 ID。
        type: 任务类型（与 ``jobs.type`` 一致）。
        attempt: 本次尝试序号，从 1 开始，等于认领后的 ``jobs.attempts``。
        payload_ref: 入队时记录的载荷引用（可为 None）。
        conn: worker 本次使用的 SQLite 连接；handler 可只读查询，也可配合
            :func:`app.repositories.jobs.cancel_job` 等协作式取消；不要在 handler 内
            关闭连接或开启未结束的事务（worker 之后还要写回状态）。
    """

    job_id: str
    type: str
    attempt: int
    payload_ref: str | None
    conn: sqlite3.Connection

    def is_cancelled(self) -> bool:
        """返回任务当前是否已被取消（``jobs.status == 'cancelled'``）。

        仅在 handler 执行期间（worker 关闭连接之前）可用；handler 返回后再访问
        ``ctx.conn`` 会因连接已关闭而抛 ``sqlite3.ProgrammingError``。
        """
        return is_cancelled(self.conn, self.job_id)


@dataclass
class JobResult:
    """handler 的显式执行结果：结果引用与 token 用量（默认 ``None`` / 0）。"""

    result_ref: str | None = None
    tokens: int = 0


#: handler 约定：接收 :class:`JobContext`，返回 ``None`` / ``str`` / :class:`JobResult`，
#: 同步函数或 ``async def``（返回 awaitable）均可。
Handler = Callable[
    [JobContext],
    JobResult | str | None | Awaitable[JobResult | str | None],
]
#: 可注入的异步 sleep 函数类型。
SleepFn = Callable[[float], Awaitable[None]]


def _noop_handler(ctx: JobContext) -> JobResult:
    """内置 ``noop`` handler：不执行真实工作，返回固定结果 ``noop:ok``、tokens 0。"""
    return JobResult(result_ref="noop:ok", tokens=0)


def _coerce_job_result(outcome: object) -> JobResult:
    """把 handler 返回值规范化为 :class:`JobResult`；不符合约定时抛异常（按失败处理）。

    - ``None`` → ``JobResult(result_ref=None, tokens=0)``；
    - ``str`` → ``JobResult(result_ref=outcome, tokens=0)``；
    - :class:`JobResult` → 校验 ``result_ref`` 为 str/None、``tokens`` 为 ``0..2**63 - 1``
      的 int（拒绝 bool、非 int、负值与超过 SQLite INTEGER 上限的值，避免绑定时
      ``OverflowError``）；
    - 其他类型 → ``TypeError``。
    """
    if outcome is None:
        return JobResult()
    if isinstance(outcome, JobResult):
        if outcome.result_ref is not None and not isinstance(outcome.result_ref, str):
            raise TypeError("JobResult.result_ref must be a str or None")
        if (
            isinstance(outcome.tokens, bool)
            or not isinstance(outcome.tokens, int)
            or outcome.tokens < 0
            or outcome.tokens > MAX_SQLITE_INTEGER
        ):
            raise ValueError("JobResult.tokens must be an integer between 0 and 2**63 - 1")
        return outcome
    if isinstance(outcome, str):
        return JobResult(result_ref=outcome)
    raise TypeError(f"Unsupported handler return type: {type(outcome).__name__}")


#: 脱敏后的占位文本。
_REDACTED: str = "***"

#: 凭据键值：键名（大小写不敏感）+ ``=``/``:`` 分隔 + 可选 ``Bearer``/``Basic`` 前缀 + 值；
#: 值替换为 ``***``，保留键名与分隔符，便于从 error 看出是哪个字段被脱敏。
_SENSITIVE_ASSIGNMENT_RE = re.compile(
    r"(?i)(?<![A-Za-z0-9_])(authorization|access_token|refresh_token|id_token|token|"
    r"api[_-]?key|password|passwd|client_secret|api_secret|secret_key|secret)"
    r"(?![A-Za-z0-9_])(\s*[:=]\s*)(?:(?:Bearer|Basic)\s+)?"
    r"(?:\"[^\"]*\"|'[^']*'|[^\s\"'&,;]+)"
)

#: Windows 盘符路径（``C:\...`` 或 ``C:/...``）：从盘符替换到空白/引号/常见分隔标点为止。
_WINDOWS_PATH_RE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:[\\/][^\s\"'<>|?*,;)\]}]*")

#: 常见 Unix 绝对路径前缀（``/home``、``/tmp``、``/var``、``/etc`` 等）及其后续路径段；
#: 要求前缀后是 ``/`` 或非路径字符，避免误伤 ``/tmpfile`` 之类的普通词。
_UNIX_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_])/(?:home|tmp|var|etc|usr|root|opt|srv|mnt|media|proc|sys|dev|bin|"
    r"sbin|run|boot|lib|lib64|private|Users|workspace)"
    r"(?:/[^\s\"'<>|?*,;)\]}]*|(?![A-Za-z0-9_.-]))"
)


def _sanitize_message(message: str) -> str:
    """对异常消息做基本脱敏（写入 ``jobs.error`` 前使用；不改变异常类型名）。

    顺序：先把凭据键值（``token``/``access_token``/``api_key``/``password``/``secret``/
    ``authorization`` 等的 ``=`` 或 ``:`` 赋值，含 ``Bearer``/``Basic`` 前缀）的值替换为
    ``***``；再把 Windows 盘符路径（``C:\\...``/``C:/...``）与常见 Unix 绝对路径前缀
    （``/home``、``/tmp``、``/var``、``/etc``、``/usr``、``/root``、``/opt`` 等及其后续
    路径段）替换为 ``***``。普通消息（如 ``boom``、``ratio 1/2``）原样保留。

    这是基本脱敏而非完备的 DLP：不含盘符的相对路径、带空格的 Windows 路径后段、非上述
    前缀的 Unix 路径、其它格式的密钥不会全部覆盖；worker 不记录堆栈，handler 也不应把
    密钥放进异常消息。
    """
    sanitized = _SENSITIVE_ASSIGNMENT_RE.sub(r"\1\2***", message)
    sanitized = _WINDOWS_PATH_RE.sub(_REDACTED, sanitized)
    return _UNIX_PATH_RE.sub(_REDACTED, sanitized)


def _format_exception(exc: BaseException) -> str:
    """把异常格式化为 ``"类型名: 脱敏后的消息"`` 并截断到 :data:`ERROR_MAX_LENGTH`（不写堆栈）。

    先脱敏、后截断：避免截断把 ``token=SECRET...`` 切成半截值仍写入 ``jobs.error``。
    """
    return f"{type(exc).__name__}: {_sanitize_message(str(exc))}"[:ERROR_MAX_LENGTH]


def _validate_max_attempts(value: object) -> int:
    """校验 ``max_attempts``：必须是 >= 1 的整数（拒绝 bool/float），否则抛 ``ValueError``。"""
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError("max_attempts must be an integer >= 1")
    return value


def _validate_backoff_base(value: object) -> float:
    """校验 ``backoff_base_s``：必须是有限的 >= 0 数值（拒绝 bool/nan/inf），返回 float。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("backoff_base_s must be a finite number >= 0")
    result = float(value)
    if not math.isfinite(result) or result < 0:
        raise ValueError("backoff_base_s must be a finite number >= 0")
    return result


def _validate_poll_interval(value: object) -> float:
    """校验 ``poll_interval_s``：必须是有限的 > 0 数值（拒绝 bool/nan/inf），返回 float。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("poll_interval_s must be a finite number > 0")
    result = float(value)
    if not math.isfinite(result) or result <= 0:
        raise ValueError("poll_interval_s must be a finite number > 0")
    return result


class JobWorker:
    """任务队列 worker：原子认领、执行 handler、失败重试指数退避、协作式取消。

    ``__init__`` 只保存配置与 handler 映射，不连接数据库、不创建文件；每次
    :meth:`run_once` 自行建立连接并在 ``finally`` 中关闭。
    """

    def __init__(
        self,
        db_path: str | os.PathLike[str],
        handlers: Mapping[str, Handler] | None = None,
        *,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
        backoff_base_s: float = DEFAULT_BACKOFF_BASE_S,
        sleep: SleepFn | None = None,
    ) -> None:
        """初始化 worker。

        参数:
            db_path: SQLite 数据库路径（传给 :func:`app.db.connect`）；可以是尚未存在的
                文件，首次 :meth:`run_once` 会应用迁移。
            handlers: 任务类型 → handler 映射；省略（``None``）时只注册内置
                ``{"noop": _noop_handler}``；传入映射时使用其浅拷贝（不自动合并 ``noop``，
                传空映射表示没有任何 handler）。
            max_attempts: 最大尝试次数（>= 1 的整数，默认 3）。
            backoff_base_s: 退避基数秒（有限的 >= 0 数值，默认 0.5）；第 n 次失败后等待
                ``backoff_base_s * 2 ** (n - 1)``。
            sleep: 可注入的异步 sleep（默认 ``asyncio.sleep``）；测试用 fake sleep 记录
                退避与轮询时长。

        异常:
            ``ValueError``：``max_attempts`` 或 ``backoff_base_s`` 非法。
        """
        self.db_path: str | os.PathLike[str] = db_path
        self.max_attempts: int = _validate_max_attempts(max_attempts)
        self.backoff_base_s: float = _validate_backoff_base(backoff_base_s)
        self._handlers: dict[str, Handler] = (
            dict(handlers) if handlers is not None else {DEFAULT_HANDLER_TYPE: _noop_handler}
        )
        self._sleep: SleepFn = sleep if sleep is not None else asyncio.sleep

    def register_handler(self, type: str, handler: Handler) -> None:
        """注册或替换某个任务类型的 handler（``type`` 为任务类型字符串）。"""
        self._handlers[type] = handler

    async def _record_failure(
        self, conn: sqlite3.Connection, job_id: str, error: str, attempt: int
    ) -> dict[str, object] | None:
        """记录一次失败尝试；若任务回到 ``queued`` 则按 ``attempt`` 指数退避后返回回读行。"""
        job = mark_failed_attempt(
            conn,
            job_id,
            error[:ERROR_MAX_LENGTH],
            now_utc_iso(),
            max_attempts=self.max_attempts,
        )
        if job is None:
            return None
        if str(job["status"]) == JobStatus.QUEUED.value:
            delay = self.backoff_base_s * (2 ** (attempt - 1))
            await self._sleep(delay)
        return job

    async def run_once(self) -> dict[str, object] | None:
        """认领并处理至多一个 ``queued`` 任务；无任务时返回 ``None``。

        流程：在模块锁内新建连接并幂等 ``apply_migrations``（``connect`` + 迁移串行化，
        锁在认领/执行前释放）→ ``claim_next_job``（原子认领）→ 无任务返回 ``None``；
        无对应 handler 则按失败处理（``Unknown job type: <type>``）；
        否则构造 :class:`JobContext` 调用 handler（同步或 ``await``）→ 成功 ``mark_done``
        （``error`` 置 NULL）→ 回读返回任务字典；handler 抛 ``Exception``（或返回值不符合
        约定）→ 记录 ``"类型: 脱敏后的消息"``（截断 500 字符）→ ``mark_failed_attempt`` → 任务仍为
        ``queued`` 时 ``await self._sleep(backoff_base_s * 2 ** (attempt - 1))`` → 返回回读
        任务字典。

        返回的是回读后的任务行字典（状态以数据库实际值为准：执行期间被取消的任务保持
        ``cancelled``，不写 ``result_ref``/``tokens``）。``asyncio.CancelledError`` 等
        ``BaseException`` 不转为失败尝试，直接向外传播。连接总在 ``finally`` 中关闭。

        异常:
            ``sqlite3.Error``/``MigrationError``：建立连接、迁移或写回状态时的数据库
                层错误（原样传播；不吞错）。
        """
        with _MIGRATION_LOCK:
            conn = connect(self.db_path)
            try:
                apply_migrations(conn)
            except BaseException:
                conn.close()
                raise
        try:
            job = claim_next_job(conn, now_utc_iso())
            if job is None:
                return None
            job_id = str(job["id"])
            job_type = str(job["type"])
            attempt = int(job["attempts"])
            raw_payload_ref = job.get("payload_ref")
            payload_ref = raw_payload_ref if isinstance(raw_payload_ref, str) else None
            handler = self._handlers.get(job_type)
            if handler is None:
                return await self._record_failure(
                    conn, job_id, f"Unknown job type: {job_type}", attempt
                )
            ctx = JobContext(
                job_id=job_id,
                type=job_type,
                attempt=attempt,
                payload_ref=payload_ref,
                conn=conn,
            )
            try:
                outcome = handler(ctx)
                if inspect.isawaitable(outcome):
                    outcome = await outcome
                result = _coerce_job_result(outcome)
            except Exception as exc:
                # 只记录异常类型名与消息（截断 500 字符）；不记录堆栈、路径或密钥。
                return await self._record_failure(conn, job_id, _format_exception(exc), attempt)
            mark_done(conn, job_id, result.result_ref, result.tokens, now_utc_iso())
            return get_job(conn, job_id)
        finally:
            conn.close()

    async def run_forever(
        self,
        stop_event: asyncio.Event | None = None,
        *,
        poll_interval_s: float = DEFAULT_POLL_INTERVAL_S,
    ) -> None:
        """持续处理任务直到 ``stop_event`` 被 set（或协程被取消）。

        每轮：``stop_event`` 已 set 则返回；否则 ``await self.run_once()``；若返回
        ``None``（队列为空）则 ``await self._sleep(poll_interval_s)``（使用注入的 sleep）。
        有任务时连续处理不额外等待。``stop_event`` 为 ``None`` 时只能靠取消协程退出。

        参数:
            stop_event: 可选的 ``asyncio.Event``；被 set 后在本轮开始时退出循环。
            poll_interval_s: 空队列轮询间隔（有限的 > 0 数值，默认 0.5 秒）。

        异常:
            ``ValueError``：``poll_interval_s`` 不是 > 0 的有限数值。
        """
        interval = _validate_poll_interval(poll_interval_s)
        while True:
            if stop_event is not None and stop_event.is_set():
                return
            job = await self.run_once()
            if job is None:
                await self._sleep(interval)


__all__ = [
    "DEFAULT_BACKOFF_BASE_S",
    "DEFAULT_HANDLER_TYPE",
    "DEFAULT_MAX_ATTEMPTS",
    "DEFAULT_POLL_INTERVAL_S",
    "ERROR_MAX_LENGTH",
    "Handler",
    "JobContext",
    "JobResult",
    "JobWorker",
    "SleepFn",
]

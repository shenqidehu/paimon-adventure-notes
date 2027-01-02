"""服务端 AI 执行的进程内限流与并发上限（按账号 / 按 provider）。

设计
----
- **按账号限流**：每个账号在滑动窗口内最多发起 ``AI_ACCOUNT_RATE_LIMIT``（默认 30）次
  ``/ai/chat`` 请求（窗口 ``AI_ACCOUNT_RATE_WINDOW_S`` = 60 秒）；超出 → 429
  ``AI_RATE_LIMITED``（``details={"retry_after_s": 秒数}``）。
- **按 provider 并发**：每个 provider 同时最多 ``ai_providers.concurrency``（1..64）个
  在途请求；超出 → 429 ``AI_CONCURRENCY_LIMITED``。并发计数用 :class:`threading.Lock`
  保护，获取/释放在 ``try/finally`` 中配对，异常或超时也一定释放。
- 状态挂在应用实例（``app.state.ai_limiters``）上：单进程内生效，多进程/多 worker 部署
  时每个进程各自计数（当前 SQLite 单进程部署足够；如需全局限流应改用共享存储）。
- 常量在本模块与 ``server/README.md`` 中说明；测试可构造 ``AiLimiters(account_limit=...,
  window_s=...)`` 覆盖阈值。
"""

from __future__ import annotations

import threading
import time
from collections import deque

#: 每个账号在窗口内允许的 ``/ai/chat`` 请求次数。
AI_ACCOUNT_RATE_LIMIT: int = 30
#: 账号限流滑动窗口（秒）。
AI_ACCOUNT_RATE_WINDOW_S: float = 60.0
#: 路由未配置 ``max_tokens`` 时，请求级 ``max_tokens`` 的硬上限（更小的请求值保持原值）。
AI_REQUEST_MAX_TOKENS_CAP: int = 4096


class AiLimitExceeded(Exception):
    """内部限流信号：携带 429 错误码、安全短句与 ``details``。"""

    def __init__(
        self,
        code: str,
        message: str,
        retry_after_s: float = 0.0,
    ) -> None:
        super().__init__(code)
        self.status_code = 429
        self.code = code
        self.message = message
        self.retry_after_s = max(0.0, float(retry_after_s))

    @property
    def details(self) -> dict[str, object]:
        details: dict[str, object] = {}
        if self.retry_after_s > 0:
            details["retry_after_s"] = round(self.retry_after_s, 3)
        return details


class AiLimiters:
    """进程内账号滑动窗口限流 + provider 并发计数（线程安全）。"""

    def __init__(
        self,
        *,
        account_limit: int = AI_ACCOUNT_RATE_LIMIT,
        window_s: float = AI_ACCOUNT_RATE_WINDOW_S,
    ) -> None:
        if (
            isinstance(account_limit, bool)
            or not isinstance(account_limit, int)
            or account_limit < 1
        ):
            raise ValueError("account_limit 必须是正整数")
        if isinstance(window_s, bool) or not isinstance(window_s, (int, float)) or window_s <= 0:
            raise ValueError("window_s 必须是正数")
        self._account_limit = account_limit
        self._window_s = float(window_s)
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = {}
        self._inflight: dict[str, int] = {}

    @property
    def account_limit(self) -> int:
        return self._account_limit

    @property
    def window_s(self) -> float:
        return self._window_s

    def acquire_account(self, account_id: str) -> None:
        """记录一次请求；窗口内已达上限则抛 :class:`AiLimitExceeded`。"""
        now = time.monotonic()
        with self._lock:
            hits = self._hits.get(account_id)
            if hits is None:
                hits = deque()
                self._hits[account_id] = hits
            cutoff = now - self._window_s
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if len(hits) >= self._account_limit:
                retry_after = hits[0] + self._window_s - now
                raise AiLimitExceeded(
                    "AI_RATE_LIMITED",
                    "Too many AI requests for this account",
                    retry_after,
                )
            hits.append(now)

    def acquire_provider(self, provider_id: str, concurrency: int) -> None:
        """占用一个 provider 并发槽；已满则抛 :class:`AiLimitExceeded`。"""
        limit = max(1, int(concurrency))
        with self._lock:
            current = self._inflight.get(provider_id, 0)
            if current >= limit:
                raise AiLimitExceeded(
                    "AI_CONCURRENCY_LIMITED",
                    "Too many concurrent AI requests for this provider",
                )
            self._inflight[provider_id] = current + 1

    def release_provider(self, provider_id: str) -> None:
        """释放一个 provider 并发槽（幂等；计数归零时删除键）。"""
        with self._lock:
            current = self._inflight.get(provider_id, 0)
            if current <= 1:
                self._inflight.pop(provider_id, None)
            else:
                self._inflight[provider_id] = current - 1

    def inflight(self, provider_id: str) -> int:
        """当前在途数（测试/诊断用）。"""
        with self._lock:
            return self._inflight.get(provider_id, 0)


def reset_account_window(limiters: AiLimiters, account_id: str) -> None:
    """清空某账号的滑动窗口计数（测试用）。"""
    with limiters._lock:  # noqa: SLF001 - 同模块辅助函数
        limiters._hits.pop(account_id, None)


__all__ = [
    "AI_ACCOUNT_RATE_LIMIT",
    "AI_ACCOUNT_RATE_WINDOW_S",
    "AI_REQUEST_MAX_TOKENS_CAP",
    "AiLimitExceeded",
    "AiLimiters",
    "reset_account_window",
]

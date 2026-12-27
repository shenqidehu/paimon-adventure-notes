"""内容寻址文件存储（CAS）：以 SHA-256 命名、原子落盘、按哈希校验。

布局固定为 ``<root>/sha256/<sha256 前 2 位>/<sha256>``；文件名只来自内容哈希，
不使用任何用户提供的文件名拼路径。``ContentAddressedStore`` 构造时不创建目录，
只有 :meth:`ContentAddressedStore.put_bytes` 实际写入时才创建父目录。

写入流程：在目标同目录创建临时文件（``.tmp-*.part``）→ 写入并 ``fsync`` →
``os.replace`` 原子替换到最终路径；异常时清理临时文件。目标已存在且大小一致时直接
复用（``created=False``）；已存在但大小不一致（疑似损坏）时重新原子写入覆盖。

并发：同进程多线程的 ``put_bytes`` 由模块级锁串行化（判断“已存在”与写入/替换在同一
临界区内）；Windows 上并发替换同一目标可能短暂抛 ``PermissionError``（WinError 5），
替换失败时复查目标是否已由其他写入者就位（同大小则复用），否则短退避重试。
"""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
import threading
import time
from pathlib import Path

#: 合法的 SHA-256 文本形式：64 位小写十六进制。
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

#: 内容寻址目录名（``<root>/sha256/...``）。
_HASH_DIR_NAME = "sha256"

#: 同进程多线程 ``put_bytes`` 的串行化锁（覆盖“检查已存在 → 写临时文件 → 原子替换”）。
_PUT_LOCK = threading.Lock()
#: ``os.replace`` 遇到 ``PermissionError`` 时的最大尝试次数与线性退避基数（秒）。
_REPLACE_ATTEMPTS: int = 6
_REPLACE_BACKOFF_S: float = 0.01


class ContentAddressedStore:
    """以 SHA-256 为键的本地二进制内容存储。

    参数:
        root: 存储根目录（``<root>/sha256/<前 2 位>/<sha256>``）；不需要预先存在。
    """

    def __init__(self, root: Path | str) -> None:
        self.root: Path = Path(root)

    def blob_path(self, sha256: str) -> Path:
        """返回给定哈希对应的 blob 路径；哈希不是 64 位小写十六进制时抛 ``ValueError``。"""
        if not isinstance(sha256, str) or not _SHA256_RE.fullmatch(sha256):
            raise ValueError("sha256 must be 64 lowercase hexadecimal characters")
        return self.root / _HASH_DIR_NAME / sha256[:2] / sha256

    def put_bytes(self, data: bytes) -> dict[str, object]:
        """写入字节并返回 ``{"sha256", "size_bytes", "created"}``（空字节也允许）。

        已存在且大小一致时直接复用（``created=False``）；否则写临时文件后原子替换。
        临时文件与目标同目录，保证 ``os.replace`` 在同一文件系统内原子完成。
        """
        if not isinstance(data, (bytes, bytearray, memoryview)):
            raise TypeError("data must be bytes-like")
        raw = bytes(data)
        digest = hashlib.sha256(raw).hexdigest()
        size = len(raw)
        target = self.blob_path(digest)
        with _PUT_LOCK:
            if _same_size_file(target, size):
                return {"sha256": digest, "size_bytes": size, "created": False}
            target.parent.mkdir(parents=True, exist_ok=True)
            fd, temp_name = tempfile.mkstemp(dir=target.parent, prefix=".tmp-", suffix=".part")
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(raw)
                    handle.flush()
                    os.fsync(handle.fileno())
                created = _replace_blob(temp_name, target, size)
                if not created:
                    # 其他写入者已就位同大小目标：清理本次临时文件并复用已有 blob。
                    try:
                        os.unlink(temp_name)
                    except OSError:
                        pass
            except BaseException:
                try:
                    os.unlink(temp_name)
                except OSError:
                    pass
                raise
        return {"sha256": digest, "size_bytes": size, "created": created}

    def read_bytes(self, sha256: str) -> bytes:
        """读取 blob 原始字节；哈希非法抛 ``ValueError``，文件缺失/不可读抛 ``OSError``。"""
        return self.blob_path(sha256).read_bytes()

    def exists(self, sha256: str) -> bool:
        """判断给定哈希的 blob 文件是否存在（哈希非法抛 ``ValueError``）。"""
        return self.blob_path(sha256).is_file()

    def verify(self, sha256: str) -> bool:
        """重读 blob 并重算 SHA-256，与给定哈希一致返回 ``True``；缺失或损坏返回 ``False``。"""
        path = self.blob_path(sha256)
        return _file_matches(path, sha256)

    def verify_all(self) -> dict[str, int]:
        """校验存储内全部 blob，返回 ``{"checked", "ok", "failed"}`` 计数。

        根目录不存在时返回全 0；忽略隐藏/临时文件（``.`` 开头）；布局或哈希不符的文件
        计入 ``failed``。
        """
        base = self.root / _HASH_DIR_NAME
        checked = 0
        ok = 0
        failed = 0
        if not base.is_dir():
            return {"checked": 0, "ok": 0, "failed": 0}
        for prefix_entry in sorted(base.iterdir()):
            if prefix_entry.name.startswith("."):
                continue
            if not prefix_entry.is_dir():
                checked += 1
                failed += 1
                continue
            for entry in sorted(prefix_entry.iterdir()):
                if entry.name.startswith(".") or not entry.is_file():
                    continue
                checked += 1
                if (
                    _SHA256_RE.fullmatch(entry.name)
                    and entry.name[:2] == prefix_entry.name
                    and _file_matches(entry, entry.name)
                ):
                    ok += 1
                else:
                    failed += 1
        return {"checked": checked, "ok": ok, "failed": failed}


def _file_matches(path: Path, expected_sha256: str) -> bool:
    """重读文件并重算 SHA-256 是否等于 ``expected_sha256``；任何读取失败返回 ``False``。"""
    try:
        raw = path.read_bytes()
    except OSError:
        return False
    return hashlib.sha256(raw).hexdigest() == expected_sha256


def _same_size_file(path: Path, size: int) -> bool:
    """目标是否为普通文件且大小等于 ``size``；读取元数据失败返回 ``False``。"""
    try:
        return path.is_file() and path.stat().st_size == size
    except OSError:
        return False


def _replace_blob(temp_name: str, target: Path, size: int) -> bool:
    """把临时文件原子替换到目标路径，返回是否由本次写入完成替换。

    Windows 上并发替换同一目标可能短暂抛 ``PermissionError``（WinError 5）：先复查目标
    是否已由其他写入者就位（同大小则返回 ``False``，复用已有 blob），否则短退避重试；
    重试用尽仍失败时抛出最后一次异常（临时文件由调用方清理）。
    """
    last_exc: OSError | None = None
    for attempt in range(_REPLACE_ATTEMPTS):
        try:
            os.replace(temp_name, target)
            return True
        except PermissionError as exc:
            last_exc = exc
            if _same_size_file(target, size):
                return False
            time.sleep(_REPLACE_BACKOFF_S * (attempt + 1))
    if _same_size_file(target, size):
        return False
    raise last_exc if last_exc is not None else OSError("blob replace failed")


__all__ = ["ContentAddressedStore"]

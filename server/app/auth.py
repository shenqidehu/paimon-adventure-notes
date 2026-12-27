"""账户/会话的密码学纯函数（仅标准库；不访问数据库，不依赖 FastAPI）。

- 密码哈希：``hashlib.scrypt``，参数 ``n=2**14``、``r=8``、``p=1``、``dklen=32``；
  每个密码使用独立的 16 字节随机盐（``secrets.token_bytes``）。存储格式::

      scrypt$16384$8$1$<salt_b64url>$<hash_b64url>

  两段均为**无填充**的 base64url（字符集 ``[A-Za-z0-9_-]``）。
- 会话令牌：``secrets.token_urlsafe(32)``（约 256 位熵）；数据库只存
  :func:`hash_session_token` 的 SHA-256 hex 摘要，不存明文令牌。
- Bearer 请求头解析：scheme 大小写不敏感，token 去除首尾空白；格式不合法返回
  ``None``（由调用方转成 401，不回显原始头值）。
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import re
import secrets

#: 密码最小长度（字符数；与 ``RegisterRequest.password`` 的 ``min_length`` 一致）。
MIN_PASSWORD_LENGTH: int = 8
#: 密码最大长度（字符数；与 ``RegisterRequest.password`` 的 ``max_length`` 一致）。
MAX_PASSWORD_LENGTH: int = 128

#: scrypt 代价参数（生成新哈希时使用）。
SCRYPT_N: int = 2**14
SCRYPT_R: int = 8
SCRYPT_P: int = 1
#: scrypt 派生密钥长度（字节）。
SCRYPT_DKLEN: int = 32
#: 每个密码的随机盐长度（字节）。
SCRYPT_SALT_BYTES: int = 16

#: 校验存储哈希时允许的 scrypt 参数上限（防止被篡改的 stored 触发超大内存分配）。
_MIN_VERIFY_N: int = 2**10
_MAX_VERIFY_N: int = 2**14
_MAX_VERIFY_R: int = 8
_MAX_VERIFY_P: int = 4

_B64URL_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_DECIMAL_RE = re.compile(r"^(?:0|[1-9][0-9]*)$")
_BEARER_SCHEME: str = "bearer"


def _b64url_encode(data: bytes) -> str:
    """无填充 base64url 编码。"""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes | None:
    """严格无填充 base64url 解码；字符集/填充/非规范尾比特不合法时返回 ``None``。"""
    if not _B64URL_RE.fullmatch(text):
        return None
    padded = text + "=" * (-len(text) % 4)
    try:
        raw = base64.urlsafe_b64decode(padded.encode("ascii"))
    except (ValueError, binascii.Error):
        return None
    if _b64url_encode(raw) != text:
        return None
    return raw


def hash_password(password: str) -> str:
    """用 scrypt + 16 字节随机盐计算密码哈希，返回可存库的编码串。

    参数:
        password: 明文密码（按 UTF-8 编码后送入 scrypt）。

    返回:
        ``scrypt$16384$8$1$<salt_b64url>$<hash_b64url>``（无填充 base64url）。
        同一密码每次调用因随机盐不同而得到不同结果。

    异常:
        ``TypeError``：``password`` 不是 ``str``。
        ``UnicodeEncodeError``：``password`` 含无法按 UTF-8 编码的孤立代理项。
    """
    if not isinstance(password, str):
        raise TypeError("password 必须是 str")
    salt = secrets.token_bytes(SCRYPT_SALT_BYTES)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )
    return (
        f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_b64url_encode(salt)}${_b64url_encode(derived)}"
    )


def verify_password(password: str, stored: str) -> bool:
    """校验明文密码与存储的 scrypt 哈希串是否匹配。

    解析 ``scrypt$n$r$p$<salt_b64url>$<hash_b64url>`` 后按存储参数重算，并用
    :func:`hmac.compare_digest` 做恒定时间比较。任何格式错误（段数不符、算法名不符、
    参数非规范十进制或超出安全范围、base64url 非法/长度不符、哈希截断或篡改）以及
    类型错误一律返回 ``False``，绝不抛异常。为防内存滥用，只接受
    ``1024 <= n <= 16384``（2 的幂）、``1 <= r <= 8``、``1 <= p <= 4`` 的参数。

    参数:
        password: 待校验的明文密码。
        stored: 数据库中保存的哈希串。

    返回:
        匹配返回 ``True``，否则 ``False``。
    """
    if not isinstance(password, str) or not isinstance(stored, str):
        return False
    parts = stored.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    n_text, r_text, p_text = parts[1], parts[2], parts[3]
    if not (
        _DECIMAL_RE.fullmatch(n_text)
        and _DECIMAL_RE.fullmatch(r_text)
        and _DECIMAL_RE.fullmatch(p_text)
    ):
        return False
    n = int(n_text)
    r = int(r_text)
    p = int(p_text)
    if n < _MIN_VERIFY_N or n > _MAX_VERIFY_N or (n & (n - 1)) != 0:
        return False
    if r < 1 or r > _MAX_VERIFY_R or p < 1 or p > _MAX_VERIFY_P:
        return False
    salt = _b64url_decode(parts[4])
    expected = _b64url_decode(parts[5])
    if salt is None or expected is None:
        return False
    if len(salt) != SCRYPT_SALT_BYTES or len(expected) != SCRYPT_DKLEN:
        return False
    try:
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=SCRYPT_DKLEN,
        )
    except (ValueError, MemoryError, OverflowError):
        return False
    return hmac.compare_digest(derived, expected)


def new_session_token() -> str:
    """生成新的会话令牌：``secrets.token_urlsafe(32)``（43 个 URL 安全字符）。"""
    return secrets.token_urlsafe(32)


def hash_session_token(token: str) -> str:
    """返回会话令牌的 SHA-256 十六进制摘要（小写 64 位）；数据库只存该摘要。

    异常:
        ``TypeError``：``token`` 不是 ``str``。
    """
    if not isinstance(token, str):
        raise TypeError("token 必须是 str")
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def extract_bearer_token(header: str | None) -> str | None:
    """从 ``Authorization`` 头的值解析 Bearer 令牌；格式不合法返回 ``None``。

    规则：scheme（``Bearer``）大小写不敏感；scheme 与令牌之间、令牌两端允许空白；
    令牌内部不得含空白；缺失、``Basic`` 等其他 scheme、多余片段、空白令牌一律
    ``None``。本函数只做语法解析，不判断令牌是否真实有效。
    """
    if not isinstance(header, str):
        return None
    parts = header.split()
    if len(parts) != 2 or parts[0].lower() != _BEARER_SCHEME:
        return None
    return parts[1]


__all__ = [
    "MAX_PASSWORD_LENGTH",
    "MIN_PASSWORD_LENGTH",
    "SCRYPT_DKLEN",
    "SCRYPT_N",
    "SCRYPT_P",
    "SCRYPT_R",
    "SCRYPT_SALT_BYTES",
    "extract_bearer_token",
    "hash_password",
    "hash_session_token",
    "new_session_token",
    "verify_password",
]

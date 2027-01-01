"""AI API Key 的掩码、环境变量引用与标准库本地加密。

设计边界
--------
- 明文密钥永不落库：``ai_providers.api_key_ref`` 只允许两种形态：
  ``env:<ENV_NAME>``（环境变量引用，库里不存任何密钥字节）或
  ``enc:v1:<base64>``（用部署期主密钥加密后的密文）。
- 主密钥只从环境变量 :data:`MASTER_KEY_ENV` 读取（至少 32 字符）；缺失或过短时
  拒绝保存内联密钥，调用方应改用环境变量引用。
- 加密方案：HMAC-SHA256 计数器模式生成密钥流做异或（一次一密式的流密码构造），
  再用独立派生的 MAC 密钥做 HMAC-SHA256 认证（Encrypt-then-MAC，常量时间比较）。
  Python 标准库没有 AEAD 原语，这是纯标准库可实现的方案，不等同于经过审计的
  AES-GCM/ChaCha20-Poly1305；生产部署优先使用环境变量引用或外部密钥管理。
- 任何异常/错误信息都不包含密钥明文或密文。
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import os
from collections.abc import Mapping

#: 部署期主密钥环境变量名（不由仓库预置任何值）。
MASTER_KEY_ENV = "Q1_AI_MASTER_KEY"

#: 主密钥最小长度（字符）。
MIN_MASTER_KEY_LENGTH = 32

_NONCE_BYTES = 16
_TAG_BYTES = 32
_ENC_PREFIX = "enc:v1:"
_ENV_PREFIX = "env:"
_KDF_CONTEXT = b"q1-ai-secret-v1:"

#: 掩码最多保留的公共前缀（仅用于识别密钥类型，不泄露密钥主体）。
_KNOWN_PUBLIC_PREFIXES: tuple[str, ...] = ("sk-ant-", "sk-", "gsk_", "xai-", "AIza")


class SecretCryptoError(Exception):
    """密钥加密/解密失败；``code`` 为稳定错误码，消息不含密钥。"""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


def _require_master_key(master_key: str | None) -> bytes:
    """校验主密钥存在且足够长，返回其 UTF-8 字节。"""
    if not isinstance(master_key, str) or len(master_key) < MIN_MASTER_KEY_LENGTH:
        raise SecretCryptoError(
            "AI_KEY_ENCRYPTION_UNAVAILABLE",
            "Server master key is unavailable; use an environment variable reference instead",
        )
    return master_key.encode("utf-8")


def _derive_key(master: bytes, label: bytes) -> bytes:
    """由主密钥派生用途分离的子密钥（HMAC-SHA256）。"""
    return hmac.new(master, _KDF_CONTEXT + label, hashlib.sha256).digest()


def _keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    """HMAC-SHA256 计数器模式密钥流（计数器 8 字节大端）。"""
    chunks: list[bytes] = []
    produced = 0
    counter = 0
    while produced < length:
        block = hmac.new(key, nonce + counter.to_bytes(8, "big"), hashlib.sha256).digest()
        chunks.append(block)
        produced += len(block)
        counter += 1
    return b"".join(chunks)[:length]


def _xor(data: bytes, stream: bytes) -> bytes:
    """按字节异或（两侧等长）。"""
    return bytes(left ^ right for left, right in zip(data, stream, strict=True))


def encrypt_secret(plaintext: str, master_key: str | None) -> str:
    """把明文密钥加密为 ``enc:v1:<token>``。

    参数:
        plaintext: 待加密的密钥明文（只在本函数内存中短暂存在）。
        master_key: 部署期主密钥（来自环境变量）；缺失/过短抛 ``SecretCryptoError``。

    返回:
        ``enc:v1:`` 前缀的 base64url token（nonce 16 字节 + 密文 + HMAC 标签 32 字节）。
    """
    master = _require_master_key(master_key)
    if not isinstance(plaintext, str) or plaintext == "":
        raise SecretCryptoError("AI_KEY_MISSING", "API key value is empty")
    data = plaintext.encode("utf-8")
    nonce = os.urandom(_NONCE_BYTES)
    stream = _keystream(_derive_key(master, b"enc"), nonce, len(data))
    ciphertext = _xor(data, stream)
    tag = hmac.new(_derive_key(master, b"mac"), b"v1" + nonce + ciphertext, hashlib.sha256).digest()
    token = base64.urlsafe_b64encode(nonce + ciphertext + tag).decode("ascii")
    return _ENC_PREFIX + token


def decrypt_secret(ref: str, master_key: str | None) -> str:
    """解密 ``enc:v1:<token>`` 并返回明文；任何格式/校验失败抛 ``SecretCryptoError``。"""
    master = _require_master_key(master_key)
    if not isinstance(ref, str) or not ref.startswith(_ENC_PREFIX):
        raise SecretCryptoError(
            "AI_KEY_DECRYPT_FAILED", "Stored credential is not an encrypted reference"
        )
    encoded = ref[len(_ENC_PREFIX) :]
    try:
        raw = base64.urlsafe_b64decode(encoded.encode("ascii"))
    except (binascii.Error, UnicodeEncodeError, ValueError) as exc:
        raise SecretCryptoError("AI_KEY_DECRYPT_FAILED", "Stored credential is malformed") from exc
    if len(raw) < _NONCE_BYTES + _TAG_BYTES:
        raise SecretCryptoError("AI_KEY_DECRYPT_FAILED", "Stored credential is malformed")
    nonce = raw[:_NONCE_BYTES]
    ciphertext = raw[_NONCE_BYTES:-_TAG_BYTES]
    tag = raw[-_TAG_BYTES:]
    expected = hmac.new(
        _derive_key(master, b"mac"), b"v1" + nonce + ciphertext, hashlib.sha256
    ).digest()
    if not hmac.compare_digest(tag, expected):
        raise SecretCryptoError("AI_KEY_DECRYPT_FAILED", "Stored credential failed authentication")
    stream = _keystream(_derive_key(master, b"enc"), nonce, len(ciphertext))
    try:
        return _xor(ciphertext, stream).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SecretCryptoError(
            "AI_KEY_DECRYPT_FAILED", "Stored credential failed authentication"
        ) from exc


def is_encrypted_ref(ref: object) -> bool:
    """判断引用是否为本地加密凭据（``enc:v1:`` 前缀）。"""
    return isinstance(ref, str) and ref.startswith(_ENC_PREFIX)


def is_env_ref(ref: object) -> bool:
    """判断引用是否为环境变量引用（``env:`` 前缀）。"""
    return isinstance(ref, str) and ref.startswith(_ENV_PREFIX)


def mask_api_key(secret: str | None) -> str | None:
    """返回密钥掩码：只保留已知公共前缀 + ``****``，不保留任何密钥主体字符。

    空值/None 返回 None；未知前缀统一返回 ``****``。
    """
    if not isinstance(secret, str) or secret.strip() == "":
        return None
    for prefix in _KNOWN_PUBLIC_PREFIXES:
        if secret.startswith(prefix):
            return prefix + "****"
    return "****"


def env_ref_name(ref: str) -> str:
    """从 ``env:NAME`` 引用中取出环境变量名；非 env 引用抛 ``ValueError``。"""
    if not is_env_ref(ref):
        raise ValueError("not an environment reference")
    name = ref[len(_ENV_PREFIX) :]
    if not name:
        raise ValueError("empty environment variable name")
    return name


def resolve_api_key(ref: str, env: Mapping[str, str] | None = None) -> str | None:
    """运行期解析密钥引用为明文（仅供服务端内部调用，绝不可写入响应/日志/审计）。

    - ``env:NAME``：返回环境变量值（空白/缺失返回 None）。
    - ``enc:v1:...``：用 ``Q1_AI_MASTER_KEY`` 解密；失败返回 None（不抛出、不泄露）。
    - 其他：返回 None。
    """
    source = os.environ if env is None else env
    if is_env_ref(ref):
        try:
            value = source.get(env_ref_name(ref))
        except ValueError:
            return None
        if not isinstance(value, str) or value.strip() == "":
            return None
        return value
    if is_encrypted_ref(ref):
        try:
            return decrypt_secret(ref, source.get(MASTER_KEY_ENV))
        except SecretCryptoError:
            return None
    return None

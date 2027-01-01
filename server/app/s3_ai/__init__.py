"""S3 AI 基础纯逻辑包：密钥加密/掩码、提示词模板解析与 mock 渲染、项目级 AI 基线加载。

本包不依赖 FastAPI；除 :mod:`app.s3_ai.executor`（受控执行：仅在管理员配置了 provider 与
任务路由、且登录用户显式调用 ``POST /api/v1/ai/chat`` 时才按出网白名单发起 HTTP 请求）
外不做任何网络请求。数据库访问在 :mod:`app.repositories.s3_ai`。
"""

from app.s3_ai.baseline import (
    BASELINE_HMAC_KEY_ENV,
    BASELINE_OVERRIDE_WHITELIST,
    BASELINE_REDLINE_KEYS,
    SEED_TYPE_TO_MEMORY_TYPE,
    BaselineError,
    LoadedBaseline,
    canonical_baseline_payload,
    load_baseline_package,
    load_bundled_baseline,
    sign_baseline_package,
)
from app.s3_ai.crypto import (
    MASTER_KEY_ENV,
    SecretCryptoError,
    decrypt_secret,
    encrypt_secret,
    is_encrypted_ref,
    is_env_ref,
    mask_api_key,
    resolve_api_key,
)
from app.s3_ai.prompts import (
    DATA_VARIABLES,
    TemplateSyntaxError,
    extract_template_variables,
    render_prompt_mock,
)

__all__ = [
    "BASELINE_HMAC_KEY_ENV",
    "BASELINE_OVERRIDE_WHITELIST",
    "BASELINE_REDLINE_KEYS",
    "DATA_VARIABLES",
    "MASTER_KEY_ENV",
    "SEED_TYPE_TO_MEMORY_TYPE",
    "BaselineError",
    "LoadedBaseline",
    "SecretCryptoError",
    "TemplateSyntaxError",
    "canonical_baseline_payload",
    "decrypt_secret",
    "encrypt_secret",
    "extract_template_variables",
    "is_encrypted_ref",
    "is_env_ref",
    "load_baseline_package",
    "load_bundled_baseline",
    "mask_api_key",
    "render_prompt_mock",
    "resolve_api_key",
    "sign_baseline_package",
]

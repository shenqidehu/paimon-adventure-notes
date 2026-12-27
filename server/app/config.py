"""服务端配置：只从环境变量读取，不创建任何目录或数据库文件。

环境变量：
- ``Q1_INSTANCE_ROLE``：实例角色，``self_hosted``（默认）或 ``official``。
- ``Q1_UPSTREAM_PUBLISH``：是否允许向官方主库推送，默认 ``false``；
  自建实例（``self_hosted``）无论怎样设置都强制为 ``False``。
- ``Q1_DB_PATH``：SQLite 主库路径，默认 ``<仓库根>/server/data/q1.db``；
  相对路径按仓库根解析，绝对路径原样保留。
- ``Q1_FILES_DIR``：内容寻址文件目录根，默认 ``<仓库根>/server/data/files``；
  相对路径按仓库根解析，绝对路径原样保留。只有实际上传/落盘时才会创建子目录。
- ``Q1_MAX_UPLOAD_BYTES``：单个上传文件的最大字节数，默认 ``20971520``（20 MiB），
  允许范围 1..104857600（100 MiB）。
- ``Q1_SESSION_TTL_HOURS``：登录会话有效期（小时），默认 ``720``（30 天），
  允许范围 1..8760。
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

#: 仓库根目录：本文件位于 ``<仓库根>/server/app/config.py``。
REPO_ROOT: Path = Path(__file__).resolve().parents[2]

DEFAULT_INSTANCE_ROLE: str = "self_hosted"
INSTANCE_ROLES: tuple[str, ...] = ("self_hosted", "official")
DEFAULT_DB_PATH: Path = REPO_ROOT / "server" / "data" / "q1.db"
DEFAULT_FILES_DIR: Path = REPO_ROOT / "server" / "data" / "files"
DEFAULT_MAX_UPLOAD_BYTES: int = 20 * 1024 * 1024
MAX_UPLOAD_BYTES_CEILING: int = 100 * 1024 * 1024
DEFAULT_SESSION_TTL_HOURS: int = 720
SESSION_TTL_HOURS_CEILING: int = 8760

TRUE_VALUES: frozenset[str] = frozenset({"true", "1", "yes"})
FALSE_VALUES: frozenset[str] = frozenset({"false", "0", "no"})


class ConfigError(ValueError):
    """环境变量配置非法时抛出。

    继承 ``ValueError``；消息只含变量名、非法值与允许值，不包含密钥或内部路径。
    """


@dataclass(frozen=True)
class Settings:
    """服务端运行期配置（不可变）。"""

    instance_role: str = DEFAULT_INSTANCE_ROLE
    upstream_publish: bool = False
    db_path: Path = DEFAULT_DB_PATH
    files_dir: Path = DEFAULT_FILES_DIR
    max_upload_bytes: int = DEFAULT_MAX_UPLOAD_BYTES
    session_ttl_hours: int = DEFAULT_SESSION_TTL_HOURS


def _parse_bool(raw: str, env_name: str) -> bool:
    """解析布尔型环境变量；仅接受 true/false/1/0/yes/no，大小写不敏感。"""
    normalized = raw.strip().lower()
    if normalized in TRUE_VALUES:
        return True
    if normalized in FALSE_VALUES:
        return False
    allowed = "true/false/1/0/yes/no"
    raise ConfigError(f"环境变量 {env_name} 的值 {raw!r} 非法；允许值：{allowed}")


def _parse_instance_role(raw: str) -> str:
    """校验实例角色；只允许 ``self_hosted`` 或 ``official``。"""
    if raw not in INSTANCE_ROLES:
        allowed = " / ".join(INSTANCE_ROLES)
        raise ConfigError(f"环境变量 Q1_INSTANCE_ROLE 的值 {raw!r} 非法；允许值：{allowed}")
    return raw


def _resolve_path(raw: str | None, default: Path) -> Path:
    """解析路径型配置：未设置或空白用默认值，相对路径相对仓库根，绝对路径原样保留。"""
    if raw is None or raw.strip() == "":
        return default
    candidate = Path(raw)
    if candidate.is_absolute():
        return candidate
    return REPO_ROOT / candidate


def _parse_int_in_range(raw: str | None, env_name: str, default: int, ceiling: int) -> int:
    """解析整型配置：未设置或空白用默认值；必须是 1..ceiling 的十进制整数。"""
    if raw is None or raw.strip() == "":
        return default
    text = raw.strip()
    if not text.isdigit():
        raise ConfigError(f"环境变量 {env_name} 的值非法；允许值：1..{ceiling} 的整数")
    value = int(text)
    if value < 1 or value > ceiling:
        raise ConfigError(f"环境变量 {env_name} 的值非法；允许值：1..{ceiling} 的整数")
    return value


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """读取环境变量并校验，返回新的 :class:`Settings`。

    每次调用都重新读取（默认读当前进程 ``os.environ``），不缓存结果，便于测试用
    ``monkeypatch`` 注入环境变量，也便于 ``create_app()`` 每次重新加载配置。
    ``env`` 仅用于显式传入映射；传 ``None`` 时读 ``os.environ``。

    非法角色或非法布尔值一律抛 :class:`ConfigError`（``ValueError`` 子类），
    包括自建实例配置了无法解析的布尔值的情况——先校验，再按角色强制 ``False``。
    """
    source: Mapping[str, str] = os.environ if env is None else env
    role = _parse_instance_role(source.get("Q1_INSTANCE_ROLE", DEFAULT_INSTANCE_ROLE))
    publish_requested = _parse_bool(
        source.get("Q1_UPSTREAM_PUBLISH", "false"), "Q1_UPSTREAM_PUBLISH"
    )
    # 只有 official 且显式配置为真才允许推送；自建实例恒为 False。
    upstream_publish = role == "official" and publish_requested
    db_path = _resolve_path(source.get("Q1_DB_PATH"), DEFAULT_DB_PATH)
    files_dir = _resolve_path(source.get("Q1_FILES_DIR"), DEFAULT_FILES_DIR)
    max_upload_bytes = _parse_int_in_range(
        source.get("Q1_MAX_UPLOAD_BYTES"),
        "Q1_MAX_UPLOAD_BYTES",
        DEFAULT_MAX_UPLOAD_BYTES,
        MAX_UPLOAD_BYTES_CEILING,
    )
    session_ttl_hours = _parse_int_in_range(
        source.get("Q1_SESSION_TTL_HOURS"),
        "Q1_SESSION_TTL_HOURS",
        DEFAULT_SESSION_TTL_HOURS,
        SESSION_TTL_HOURS_CEILING,
    )
    return Settings(
        instance_role=role,
        upstream_publish=upstream_publish,
        db_path=db_path,
        files_dir=files_dir,
        max_upload_bytes=max_upload_bytes,
        session_ttl_hours=session_ttl_hours,
    )


def get_settings() -> Settings:
    """返回当前环境变量对应的配置；直接委托 :func:`load_settings`，不缓存。"""
    return load_settings()

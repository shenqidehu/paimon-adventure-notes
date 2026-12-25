"""健康检查与实例能力协商路由；``/api/v1`` 前缀由应用工厂挂载。"""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel

from app import __version__
from app.config import Settings

router = APIRouter(tags=["meta"])


class HealthResponse(BaseModel):
    """``GET /api/v1/health`` 的响应模型。"""

    status: str
    version: str


class CapabilitiesResponse(BaseModel):
    """``GET /api/v1/capabilities`` 的响应模型。"""

    instance_role: str
    upstream_publish: bool
    features: list[str]


def _settings_of(request: Request) -> Settings:
    """读取 ``create_app()`` 时绑定到应用实例的配置，而不是模块导入时的快照。"""
    settings = getattr(request.app.state, "settings", None)
    if not isinstance(settings, Settings):
        raise RuntimeError("服务端配置尚未初始化")
    return settings


@router.get("/health", response_model=HealthResponse, summary="服务健康检查")
def health() -> HealthResponse:
    """返回服务存活状态与服务端版本号。"""
    return HealthResponse(status="ok", version=__version__)


@router.get("/capabilities", response_model=CapabilitiesResponse, summary="实例能力协商")
def capabilities(request: Request) -> CapabilitiesResponse:
    """返回实例角色、上游推送许可与真实已实现的能力列表。

    S1 只实现健康检查与能力协商，``features`` 保持空数组；后续只在能力真实
    实现后追加，不提前声称 V3 功能。
    """
    settings = _settings_of(request)
    return CapabilitiesResponse(
        instance_role=settings.instance_role,
        upstream_publish=settings.upstream_publish,
        features=[],
    )

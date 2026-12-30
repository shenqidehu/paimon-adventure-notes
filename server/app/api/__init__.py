"""HTTP API 包：路由按领域拆分，统一由 :func:`app.main.create_app` 挂载到 ``/api/v1``。"""

from app.api.auth import router as auth_router
from app.api.health import router as health_router
from app.api.ingest import router as ingest_router
from app.api.jobs import router as jobs_router
from app.api.knowledge import router as knowledge_router
from app.api.question_types import router as question_types_router
from app.api.questions import router as questions_router
from app.api.reviews import router as reviews_router
from app.api.rubrics import router as rubrics_router
from app.api.sources import router as sources_router
from app.api.teaching_paths import router as teaching_paths_router

__all__ = [
    "auth_router",
    "health_router",
    "ingest_router",
    "jobs_router",
    "knowledge_router",
    "question_types_router",
    "questions_router",
    "reviews_router",
    "rubrics_router",
    "sources_router",
    "teaching_paths_router",
]

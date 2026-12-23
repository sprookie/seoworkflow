from fastapi import APIRouter

from backend.articles import router as articles_router
from backend.auth import router as auth_router
from backend.brand_profiles import router as brand_profiles_router
from backend.images import router as images_router
from backend.social import router as social_router
from backend.social_agent import router as social_agent_router
from backend.threads import router as threads_router
from backend.workflow import router as workflow_router
from backend.social_dashboard import router as dashboard_router

api_router = APIRouter()
api_router.include_router(auth_router)
api_router.include_router(brand_profiles_router)
api_router.include_router(articles_router)
api_router.include_router(threads_router)
api_router.include_router(images_router)
api_router.include_router(social_router)
api_router.include_router(social_agent_router)
api_router.include_router(workflow_router)
api_router.include_router(dashboard_router, prefix="/api/social")

from fastapi import APIRouter

from low_and_slow_be.health.router import router as health_router

api_router = APIRouter(prefix="/api")
api_router.include_router(health_router)

from fastapi import APIRouter

from app.api.v1.endpoints import auth, employees, health, settings

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(employees.router)
api_router.include_router(settings.router)

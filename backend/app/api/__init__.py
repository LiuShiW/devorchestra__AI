"""路由汇总：所有业务路由统一挂在 ``/api`` 前缀下。"""

from fastapi import APIRouter

from app.api import auth, projects

api_router = APIRouter(prefix="/api")
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(projects.router, prefix="/projects", tags=["projects"])

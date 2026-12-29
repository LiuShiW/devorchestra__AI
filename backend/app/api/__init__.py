"""路由汇总：所有业务路由统一挂在 ``/api`` 前缀下。"""

from fastapi import APIRouter

from app.api import auth, files, projects, roles, stream, workflows

api_router = APIRouter(prefix="/api")
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(projects.router, prefix="/projects", tags=["projects"])
api_router.include_router(files.router, tags=["workspace"])
api_router.include_router(roles.router, prefix="/roles", tags=["roles"])
api_router.include_router(workflows.router, prefix="/workflows", tags=["workflows"])
api_router.include_router(stream.router, prefix="/workflows", tags=["stream"])

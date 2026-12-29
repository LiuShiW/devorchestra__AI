"""应用入口：创建 FastAPI 实例并挂载全部路由。"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import api_router
from app.core.config import get_settings


def create_app() -> FastAPI:
    """工厂函数（便于测试按需创建应用）。"""
    settings = get_settings()
    app = FastAPI(title="DevOrchestra API", version="0.1.0")
    # 前端开发服务器运行在另一个源，需要放行跨域请求。
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(api_router)

    @app.get("/api/health", tags=["health"])
    async def health() -> dict[str, str]:
        """健康检查：同时回报当前数据库后端，方便部署时确认配置生效。"""
        return {"status": "ok", "database": "sqlite" if settings.is_sqlite else "postgresql"}

    return app


app = create_app()  # uvicorn app.main:app 使用

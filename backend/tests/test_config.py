"""配置测试：默认使用 SQLite，环境变量可以切换数据库后端。"""

from app.core.config import Settings


def test_default_backend_is_sqlite(monkeypatch):
    """未配置 DATABASE_URL 时默认使用 SQLite。"""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    settings = Settings(_env_file=None)
    assert settings.is_sqlite
    assert settings.DATABASE_URL.startswith("sqlite+aiosqlite")


def test_database_url_comes_from_env(monkeypatch):
    """DATABASE_URL 以环境变量为准。"""
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@db:5432/x")
    settings = Settings(_env_file=None)
    assert settings.DATABASE_URL == "postgresql+psycopg://u:p@db:5432/x"
    assert not settings.is_sqlite

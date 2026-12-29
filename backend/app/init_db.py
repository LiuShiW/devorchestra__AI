"""创建或升级数据库表结构：``python -m app.init_db``。

表结构一律由 Alembic 迁移管理，不在启动时自动建表。
"""

from alembic import command
from alembic.config import Config
from pathlib import Path


def alembic_config() -> Config:
    """构造 Alembic 配置。路径按本文件位置计算，与命令行的当前目录无关。"""
    config = Config(str(Path(__file__).resolve().parent.parent / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parent.parent / "alembic"))
    return config


def upgrade_to_head() -> None:
    """把数据库迁移到最新版本。"""
    command.upgrade(alembic_config(), "head")


if __name__ == "__main__":
    upgrade_to_head()
    print("Database schema is up to date.")

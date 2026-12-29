"""Create or upgrade the database schema: ``python -m app.init_db``."""

from alembic import command
from alembic.config import Config
from pathlib import Path


def alembic_config() -> Config:
    config = Config(str(Path(__file__).resolve().parent.parent / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parent.parent / "alembic"))
    return config


def upgrade_to_head() -> None:
    command.upgrade(alembic_config(), "head")


if __name__ == "__main__":
    upgrade_to_head()
    print("Database schema is up to date.")

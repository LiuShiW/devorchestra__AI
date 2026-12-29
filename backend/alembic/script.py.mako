"""${message}

Revision ID: ${up_revision}
Revises: ${down_revision | comma,n}
Create Date: ${create_date}
"""

# 每个迁移文件包含 upgrade()（升级到本版本）和 downgrade()（回退到上一版本）。
from alembic import op
import sqlalchemy as sa
${imports if imports else ""}

revision = ${repr(up_revision)}
down_revision = ${repr(down_revision)}
branch_labels = ${repr(branch_labels)}
depends_on = ${repr(depends_on)}


def upgrade() -> None:
    """升级：描述本版本对表结构做了什么改动。"""
    ${upgrades if upgrades else "pass"}


def downgrade() -> None:
    """回退：做与 upgrade() 相反的操作。"""
    ${downgrades if downgrades else "pass"}

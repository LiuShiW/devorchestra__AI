"""角色表增加描述字段并约束同一用户下角色名唯一

Revision ID: 0002
Revises: 0001
"""

from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """加 description 列和 (user_id, name) 唯一约束。"""
    with op.batch_alter_table("roles") as batch:
        # SQLite 不支持直接加列约束，使用 batch 模式以兼容所有数据库。
        batch.add_column(sa.Column("description", sa.Text(), nullable=False, server_default=""))
        batch.create_unique_constraint("uq_roles_user_id_name", ["user_id", "name"])


def downgrade() -> None:
    """撤销上述改动。"""
    with op.batch_alter_table("roles") as batch:
        batch.drop_constraint("uq_roles_user_id_name", type_="unique")
        batch.drop_column("description")

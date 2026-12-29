"""工作流增加当前版本号，运行记录增加所属工作流和结果字段

Revision ID: 0003
Revises: 0002
"""

from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """补齐工作流与运行记录的新字段。"""
    with op.batch_alter_table("workflows") as batch:
        batch.add_column(sa.Column("current_version", sa.Integer(), nullable=False, server_default="1"))
    with op.batch_alter_table("runs") as batch:
        batch.add_column(sa.Column("workflow_id", sa.Integer(), nullable=False, server_default="0"))
        batch.add_column(sa.Column("result", sa.JSON(), nullable=False, server_default="{}"))
        batch.create_foreign_key("fk_runs_workflow_id_workflows", "workflows", ["workflow_id"], ["id"])
        batch.create_index("ix_runs_workflow_id", ["workflow_id"], unique=False)


def downgrade() -> None:
    """撤销上述改动。"""
    with op.batch_alter_table("runs") as batch:
        batch.drop_index("ix_runs_workflow_id")
        batch.drop_constraint("fk_runs_workflow_id_workflows", type_="foreignkey")
        batch.drop_column("result")
        batch.drop_column("workflow_id")
    with op.batch_alter_table("workflows") as batch:
        batch.drop_column("current_version")

"""工作流表：工作流本身和它的历史版本。"""

from sqlalchemy import ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, utcnow
from app.core.db import UTCDateTime
from datetime import datetime


class Workflow(TimestampMixin, Base):
    """工作流的基本信息；节点和连线保存在 WorkflowVersion 里。"""
    __tablename__ = "workflows"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    # 最新版本号；保存新版本时加 1。
    current_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


class WorkflowVersion(Base):
    """工作流定义的不可变快照（节点 + 连线）。

    每次保存生成新版本，运行记录绑定具体版本，
    因此修改工作流不会影响进行中或历史运行的续跑。
    """

    __tablename__ = "workflow_versions"
    __table_args__ = (UniqueConstraint("workflow_id", "version", name="uq_workflow_versions_workflow_id_version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    workflow_id: Mapped[int] = mapped_column(ForeignKey("workflows.id"), nullable=False, index=True)
    # 同一工作流内版本号从 1 递增。
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    # 节点和连线的 JSON 定义。
    definition: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)

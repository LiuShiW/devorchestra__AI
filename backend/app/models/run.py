"""运行记录表：一次工作流执行的状态。"""

from datetime import datetime

from sqlalchemy import ForeignKey, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import UTCDateTime
from app.models.base import Base, TimestampMixin


class Run(TimestampMixin, Base):
    """某个项目内对某一版工作流的一次执行。"""

    __tablename__ = "runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), nullable=False, index=True)
    workflow_version_id: Mapped[int] = mapped_column(ForeignKey("workflow_versions.id"), nullable=False)
    # 所属工作流，便于按工作流查询运行记录。
    workflow_id: Mapped[int] = mapped_column(ForeignKey("workflows.id"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    # LangGraph 检查点线程 ID；续跑时用它恢复同一份对话状态。
    thread_id: Mapped[str] = mapped_column(String(64), nullable=False)
    # 结束时间；进行中为空。
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    # 运行结果：对话记录、工具调用和待处理的人工介入提示。
    result: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)

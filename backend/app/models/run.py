"""运行记录表：一次工作流执行的状态。"""

from datetime import datetime

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import UTCDateTime
from app.models.base import Base, TimestampMixin


class Run(TimestampMixin, Base):
    """某个项目内对某一版工作流的一次执行。"""

    __tablename__ = "runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), nullable=False, index=True)
    workflow_version_id: Mapped[int] = mapped_column(ForeignKey("workflow_versions.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    # LangGraph 检查点线程 ID；续跑时用它恢复同一份对话状态。
    thread_id: Mapped[str] = mapped_column(String(64), nullable=False)
    # 结束时间；进行中为空。
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

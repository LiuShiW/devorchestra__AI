"""运行记录表：一次工作流执行的状态。"""

from datetime import datetime

from sqlalchemy import ForeignKey, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import UTCDateTime
from app.models.base import Base, TimestampMixin
from app.models.base import utcnow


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


class RunEvent(Base):
    """一次运行产生的事件：供断线重连和服务重启后重放。"""

    __tablename__ = "run_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"), nullable=False, index=True)
    # 同一次运行内递增，用作 SSE 的事件 ID。
    seq: Mapped[int] = mapped_column(nullable=False)
    type: Mapped[str] = mapped_column(String(40), nullable=False)
    # 事件附带的数据（角色名、发言内容等）。
    data: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)

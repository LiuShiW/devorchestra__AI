"""角色表：用户自定义的 AI 角色，数量不限。"""

from sqlalchemy import Boolean, Float, ForeignKey, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class Role(TimestampMixin, Base):
    """一个 AI 角色。

    ``name`` 必须是 ASCII：它会作为 Agent 名称传给模型接口，
    而 OpenAI 兼容接口的 message.name 只接受字母、数字、下划线和连字符。
    中文名称放在 ``display_name``。
    """

    __tablename__ = "roles"
    # 同一用户下角色名不能重复；角色名用于工作流中的交接目标引用。
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_roles_user_id_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(50), nullable=False)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    # 提示词里可使用 {{project.requirement}}、{{context.rag}} 等变量，运行时替换。
    prompt: Mapped[str] = mapped_column(Text, default="", nullable=False)
    # model 为空表示使用系统默认模型。
    model: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    temperature: Mapped[float] = mapped_column(Float, default=0.3, nullable=False)
    # 可用的工具名列表，运行时从工具注册表中按名称绑定。
    tools: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    # 工作流中该角色可以交接给的角色名。
    handoff_targets: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    # 输出中出现这些词时，视为该角色主动结束发言。
    stop_words: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    # 是否为内置角色。
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

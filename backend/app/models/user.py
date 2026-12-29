"""用户表。"""

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class User(TimestampMixin, Base):
    """登录用户。只保存用户名和密码哈希，不保存明文密码。"""
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    # 存放 pbkdf2 哈希串，见 core/security.py。
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)

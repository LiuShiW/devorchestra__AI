"""ORM 基类与公共混入。"""

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, MetaData
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.db import UTCDateTime

NAMING_CONVENTION = {
    # 约束命名约定：保证各数据库上约束名一致且确定，Alembic 才能正确生成迁移。
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


def utcnow() -> datetime:
    """统一使用带时区的 UTC 当前时间作为默认值。"""
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """所有模型的声明基类。"""
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    # 按 Python 类型注解自动选列类型：bool -> Boolean，datetime -> UTCDateTime。
    type_annotation_map = {bool: Boolean, datetime: UTCDateTime}


class TimestampMixin:
    """为表增加创建时间和更新时间。"""
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    # updated_at 在每次 UPDATE 时自动刷新。
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False)

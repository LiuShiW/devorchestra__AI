"""项目的请求/响应模型。"""

from datetime import datetime

from pydantic import BaseModel, Field


class ProjectCreate(BaseModel):
    """新建项目。"""
    name: str = Field(min_length=1, max_length=100)
    # description 用于存放项目需求，角色提示词可通过 {{project.requirement}} 引用。
    description: str = Field(default="", max_length=5000)


class ProjectUpdate(BaseModel):
    """更新项目：字段全部可选，只更新传入的字段。"""
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=5000)
    status: str | None = Field(default=None, pattern=r"^(active|archived)$")


class ProjectRead(BaseModel):
    """项目详情。"""
    id: int
    name: str
    description: str
    status: str
    created_at: datetime
    updated_at: datetime

    # 允许直接从 ORM 对象构造。
    model_config = {"from_attributes": True}

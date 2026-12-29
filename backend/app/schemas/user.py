"""认证与用户的请求/响应模型。"""

from datetime import datetime

from pydantic import BaseModel, Field

from app.core.db import UTCDateTime

USERNAME_PATTERN = r"^[A-Za-z0-9_-]{3,50}$"
# 用户名规则：3–50 位，只允许字母、数字、下划线和连字符。


class RegisterRequest(BaseModel):
    """注册请求。密码长度在入库前校验。"""
    username: str = Field(pattern=USERNAME_PATTERN)
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    """登录请求。"""
    username: str
    password: str


class UserRead(BaseModel):
    """返回给前端的用户信息，不包含密码哈希。"""
    id: int
    username: str
    created_at: datetime

    # 允许直接从 ORM 对象构造。
    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    """登录/注册成功后的返回：访问令牌 + 用户信息。"""
    access_token: str
    token_type: str = "bearer"
    user: UserRead

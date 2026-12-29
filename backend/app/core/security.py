"""密码哈希与 JWT 工具。"""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_session
from app.models.user import User

_PBKDF2_ITERATIONS = 200_000
# PBKDF2 迭代次数；数值写入哈希串，今后调高也不影响旧密码校验。
_bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    """加盐哈希，格式：算法$迭代次数$盐$摘要。"""
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, password_hash: str) -> bool:
    """按哈希串里记录的参数重新计算并做恒定时间比较，防止时序攻击。"""
    try:
        algo, iterations, salt_hex, digest_hex = password_hash.split("$")
        if algo != "pbkdf2_sha256":
            return False
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(iterations))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(expected, actual)


def create_access_token(user_id: int) -> str:
    """签发访问令牌，sub 存用户 ID，带签发时间和过期时间。"""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_token(token: str) -> int | None:
    """校验令牌并返回用户 ID；令牌无效或过期时返回 None。"""
    try:
        payload = jwt.decode(token, get_settings().SECRET_KEY, algorithms=[get_settings().JWT_ALGORITHM])
        return int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    session: AsyncSession = Depends(get_session),
) -> User:
    """FastAPI 依赖：从 Authorization: Bearer 头解析出当前用户，失败返回 401。"""
    unauthorized = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    if credentials is None:
        raise unauthorized
    user_id = decode_token(credentials.credentials)
    if user_id is None:
        raise unauthorized
    user = await session.get(User, user_id)
    if user is None:
        # 令牌有效但用户已被删除，同样视为未认证。
        raise unauthorized
    return user


async def get_current_user_flexible(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    token: str | None = None,
    session: AsyncSession = Depends(get_session),
) -> User:
    """同 get_current_user，另外接受 ``?token=`` 查询参数。

    浏览器的 EventSource（SSE）不能设置请求头，只能把令牌放在地址里。
    """
    if credentials is None and token:
        credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    return await get_current_user(credentials, session)

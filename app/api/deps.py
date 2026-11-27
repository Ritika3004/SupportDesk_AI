import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass

import jwt
import structlog
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import tenant_session
from app.core.ratelimit import enforce_rate_limit
from app.core.security import decode_access_token

bearer = HTTPBearer(auto_error=False)


@dataclass
class CurrentUser:
    id: uuid.UUID
    company_id: uuid.UUID
    role: str

    @property
    def is_staff(self) -> bool:
        return self.role in ("admin", "agent")


async def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> CurrentUser:
    if creds is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = decode_access_token(creds.credentials)
        user = CurrentUser(
            id=uuid.UUID(payload["sub"]),
            company_id=uuid.UUID(payload["company_id"]),
            role=payload["role"],
        )
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token") from exc
    structlog.contextvars.bind_contextvars(user_id=str(user.id), company_id=str(user.company_id))
    return user


async def get_tenant_db(
    user: CurrentUser = Depends(get_current_user),
) -> AsyncIterator[AsyncSession]:
    """Every request-scoped session is bound to the caller's company."""
    async with tenant_session(user.company_id) as session:
        yield session


def require_roles(*roles: str):
    async def checker(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient role")
        return user

    return checker


async def rate_limited_user(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    await enforce_rate_limit(f"user:{user.id}")
    return user

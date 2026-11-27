"""Async engine/session plus automatic tenant scoping.

`tenant_session(company_id)` yields a session whose ORM SELECTs, UPDATEs and DELETEs
on any TenantMixin model are automatically filtered by company_id (via
`with_loader_criteria`). Code still passes company_id explicitly on writes, and the
raw retrieval SQL filters explicitly too - defense in depth.
"""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import ORMExecuteState, Session, with_loader_criteria

from app.core.config import get_settings
from app.models.base import TenantMixin

_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None

TENANT_KEY = "company_id"


def get_engine() -> AsyncEngine:
    global _engine, _sessionmaker
    if _engine is None:
        _engine = create_async_engine(get_settings().database_url, pool_pre_ping=True)
        _sessionmaker = async_sessionmaker(_engine, expire_on_commit=False)
    return _engine


def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    get_engine()
    assert _sessionmaker is not None
    return _sessionmaker


async def dispose_engine() -> None:
    global _engine, _sessionmaker
    if _engine is not None:
        await _engine.dispose()
    _engine, _sessionmaker = None, None


@event.listens_for(Session, "do_orm_execute")
def _add_tenant_criteria(state: ORMExecuteState) -> None:
    company_id = state.session.info.get(TENANT_KEY)
    if company_id is None:
        return
    if state.is_select or state.is_update or state.is_delete:
        state.statement = state.statement.options(
            with_loader_criteria(
                TenantMixin,
                lambda cls: cls.company_id == company_id,
                include_aliases=True,
            )
        )


@asynccontextmanager
async def tenant_session(company_id: uuid.UUID) -> AsyncIterator[AsyncSession]:
    async with get_sessionmaker()() as session:
        session.info[TENANT_KEY] = company_id
        yield session


@asynccontextmanager
async def system_session() -> AsyncIterator[AsyncSession]:
    """Unscoped session: only for auth bootstrap, worker lookups by id, and seeding."""
    async with get_sessionmaker()() as session:
        yield session

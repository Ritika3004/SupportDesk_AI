import os
import uuid

# Test configuration must be set before app modules read settings.
os.environ.setdefault(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://supportdesk:supportdesk@localhost:5433/supportdesk_test",
)
os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
os.environ.update(
    LLM_PROVIDER="fake",
    EMBEDDING_PROVIDER="hash",
    RERANKER="lexical",
    INGESTION_MODE="sync",
    JWT_SECRET="test-secret-test-secret-test-secret",
    RATE_LIMIT_PER_MINUTE="1000",
    AUTH_RATE_LIMIT_PER_MINUTE="100000",
    LOG_LEVEL="WARNING",
)

import asyncpg  # noqa: E402
import fakeredis  # noqa: E402
import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from app.core import redis as redis_mod  # noqa: E402
from app.core.db import dispose_engine, get_engine  # noqa: E402
from app.models import Base  # noqa: E402


async def _ensure_database() -> bool:
    url = make_url(os.environ["DATABASE_URL"])
    try:
        conn = await asyncpg.connect(
            user=url.username,
            password=url.password,
            host=url.host,
            port=url.port,
            database="postgres",
            timeout=5,
        )
    except (OSError, asyncpg.PostgresError):
        return False
    try:
        exists = await conn.fetchval("SELECT 1 FROM pg_database WHERE datname=$1", url.database)
        if not exists:
            await conn.execute(f'CREATE DATABASE "{url.database}"')
    finally:
        await conn.close()
    return True


@pytest.fixture(scope="session")
async def database():
    if not await _ensure_database():
        pytest.skip("Postgres not reachable (start it with: docker compose up -d postgres)")
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await dispose_engine()


@pytest.fixture(scope="session", autouse=True)
def fake_redis():
    client = fakeredis.FakeAsyncRedis(decode_responses=True)
    redis_mod.set_redis(client)
    yield client
    redis_mod.set_redis(None)


@pytest.fixture(scope="session")
async def client(database):
    from app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def register_company(client: AsyncClient, name: str | None = None) -> dict:
    slug = f"co-{uuid.uuid4().hex[:10]}"
    r = await client.post(
        "/auth/register-company",
        json={
            "company_name": name or slug,
            "company_slug": slug,
            "admin_email": f"admin@{slug}.com",
            "admin_password": "password123",
        },
    )
    assert r.status_code == 201, r.text
    return {"slug": slug, **r.json()}


async def create_user(client: AsyncClient, admin_token: str, email: str, role="customer") -> dict:
    r = await client.post(
        "/auth/users",
        json={"email": email, "password": "password123", "role": role},
        headers=auth(admin_token),
    )
    assert r.status_code == 201, r.text
    return r.json()


async def login(client: AsyncClient, slug: str, email: str) -> str:
    r = await client.post(
        "/auth/login", json={"company_slug": slug, "email": email, "password": "password123"}
    )
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


async def upload(
    client: AsyncClient, token: str, filename: str, content: bytes, ctype="text/plain"
):
    r = await client.post(
        "/documents", files={"file": (filename, content, ctype)}, headers=auth(token)
    )
    return r


@pytest.fixture(scope="session")
async def acme(database):
    """Seeded company with the sample help-center docs and mock orders."""
    from app.services.seed import seed_company

    slug = f"acme-{uuid.uuid4().hex[:6]}"
    return await seed_company("Acme Outfitters", slug)

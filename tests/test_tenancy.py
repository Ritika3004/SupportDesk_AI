"""Company A must never see company B's data - through the API or the ORM."""

from sqlalchemy import select

from app.core.db import tenant_session
from app.models import Chunk, Document
from tests.conftest import auth, create_user, login, register_company, upload

SECRET = b"Globex internal policy: the secret refund override code is PURPLE-ELEPHANT-42."


async def _two_companies(client):
    a = await register_company(client, "Company A")
    b = await register_company(client, "Company B")
    r = await upload(client, a["access_token"], "secret.txt", SECRET)
    assert r.status_code == 202, r.text
    return a, b, r.json()["id"]


async def test_company_b_cannot_see_company_a_documents(client):
    a, b, doc_id = await _two_companies(client)
    a_tok, b_tok = a["access_token"], b["access_token"]

    # A sees its own document, fully ingested.
    r = await client.get(f"/documents/{doc_id}", headers=auth(a_tok))
    assert r.status_code == 200 and r.json()["status"] == "ready"

    # B: not in list, direct fetch is 404 (not 403 - existence is not leaked), can't delete.
    r = await client.get("/documents", headers=auth(b_tok))
    assert r.status_code == 200
    assert doc_id not in [d["id"] for d in r.json()]
    assert (await client.get(f"/documents/{doc_id}", headers=auth(b_tok))).status_code == 404
    assert (await client.delete(f"/documents/{doc_id}", headers=auth(b_tok))).status_code == 404
    assert (
        await client.post(f"/documents/{doc_id}/reprocess", headers=auth(b_tok))
    ).status_code == 404

    # B's retrieval never returns A's chunks, even for an exact-match query.
    r = await client.post(
        "/documents/search", json={"query": "secret refund override code"}, headers=auth(b_tok)
    )
    assert r.status_code == 200
    assert all("PURPLE" not in hit["content"] for hit in r.json())
    r = await client.post(
        "/documents/search", json={"query": "secret refund override code"}, headers=auth(a_tok)
    )
    assert any("PURPLE" in hit["content"] for hit in r.json())

    # B's customer asking the bot gets no leaked content.
    await create_user(client, b_tok, f"cust@{b['slug']}.com")
    cust = await login(client, b["slug"], f"cust@{b['slug']}.com")
    r = await client.post(
        "/chat", json={"message": "What is the secret refund override code?"}, headers=auth(cust)
    )
    assert r.status_code == 200
    assert "PURPLE" not in r.json()["answer"]
    assert r.json()["citations"] == []


async def test_orm_tenant_session_filters_automatically(client):
    a, b, doc_id = await _two_companies(client)
    import uuid

    # No explicit WHERE company_id in these queries - the tenant session adds it.
    async with tenant_session(uuid.UUID(b["company_id"])) as s:
        docs = (await s.execute(select(Document))).scalars().all()
        chunks = (await s.execute(select(Chunk))).scalars().all()
        assert all(str(d.company_id) == b["company_id"] for d in docs)
        assert str(doc_id) not in [str(d.id) for d in docs]
        assert all(str(c.company_id) == b["company_id"] for c in chunks)
        assert await s.get(Document, uuid.UUID(doc_id)) is None

    async with tenant_session(uuid.UUID(a["company_id"])) as s:
        ids = [str(d.id) for d in (await s.execute(select(Document))).scalars()]
        assert doc_id in ids


async def test_conversations_isolated_between_customers_and_companies(client):
    a = await register_company(client)
    b = await register_company(client)
    for email in ("u1", "u2"):
        await create_user(client, a["access_token"], f"{email}@{a['slug']}.com")
    u1 = await login(client, a["slug"], f"u1@{a['slug']}.com")
    u2 = await login(client, a["slug"], f"u2@{a['slug']}.com")

    r = await client.post("/chat", json={"message": "hello"}, headers=auth(u1))
    conv_id = r.json()["conversation_id"]

    assert (await client.get(f"/conversations/{conv_id}", headers=auth(u1))).status_code == 200
    # Another customer of the same company: 404
    assert (await client.get(f"/conversations/{conv_id}", headers=auth(u2))).status_code == 404
    # Can't post into someone else's conversation either
    r = await client.post(
        "/chat", json={"message": "hi", "conversation_id": conv_id}, headers=auth(u2)
    )
    assert r.status_code == 404
    # Staff of the same company can see it; staff of another company cannot.
    assert (
        await client.get(f"/conversations/{conv_id}", headers=auth(a["access_token"]))
    ).status_code == 200
    assert (
        await client.get(f"/conversations/{conv_id}", headers=auth(b["access_token"]))
    ).status_code == 404


async def test_admin_stats_are_per_company(client):
    a = await register_company(client)
    b = await register_company(client)
    await client.post("/chat", json={"message": "hello there"}, headers=auth(a["access_token"]))
    sa = (await client.get("/admin/stats", headers=auth(a["access_token"]))).json()
    sb = (await client.get("/admin/stats", headers=auth(b["access_token"]))).json()
    assert sa["conversations"] == 1
    assert sb["conversations"] == 0 and sb["answers"] == 0


async def test_jwt_required_and_tampered_tokens_rejected(client):
    assert (await client.get("/documents")).status_code == 401
    r = await client.get("/documents", headers=auth("not-a-jwt"))
    assert r.status_code == 401

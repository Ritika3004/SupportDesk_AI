"""Photos, damage claims, languages, memory, CSAT, widget guests, knowledge gaps,
agent drafts, email/WhatsApp channels and topic analytics."""

import base64
import uuid

from sqlalchemy import select

from app.core.db import system_session
from app.models import Company, Conversation, Ticket
from app.services.language import detect_language
from app.services.topics import classify_topic
from tests.conftest import auth, create_user, login

# 1x1 transparent PNG
PNG = base64.b64encode(
    bytes.fromhex(
        "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
        "1f15c4890000000d49444154789c6300010000000500010d0a2db40000000049454e44ae426082"
    )
).decode()


async def _customer(client, acme) -> str:
    admin = await login(client, acme.slug, f"admin@{acme.slug}-demo.com")
    email = f"c{uuid.uuid4().hex[:8]}@{acme.slug}-demo.com"
    await create_user(client, admin, email)
    return await login(client, acme.slug, email)


async def _chat(client, tok, message, **extra):
    r = await client.post("/chat", json={"message": message, **extra}, headers=auth(tok))
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ unit
def test_language_detection():
    assert detect_language("¿Cuántos días tengo para devolver un artículo?") == "es"
    assert detect_language("मुझे अपना ऑर्डर वापस करना है") == "hi"
    assert detect_language("Où est ma commande, je l'attends depuis une semaine") == "fr"
    assert detect_language("hi") == "en"
    assert detect_language("ORD-10001?") == "en"


async def test_topic_classification():
    assert await classify_topic("where is my package", ["get_order_status"]) == "order_status"
    assert await classify_topic("can I get a refund for these shoes") == "returns_refunds"
    assert await classify_topic("do you accept paypal") == "payments_billing"
    assert await classify_topic("anything", has_image=True) == "damage_warranty"


# ------------------------------------------------------------------ photos + damage claims
async def test_photo_damage_claim_flow(client, acme):
    alice = await login(client, acme.slug, f"alice@{acme.slug}-demo.com")
    body = await _chat(
        client, alice, "My ORD-10001 shoes arrived damaged, see photo",
        image={"media_type": "image/png", "data": PNG, "filename": "shoe.png"},
    )  # fmt: skip
    assert body["attachment_id"]
    assert "file_damage_claim" in body["tools"]
    assert body["topic"] == "damage_warranty"
    action = body["pending_actions"][0]
    assert action["tool"] == "file_damage_claim" and "photo" in action["summary"]

    r = await client.post(f"/actions/{action['id']}/confirm", headers=auth(alice))
    assert r.status_code == 200
    async with system_session() as s:
        t = await s.get(Ticket, uuid.UUID(r.json()["ticket_id"]))
        assert t.kind == "damage_claim" and str(t.attachment_id) == body["attachment_id"]

    # Photo access: owner and staff yes, other customers no.
    url = f"/attachments/{body['attachment_id']}"
    r = await client.get(url, headers=auth(alice))
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    bob = await login(client, acme.slug, f"bob@{acme.slug}-demo.com")
    assert (await client.get(url, headers=auth(bob))).status_code == 404
    admin = await login(client, acme.slug, f"admin@{acme.slug}-demo.com")
    assert (await client.get(url, headers=auth(admin))).status_code == 200

    conv = (
        await client.get(f"/conversations/{body['conversation_id']}", headers=auth(alice))
    ).json()
    assert conv["messages"][0]["attachment_id"] == body["attachment_id"]


async def test_photo_without_order_asks_for_it_and_rejects_bad_images(client, acme):
    tok = await _customer(client, acme)
    body = await _chat(
        client,
        tok,
        "Here is a photo of the problem.",
        image={"media_type": "image/png", "data": PNG},
    )
    assert body["answered"] and not body["escalated"]
    assert "order number" in body["answer"]
    r = await client.post(
        "/chat",
        json={"message": "x", "image": {"media_type": "image/png", "data": "not base64!!"}},
        headers=auth(tok),
    )
    assert r.status_code == 400
    r = await client.post(
        "/chat",
        json={"message": "x", "image": {"media_type": "application/pdf", "data": PNG}},
        headers=auth(tok),
    )
    assert r.status_code == 422


# ------------------------------------------------------------------ languages
async def test_language_recorded_on_conversation(client, acme):
    tok = await _customer(client, acme)
    body = await _chat(client, tok, "¿Cuántos días tengo para devolver un artículo que compré?")
    assert body["language"] == "es"
    conv = (await client.get(f"/conversations/{body['conversation_id']}", headers=auth(tok))).json()
    assert conv["language"] == "es"
    assert conv["messages"][0]["language"] == "es"


# ------------------------------------------------------------------ memory
async def test_memory_saved_listed_used_and_deleted(client, acme):
    from app.core.db import tenant_session
    from app.services.memory import memory_context

    tok = await _customer(client, acme)
    body = await _chat(client, tok, "Please remember my shoe size is 9 EU")
    assert "save_memory" in body["tools"]
    assert "remember" in body["answer"].lower()

    mem = (await client.get("/me/memory", headers=auth(tok))).json()
    kinds = {m["kind"] for m in mem}
    assert kinds == {"fact", "conversation"}
    fact = next(m for m in mem if m["kind"] == "fact")
    assert "size is 9" in fact["content"]

    # A new conversation sees the fact and the previous conversation summary.
    second = await _chat(client, tok, "What is your returns window?")
    me = await client.get("/conversations", headers=auth(tok))
    user_id = None
    async with system_session() as s:
        conv = await s.get(Conversation, uuid.UUID(second["conversation_id"]))
        user_id, company_id = conv.user_id, conv.company_id
    async with tenant_session(company_id) as s:
        ctx = await memory_context(s, user_id, conv.id)
    assert "size is 9" in ctx and "Recent past conversations" in ctx
    assert me.status_code == 200

    # Other customers can't delete it; the owner can.
    other = await _customer(client, acme)
    assert (await client.delete(f"/me/memory/{fact['id']}", headers=auth(other))).status_code == 404
    assert (await client.delete(f"/me/memory/{fact['id']}", headers=auth(tok))).status_code == 204
    assert (await client.delete("/me/memory", headers=auth(tok))).status_code == 204
    assert (await client.get("/me/memory", headers=auth(tok))).json() == []


# ------------------------------------------------------------------ CSAT
async def test_close_with_rating_and_reopen(client, acme):
    tok = await _customer(client, acme)
    body = await _chat(client, tok, "Do you accept PayPal?")
    cid = body["conversation_id"]
    r = await client.post(
        f"/conversations/{cid}/close", json={"score": 4, "comment": "quick"}, headers=auth(tok)
    )
    assert r.status_code == 200
    conv = (await client.get(f"/conversations/{cid}", headers=auth(tok))).json()
    assert conv["status"] == "closed" and conv["csat_score"] == 4
    assert (
        await client.post(f"/conversations/{cid}/close", json={"score": 9}, headers=auth(tok))
    ).status_code == 422

    admin = await login(client, acme.slug, f"admin@{acme.slug}-demo.com")
    stats = (await client.get("/admin/stats", headers=auth(admin))).json()
    assert stats["csat"]["count"] >= 1 and stats["csat"]["distribution"]["4"] >= 1

    await _chat(client, tok, "One more thing - do you accept Apple Pay?", conversation_id=cid)
    conv = (await client.get(f"/conversations/{cid}", headers=auth(tok))).json()
    assert conv["status"] == "open"


# ------------------------------------------------------------------ widget guests
async def test_guest_widget_session(client, acme):
    assert (await client.get(f"/public/companies/{acme.slug}")).json()["name"] == "Acme Outfitters"
    assert (await client.get("/public/companies/nope-nope")).status_code == 404
    r = await client.post("/auth/guest", json={"company_slug": acme.slug, "name": "Sam"})
    assert r.status_code == 201
    tok = r.json()["access_token"]
    body = await _chat(client, tok, "How long does standard shipping take?", channel="widget")
    assert body["answered"]
    conv = (await client.get(f"/conversations/{body['conversation_id']}", headers=auth(tok))).json()
    assert conv["channel"] == "widget"
    # Guests are plain customers: no access to the console or other people's orders.
    assert (await client.get("/admin/stats", headers=auth(tok))).status_code == 403
    assert (await client.get("/orders", headers=auth(tok))).json() == []
    assert (
        await client.post("/auth/guest", json={"company_slug": "missing-co"})
    ).status_code == 404


# ------------------------------------------------------------------ knowledge gaps
async def test_knowledge_gap_cluster_draft_publish(client, acme):
    tok = await _customer(client, acme)
    for q in ["Student pricing for undergrads?", "Undergrad student pricing?"]:
        body = await _chat(client, tok, q)
        assert body["answered"] is False

    admin = await login(client, acme.slug, f"admin@{acme.slug}-demo.com")
    gaps = (await client.get("/admin/knowledge-gaps", headers=auth(admin))).json()
    cluster = next(g for g in gaps if "student" in g["sample"].lower())
    assert cluster["count"] >= 2

    questions = [q["text"] for q in cluster["questions"]]
    draft = (await client.post("/admin/knowledge-gaps/draft", json={"questions": questions},
                               headers=auth(admin))).json()  # fmt: skip
    assert draft["title"] and "[[ADMIN:" in draft["content"]

    r = await client.post("/admin/knowledge-gaps/publish",
                          json={"title": draft["title"], "content": draft["content"]},
                          headers=auth(admin))  # fmt: skip
    assert r.status_code == 422  # placeholders must be filled

    content = "# Student pricing\n\nStudent pricing for undergrads: students get 15% off with a verified student email."
    r = await client.post("/admin/knowledge-gaps/publish",
                          json={"title": "Student pricing", "content": content, "questions": questions},
                          headers=auth(admin))  # fmt: skip
    assert r.status_code == 201
    doc = (await client.get(f"/documents/{r.json()['id']}", headers=auth(admin))).json()
    assert doc["status"] == "ready"
    gaps = (await client.get("/admin/knowledge-gaps", headers=auth(admin))).json()
    assert all("student" not in g["sample"].lower() for g in gaps)

    # The bot can now answer it.
    body = await _chat(client, tok, "Student pricing for undergrads?")
    assert body["answered"] and "15%" in body["answer"]


# ------------------------------------------------------------------ agent drafts
async def test_agent_draft_reply(client, acme):
    tok = await _customer(client, acme)
    body = await _chat(client, tok, "I want to talk to a human about my return window")
    assert body["escalated"]
    agent = await login(client, acme.slug, f"agent@{acme.slug}-demo.com")
    r = await client.post(
        f"/admin/conversations/{body['conversation_id']}/draft", headers=auth(agent)
    )
    assert r.status_code == 200
    assert len(r.json()["draft"]) > 20
    assert (await client.post(f"/admin/conversations/{body['conversation_id']}/draft",
                              headers=auth(tok))).status_code == 403  # fmt: skip


# ------------------------------------------------------------------ channels
async def _token(slug: str) -> str:
    async with system_session() as s:
        return (
            await s.execute(select(Company.inbound_token).where(Company.slug == slug))
        ).scalar_one()


async def test_email_channel_and_agent_reply_outbox(client, acme):
    token = await _token(acme.slug)
    payload = {"from": "Jane <jane.doe@example.com>", "subject": "Shipping question",
               "text": "How long does standard shipping take?\n\nOn Monday someone wrote:\n> old"}  # fmt: skip
    assert (
        await client.post(f"/channels/{acme.slug}/email?token=wrong", json=payload)
    ).status_code == 401
    r = await client.post(f"/channels/{acme.slug}/email?token={token}", json=payload)
    assert r.status_code == 200, r.text
    data = r.json()
    assert "3 to 5 business days" in data["reply"] and "[1]" not in data["reply"]
    assert "Sources: shipping-policy.md" in data["reply"]
    assert data["delivery"] == "logged"

    admin = await login(client, acme.slug, f"admin@{acme.slug}-demo.com")
    conv = (
        await client.get(f"/conversations/{data['conversation_id']}", headers=auth(admin))
    ).json()
    assert conv["channel"] == "email" and conv["customer_email"] == "jane.doe@example.com"

    r = await client.post(f"/admin/conversations/{data['conversation_id']}/reply",
                          json={"message": "Hi Jane, following up personally."}, headers=auth(admin))  # fmt: skip
    assert r.json()["delivery"] == "logged"
    outbox = (await client.get("/admin/outbox", headers=auth(admin))).json()
    assert outbox[0]["to"] == "jane.doe@example.com" and "following up" in outbox[0]["body"]

    # Follow-up email continues the same conversation.
    r = await client.post(f"/channels/{acme.slug}/email?token={token}",
                          json={"from": "jane.doe@example.com", "text": "And express?"})  # fmt: skip
    assert r.json()["conversation_id"] == data["conversation_id"]


async def test_whatsapp_twiml_and_yes_confirmation(client, acme):
    token = await _token(acme.slug)
    url = f"/channels/{acme.slug}/whatsapp?token={token}"
    r = await client.post(
        url, data={"From": "whatsapp:+15550001111", "Body": "Do you accept PayPal?"}
    )
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/xml")
    assert "<Response><Message>" in r.text and "PayPal" in r.text

    r = await client.post(
        url,
        data={"From": "whatsapp:+15550001111", "Body": "Please open a ticket: parcel smells odd"},
    )
    assert "reply YES to confirm" in r.text
    r = await client.post(url, data={"From": "whatsapp:+15550001111", "Body": "YES"})
    assert "request was submitted" in r.text

    admin = await login(client, acme.slug, f"admin@{acme.slug}-demo.com")
    channels = (await client.get("/admin/channels", headers=auth(admin))).json()
    assert token in channels["whatsapp_webhook"] and channels["twilio_configured"] is False
    sim = (await client.post("/admin/channels/simulate",
                             json={"channel": "whatsapp", "sender": "+15550002222", "text": "Is return shipping free?"},
                             headers=auth(admin))).json()  # fmt: skip
    assert sim["reply"]
    stats = (await client.get("/admin/stats", headers=auth(admin))).json()
    assert stats["channels"]["whatsapp"] >= 2 and stats["channels"]["email"] >= 0


# ------------------------------------------------------------------ topics
async def test_topics_endpoint(client, acme):
    tok = await _customer(client, acme)
    await _chat(client, tok, "Where is my order ORD-10002?")
    await _chat(client, tok, "¿Aceptan PayPal como método de pago para mis compras?")
    admin = await login(client, acme.slug, f"admin@{acme.slug}-demo.com")
    data = (await client.get("/admin/topics", headers=auth(admin))).json()
    keys = {t["topic"] for t in data["topics"]}
    assert "shipping" in keys or "order_status" in keys
    assert all(t["label"] for t in data["topics"])
    assert any(
        lang["language"] == "es" and lang["label"] == "Spanish" for lang in data["languages"]
    )
    assert data["daily"] and "day" in data["daily"][0]

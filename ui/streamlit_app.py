"""Minimal chat + admin UI.  streamlit run ui/streamlit_app.py  (API_URL defaults to localhost)."""

import json
import os

import pandas as pd
import requests
import streamlit as st

API = os.environ.get("API_URL", "http://localhost:8000")
st.set_page_config(page_title="SupportDesk AI", page_icon="💬", layout="wide")


def api(method: str, path: str, **kw):
    headers = (
        {"Authorization": f"Bearer {st.session_state.token}"} if "token" in st.session_state else {}
    )
    return requests.request(method, f"{API}{path}", headers=headers, timeout=120, **kw)


# ---------------- login ----------------
if "token" not in st.session_state:
    st.title("SupportDesk AI")
    with st.form("login"):
        slug = st.text_input("Company", "acme")
        email = st.text_input("Email", "alice@acme-demo.com")
        pw = st.text_input("Password", "password123", type="password")
        if st.form_submit_button("Sign in"):
            r = requests.post(
                f"{API}/auth/login",
                timeout=30,
                json={"company_slug": slug, "email": email, "password": pw},
            )
            if r.ok:
                st.session_state.update(
                    token=r.json()["access_token"],
                    role=r.json()["role"],
                    email=email,
                    messages=[],
                    conversation_id=None,
                )
                st.rerun()
            else:
                st.error(r.json().get("detail", "Login failed"))
    st.caption("Demo users: admin@ / agent@ / alice@ / bob@acme-demo.com, password123")
    st.stop()

with st.sidebar:
    st.write(f"Signed in as **{st.session_state.email}** ({st.session_state.role})")
    pages = ["Chat"] + (["Admin"] if st.session_state.role in ("admin", "agent") else [])
    page = st.radio("Page", pages)
    if st.button("New conversation"):
        st.session_state.update(messages=[], conversation_id=None)
    if st.button("Sign out"):
        st.session_state.clear()
        st.rerun()


# ---------------- chat ----------------
def stream_answer(message: str):
    """Yield tokens from the SSE endpoint; stash the final event in session_state."""
    payload = {"message": message, "conversation_id": st.session_state.conversation_id}
    with api("POST", "/chat/stream", json=payload, stream=True) as r:
        if r.status_code != 200:
            yield f"Error {r.status_code}: {r.text}"
            return
        for line in r.iter_lines(decode_unicode=True):
            if not line or not line.startswith("data: "):
                continue
            ev = json.loads(line[6:])
            if ev["type"] == "meta":
                st.session_state.conversation_id = ev["conversation_id"]
            elif ev["type"] == "token":
                yield ev["text"]
            elif ev["type"] == "pending_action":
                st.session_state.setdefault("pending", []).append(ev)
            elif ev["type"] == "done":
                st.session_state.last_done = ev


def render_meta(m: dict):
    if m.get("citations"):
        with st.expander("Sources"):
            for c in m["citations"]:
                page = f", page {c['page']}" if c.get("page") else ""
                st.markdown(f"**[{c['index']}] {c['filename']}{page}**")
                st.caption(c["snippet"])
    if m.get("escalated"):
        st.warning(f"Handed off to a human ({m.get('escalation_reason')})")


if page == "Chat":
    st.title("Customer support")
    for m in st.session_state.messages:
        with st.chat_message(m["role"]):
            st.markdown(m["content"])
            if m["role"] == "assistant":
                render_meta(m)

    for action in list(st.session_state.get("pending", [])):
        st.info(f"Confirm action: {action['summary']}")
        c1, c2 = st.columns(2)
        if c1.button("Confirm", key=f"ok-{action['id']}"):
            r = api("POST", f"/actions/{action['id']}/confirm")
            st.session_state.pending.remove(action)
            st.session_state.messages.append(
                {
                    "role": "assistant",
                    "content": f"Ticket created: {r.json().get('ticket_id', r.text)}"
                    if r.ok
                    else r.text,
                }
            )
            st.rerun()
        if c2.button("Cancel", key=f"no-{action['id']}"):
            api("POST", f"/actions/{action['id']}/cancel")
            st.session_state.pending.remove(action)
            st.rerun()

    if prompt := st.chat_input("Ask about returns, shipping, or your order (e.g. ORD-10002)"):
        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)
        with st.chat_message("assistant"):
            text = st.write_stream(stream_answer(prompt))
            done = st.session_state.pop("last_done", {}) or {}
            render_meta(done)
            if done.get("message_id"):
                c1, c2, _ = st.columns([1, 1, 8])
                mid = done["message_id"]
                if c1.button("👍", key=f"up-{mid}"):
                    api("POST", f"/messages/{mid}/feedback", json={"rating": 1})
                if c2.button("👎", key=f"down-{mid}"):
                    api("POST", f"/messages/{mid}/feedback", json={"rating": -1})
        st.session_state.messages.append({"role": "assistant", "content": text, **done})
        if st.session_state.get("pending"):
            st.rerun()

# ---------------- admin ----------------
if page == "Admin":
    st.title("Admin dashboard")
    s = api("GET", "/admin/stats").json()
    c = st.columns(5)
    c[0].metric("Conversations", s["conversations"])
    c[1].metric("Answers", s["answers"])
    c[2].metric("Answer rate", f"{(s['answer_rate'] or 0) * 100:.0f}%")
    c[3].metric("Escalated", s["escalated_conversations"])
    c[4].metric("LLM cost", f"${float(s['cost_usd']):.4f}")
    c = st.columns(4)
    c[0].metric("👍 / 👎", f"{s['feedback']['up']} / {s['feedback']['down']}")
    c[1].metric("Avg latency", f"{s['avg_latency_ms'] or 0:.0f} ms")
    c[2].metric("Tokens in/out", f"{s['tokens']['input']:,} / {s['tokens']['output']:,}")
    c[3].metric("Avg retrieval score", s["avg_retrieval_score"] or "-")
    if s["daily"]:
        st.subheader("Daily answers")
        df = pd.DataFrame(s["daily"]).set_index("day")
        st.bar_chart(df[["answers", "failed"]])
    st.subheader("Escalation reasons")
    st.json(s["escalation_reasons"] or {})

    st.subheader("Failed answers (I don't know, escalated, or 👎)")
    st.dataframe(pd.DataFrame(api("GET", "/admin/failed-answers").json()), use_container_width=True)
    st.subheader("Tickets")
    st.dataframe(pd.DataFrame(api("GET", "/admin/tickets").json()), use_container_width=True)

    st.subheader("Documents")
    up = st.file_uploader("Upload PDF / DOCX / TXT / MD", type=["pdf", "docx", "txt", "md"])
    if up and st.button("Upload"):
        r = api("POST", "/documents", files={"file": (up.name, up.getvalue(), up.type)})
        st.success("Queued for ingestion") if r.ok else st.error(r.text)
    st.dataframe(pd.DataFrame(api("GET", "/documents").json()), use_container_width=True)

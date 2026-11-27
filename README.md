# SupportDesk AI

A multi-tenant support bot. It answers customer questions from company documents with citations, looks up real order data through guarded tools, and hands the conversation to a human when it is unsure or the customer is upset.

```mermaid
flowchart LR
  UI[Streamlit chat + admin] -->|JWT, SSE| API[FastAPI]
  API -->|enqueue| R[(Redis)]
  R --> W[RQ worker: parse, chunk, embed]
  W --> PG[(Postgres + pgvector)]
  API -->|hybrid search + re-rank| PG
  API -->|tools: orders, refunds, tickets| PG
  API --> LLM[LLM wrapper: Claude / fake]
```

## Quick start

```bash
cp .env.example .env            # set ANTHROPIC_API_KEY, or LLM_PROVIDER=fake for offline use
docker compose up -d --build    # api :8000, ui :8501, postgres :5433, redis :6379
docker compose exec api python -m scripts.seed
```

Open http://localhost:8501 and sign in as `alice@acme-demo.com` / `password123` (company `acme`). Admin user: `admin@acme-demo.com`. API docs are at http://localhost:8000/docs.

## Local development

```bash
python -m venv .venv && .venv/Scripts/activate      # or source .venv/bin/activate
pip install -e ".[dev,local-ml,ui]"
docker compose up -d postgres redis
pytest -q                     # 37 tests, uses the fake LLM and a test database
python -m eval.run_eval       # retrieval eval, no API key needed
python -m eval.run_eval --answers   # + answer correctness (LLM-as-judge) and citation accuracy
pre-commit install
```

## Layout

| Path | What's there |
|---|---|
| `app/api` | Routes: auth, documents, chat (JSON + SSE), actions, admin dashboard |
| `app/core` | Settings, JWT, tenant-scoped DB sessions, Redis rate limiter, JSON logging |
| `app/models` | companies, users, documents, chunks, conversations, messages, orders, tickets, pending_actions |
| `app/services` | Parsing, chunking, embeddings, hybrid retrieval, re-ranking, prompts, tools, escalation, the chat loop |
| `app/services/llm` | Provider-neutral wrapper (Anthropic and an offline fake), retries, timeouts, cost |
| `app/worker` | RQ ingestion job |
| `eval/` | Sample help-center docs, 50-question golden set, eval runner |
| `ui/` | Streamlit chat + admin page |

## Key design decisions

- **Multi-tenancy:** every request gets a session bound to the JWT's `company_id`. A SQLAlchemy `do_orm_execute` hook adds `company_id = :tenant` to every ORM query, and retrieval/stats also filter explicitly. Other tenants' resources return 404. See `tests/test_tenancy.py`.
- **Retrieval:** pgvector cosine search plus Postgres full-text search, fused with Reciprocal Rank Fusion, then re-ranked (fastembed cross-encoder, lexical, or none). Embeddings run locally (`bge-small-en-v1.5`, 384-d), so no embeddings API key is needed.
- **Grounded answers:** the system prompt requires answers from `<retrieved_documents>` only, `[n]` citations, and a reply starting with "I don't know" when the context is missing. Citations are mapped back to filename and page.
- **Tool guardrails:** tool arguments are validated with Pydantic (`extra="forbid"`). The customer identity always comes from the JWT, never from the model. Another customer's order looks exactly like a missing order. `create_ticket` only creates a `PendingAction`, which the customer must confirm at `POST /actions/{id}/confirm`.
- **Escalation:** triggered by a request for a human, negative sentiment, low retrieval similarity combined with an "I don't know" answer, 2 failed answers in one conversation, or an LLM error. Escalation opens a high-priority ticket and stops the bot from replying.
- **Prompt injection:** untrusted text is wrapped in tags and declared to be data. Tag-breaking sequences and zero-width characters are neutralised. Suspicious user input is flagged to the model and logged. Real authority stays in code (see the tool guardrails above).
- **Production polish:** request IDs on every log line and response, tokens and cost per message and conversation, a per-user Redis rate limit, timeouts plus exponential-backoff retries in `ResilientLLM`, and server-side refusal fallback on Claude.

## Feature tour

| Feature | Where | How it works |
|---|---|---|
| Multilingual chat | Chat | Language is detected per message (script ranges + `langdetect`). Non-English questions are translated into an English search query for retrieval, and the answer comes back in the customer's language with the same citations. |
| Photo upload | Chat / widget | Images are sent to Claude as vision input and stored as attachments. `file_damage_claim` opens a confirmable damage claim with the photo attached. |
| Customer memory | Chat → Memory tab | The model saves durable facts with `save_memory`, and each past conversation keeps a one-line summary. Both are injected as `<customer_memory>`. Customers can view and delete everything. |
| Knowledge gaps | Console → Knowledge gaps | "I don't know" questions are clustered by embedding. Claude drafts an FAQ article with `[[ADMIN: …]]` placeholders; publishing is blocked until every placeholder is filled, and the published article is indexed straight away. |
| AI draft replies | Console → Inbox | "Draft with AI" writes a cited reply from the transcript and the docs. The agent reviews and edits it before sending. |
| Website widget | `/widget.js`, demo at `/demo-store.html` | `<script src="https://HOST/widget.js" data-company="acme" data-color="#4f46e5" async></script>` adds a launcher bubble and an iframe chat that uses an anonymous guest session. |
| Voice | Chat | Mic input uses the Web Speech API; replies can be read aloud with speech synthesis in the detected language. |
| CSAT survey | Chat → End chat | A 1–5 star rating plus comment, shown on the Overview, in Insights and in the Inbox. |
| Email & WhatsApp | Console → Channels | Inbound webhooks: `POST /channels/{slug}/email?token=…` (JSON `{from, subject, text}`) and `/channels/{slug}/whatsapp?token=…` (Twilio form, answered with TwiML; signature is checked when `TWILIO_AUTH_TOKEN` is set). Customers reply YES or NO to confirm actions. Outbound uses SMTP or Twilio when configured; otherwise replies are recorded in the Outbox. The Simulator works without any accounts. |
| Topic analytics | Console → Insights | Every question gets a topic, chosen in this order: tool used → keywords → embedding similarity to topic prototypes. Insights shows volume, AI answer rate, escalation rate and CSAT per topic, a daily trend chart and a language mix. |

Web app: `cd frontend && npm install && npm run dev` (http://localhost:5173, proxies `/api` to :8000). `npm run build` produces `frontend/dist`, which FastAPI serves at `/`.

## Eval (offline, local embeddings, 50 questions)

| config | hit@1 | hit@3 | MRR |
|---|---|---|---|
| v1-vector | 91.1% | 100% | 0.956 |
| v2-hybrid | 97.8% | 100% | 0.989 |
| v3-hybrid-rerank (cross-encoder) | 93.3% | 100% | 0.967 |

Run `python -m eval.run_eval --answers` with `ANTHROPIC_API_KEY` set to add answer correctness, citation accuracy and "I don't know" accuracy. CI runs the retrieval eval on every push, and runs the answer eval when the `ANTHROPIC_API_KEY` secret is configured.

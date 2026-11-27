<div align="center">

# SupportDesk AI

**A multi-tenant AI customer-support platform for e-commerce.**
Grounded answers with citations · order and refund tools · human handoff · multilingual · voice · email and WhatsApp · admin analytics

![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-async-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![PostgreSQL](https://img.shields.io/badge/Postgres-pgvector-4169E1?logo=postgresql&logoColor=white)
![Claude](https://img.shields.io/badge/LLM-Claude-D97757)
![Tests](https://img.shields.io/badge/tests-50%20passing-brightgreen)
![License](https://img.shields.io/badge/license-MIT-blue)

</div>

---

## Table of contents

- [Overview](#overview)
- [Screenshots](#screenshots)
- [Features](#features)
- [Architecture](#architecture)
- [Tech stack](#tech-stack)
- [Getting started](#getting-started)
- [Configuration](#configuration)
- [Usage](#usage)
- [API reference](#api-reference)
- [Evaluation](#evaluation)
- [Testing](#testing)
- [Project structure](#project-structure)
- [Design decisions](#design-decisions)
- [Roadmap](#roadmap)
- [Contributing](#contributing)
- [License](#license)

---

## Overview

SupportDesk AI answers customer questions from a company's own help-center documents and cites the source for every claim. It can look up live order data, check refund eligibility, open tickets and file damage claims through guarded tools. When it isn't sure, or the customer is upset, it hands the conversation to a human agent.

Several companies can share one deployment, and each company's data is isolated at the database layer. Customers can reach the bot through the web app, a one-line embeddable website widget, email or WhatsApp. Support teams get a console with an inbox, tickets, a knowledge base, analytics, and a view of the questions the bot couldn't answer.

The whole stack also runs **fully offline** with a deterministic fake LLM and local embeddings, so tests, CI and demos don't need an API key.

## Screenshots

**Customer chat** — cited answers, order lookup and order sidebar

![Customer chat](docs/screenshots/chat-dark.png)

**Admin console** — live metrics, CSAT, channels and escalations

![Admin overview](docs/screenshots/admin-overview-dark.png)

**Sign in** — demo accounts for customer, agent and admin

![Login page](docs/screenshots/login.png)

## Features

### Customer experience
| Feature | Description |
|---|---|
| **Grounded answers** | Hybrid search (vector + full-text) with re-ranking. Answers cite `[n]` sources, each mapped to a file and page, and the bot says "I don't know" when the documents don't cover the question. |
| **Streaming chat** | Answers stream token by token over Server-Sent Events. |
| **Agent tools** | Order status, refund eligibility, ticket creation and damage claims. Any action that changes data needs the customer's explicit confirmation. |
| **Multilingual** | The language of each message is detected automatically. Non-English questions are translated into an English search query, and the answer comes back in the customer's language. |
| **Photo upload** | Customers can attach photos (vision input). A photo of a damaged item opens a confirmable damage claim with the photo attached. |
| **Voice** | Speak your question (Web Speech API) and hear the answer read aloud in the detected language. |
| **Conversation memory** | The bot remembers facts about the customer (such as their shoe size) and a summary of each past conversation. Customers can view and delete everything it stores. |
| **CSAT survey** | When the customer ends a chat, they can rate it from 1 to 5 stars and leave a comment. |
| **Human escalation** | Triggered when the customer asks for a human, by negative sentiment, by weak retrieval combined with an "I don't know", by repeated failed answers, or by an LLM error. |

### Channels
| Channel | Description |
|---|---|
| **Web app** | Full chat experience for signed-in customers. |
| **Embeddable widget** | `<script src="https://HOST/widget.js" data-company="acme" async></script>` adds a chat bubble to any website and uses an anonymous guest session. |
| **Email** | Inbound webhook that accepts JSON. Replies go out over SMTP. |
| **WhatsApp** | Twilio webhook that answers with TwiML and verifies the request signature. Customers confirm actions by replying YES or NO. |

### Agent and admin console
| Feature | Description |
|---|---|
| **Overview** | Volume, AI answer rate, escalations, CSAT, cost and channel mix. |
| **Inbox** | Live conversations with **AI-drafted replies** that the agent reviews and edits before sending. |
| **Tickets** | Escalations and damage claims, with status and priority. |
| **Knowledge base** | Upload PDF, DOCX, Markdown or TXT files. Files are parsed, chunked and embedded asynchronously. |
| **Knowledge gaps** | Clusters the questions the bot couldn't answer and drafts an FAQ article for each cluster. Publishing is blocked until an admin fills in every `[[ADMIN: …]]` placeholder, and the article is indexed as soon as it's published. |
| **Answer quality** | Answers customers marked as bad, plus failed answers to review. |
| **Insights** | Topic analytics: volume, resolution rate, escalation rate and CSAT per topic, a daily trend chart and a language breakdown. |
| **Channels** | Webhook URLs, delivery status, an outbox and a built-in simulator for email and WhatsApp. |

## Architecture

```mermaid
flowchart LR
  subgraph Clients
    WEB[React web app]
    WID[Website widget]
    EM[Email]
    WA[WhatsApp / Twilio]
  end

  WEB -->|JWT · SSE| API[FastAPI]
  WID -->|guest JWT| API
  EM -->|webhook| API
  WA -->|webhook · TwiML| API

  API -->|enqueue| R[(Redis)]
  R --> W[RQ worker<br/>parse · chunk · embed]
  W --> PG[(Postgres + pgvector)]

  API -->|hybrid search + re-rank| PG
  API -->|tools: orders · refunds · tickets| PG
  API --> LLM[LLM wrapper<br/>Claude / offline fake]
  API -->|rate limit| R
```

**Request flow for a chat turn**

1. **Authenticate.** The JWT identifies the user and their `company_id`, and every DB session is scoped to that company.
2. **Check the input.** The rate limit is applied, the message's language is detected, and the input is screened for prompt injection.
3. **Retrieve.** Vector search and full-text search run in parallel, their results are fused with Reciprocal Rank Fusion, and a cross-encoder re-ranks them.
4. **Generate.** Claude answers from the retrieved documents and the customer's memory, calling tools in a bounded loop if needed.
5. **Escalate if needed.** The escalation rules run on the result; if one triggers, a ticket is opened and the bot stops replying.
6. **Record.** The message is stored with its citations, topic, tokens and cost, and the conversation summary is refreshed.

## Tech stack

| Layer | Technology |
|---|---|
| API | FastAPI, Pydantic v2, async SQLAlchemy 2, Alembic |
| Database | PostgreSQL 16 + **pgvector** (HNSW index) + full-text search (GIN index) |
| Queue / cache | Redis, RQ |
| LLM | Anthropic Claude (streaming, tool use, vision, prompt caching), with an offline deterministic fake provider |
| Embeddings | `BAAI/bge-small-en-v1.5` via fastembed (local ONNX, 384-d) |
| Re-ranking | `ms-marco-MiniLM-L-6-v2` cross-encoder (local) |
| Frontend | React 18, TypeScript, Vite, Tailwind CSS, Recharts, lucide-react |
| Auth | JWT (PyJWT) and bcrypt |
| Observability | structlog JSON logs with request IDs, token and cost tracking |
| Tooling | pytest, ruff, pre-commit, GitHub Actions, Docker |

## Getting started

### Prerequisites

- Docker and Docker Compose
- *(Optional, for local development)* Python 3.11+ and Node.js 20+
- *(Optional)* An [Anthropic API key](https://console.anthropic.com/). Without one, set `LLM_PROVIDER=fake` to run fully offline.

### Run with Docker

```bash
git clone https://github.com/Ritika3004/SupportDesk-AI.git
cd SupportDesk-AI

# create a .env file (see Configuration below); minimum:
#   LLM_PROVIDER=fake            (or anthropic + ANTHROPIC_API_KEY=...)
#   JWT_SECRET=<long random string>
#   DATABASE_URL=postgresql+asyncpg://supportdesk:supportdesk@postgres:5432/supportdesk
#   REDIS_URL=redis://redis:6379/0
docker compose up -d --build  # api on :8000, postgres on :5433, redis on :6379
docker compose exec api python -m scripts.seed   # demo company, users, docs and orders
```

Open **http://localhost:8000**.

| URL | What |
|---|---|
| http://localhost:8000 | Web app (customer chat and admin console) |
| http://localhost:8000/demo-store.html | Demo storefront with the embedded widget |
| http://localhost:8000/docs | Interactive API docs (OpenAPI) |

### Demo accounts

All demo accounts belong to company `acme` and use the password `password123`.

| Role | Email |
|---|---|
| Admin | `admin@acme-demo.com` |
| Agent | `agent@acme-demo.com` |
| Customer | `alice@acme-demo.com` (orders `ORD-10001` – `ORD-10005`) |
| Customer | `bob@acme-demo.com` (order `ORD-20001`) |

### Local development

```bash
# Backend
python -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -e ".[dev,local-ml]"
docker compose up -d postgres redis
alembic upgrade head
python -m scripts.seed
uvicorn app.main:app --reload

# Frontend (separate terminal)
cd frontend
npm install
npm run dev                            # http://localhost:5173, proxies /api to :8000
```

> **Windows:** RQ workers can't fork on Windows, so set `INGESTION_MODE=sync` to process uploads inline.

## Configuration

All settings are read from environment variables or a `.env` file in the project root.

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | – | `postgresql+asyncpg://user:pass@host:port/db` |
| `REDIS_URL` | – | `redis://host:6379/0` |
| `LLM_PROVIDER` | `anthropic` | `anthropic` or `fake` (offline, deterministic) |
| `ANTHROPIC_API_KEY` | – | Required when `LLM_PROVIDER=anthropic` |
| `LLM_MODEL` | `claude-opus-5-5` | Claude model ID |
| `LLM_EFFORT` | `medium` | Reasoning effort |
| `EMBEDDING_PROVIDER` | `fastembed` | `fastembed` (local) or `hash` (tests) |
| `RERANKER` | `cross_encoder` | `cross_encoder`, `lexical` or `none` |
| `RETRIEVAL_TOP_K` | `6` | Chunks passed to the model |
| `ESCALATION_MIN_RETRIEVAL_SCORE` | `0.35` | Below this score, an "I don't know" answer escalates |
| `INGESTION_MODE` | `queue` | `queue` (RQ worker) or `sync` (inline) |
| `CHUNK_TOKENS` / `CHUNK_OVERLAP_TOKENS` | `500` / `80` | Chunking parameters |
| `RATE_LIMIT_PER_MINUTE` | `30` | Per-user chat rate limit |
| `JWT_SECRET` | – | **Change this in production** |
| `PUBLIC_BASE_URL` | `http://localhost:8000` | Used to build webhook URLs |
| `SMTP_*` | – | Outbound email (optional) |
| `TWILIO_*` | – | Outbound WhatsApp and signature verification (optional) |

Without SMTP or Twilio credentials, outbound replies are recorded in the admin **Outbox** instead of being sent.

## Usage

**Try these as `alice@acme-demo.com`:**

| Ask | What happens |
|---|---|
| "What is your return policy?" | Answer with `[1]` citations from the help docs |
| "Where is my order ORD-10001?" | `get_order_status` tool call |
| "Can I get a refund for ORD-10002?" | `check_refund_eligibility` tool call |
| Attach a photo + "ORD-10001 arrived damaged" | Damage claim that waits for your confirmation |
| "Remember my shoe size is 9" | Saved to memory, visible in the **Memory** tab |
| "¿Cuál es la política de devoluciones?" | Answer in Spanish |
| "This is useless, I want a human" | Escalated to a human agent with a ticket |

**As `admin@acme-demo.com`:** open the console to see Overview, Insights, the Inbox (try **Draft with AI**), Knowledge gaps and the Channels simulator.

**Embed the widget on any site:**

```html
<script src="https://YOUR_HOST/widget.js"
        data-company="acme"
        data-color="#4f46e5"
        async></script>
```

## API reference

Full interactive docs are at `/docs`. The main endpoints:

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/auth/register-company` | Create a company and its first admin |
| `POST` | `/auth/login` | Get a JWT |
| `POST` | `/auth/guest` | Get an anonymous guest token (widget) |
| `POST` | `/chat/stream` | Chat turn, streamed over SSE (text, image, channel) |
| `POST` | `/chat` | Chat turn, returned as JSON |
| `GET` | `/conversations` | List conversations |
| `POST` | `/actions/{id}/confirm` | Confirm a pending tool action |
| `POST` | `/conversations/{id}/close` | Close a conversation and submit CSAT |
| `GET` | `/me/memory` | View stored customer memory |
| `POST` | `/documents` | Upload a document for ingestion |
| `POST` | `/documents/search` | Debug retrieval |
| `GET` | `/admin/stats` | Dashboard metrics |
| `GET` | `/admin/topics` | Topic analytics |
| `GET` | `/admin/knowledge-gaps` | Clusters of unanswered questions |
| `POST` | `/admin/knowledge-gaps/publish` | Publish an FAQ article |
| `POST` | `/admin/conversations/{id}/draft` | AI-drafted agent reply |
| `POST` | `/channels/{slug}/email?token=…` | Inbound email webhook |
| `POST` | `/channels/{slug}/whatsapp?token=…` | Inbound WhatsApp (Twilio) webhook |
| `GET` | `/health` | Health check (DB and Redis) |

## Evaluation

A 50-question golden set over sample help-center docs measures retrieval quality offline, with local embeddings and no API key:

| Config | hit@1 | hit@3 | MRR |
|---|---|---|---|
| v1 – vector only | 91.1% | 100% | 0.956 |
| **v2 – hybrid (vector + FTS, RRF)** | **97.8%** | **100%** | **0.989** |
| v3 – hybrid + cross-encoder re-rank | 93.3% | 100% | 0.967 |

```bash
python -m eval.run_eval              # retrieval metrics
python -m eval.run_eval --answers    # + answer correctness (LLM judge), citation and "I don't know" accuracy
```

CI runs the retrieval eval on every push and fails if hit@3 drops below 85%.

## Testing

```bash
docker compose up -d postgres redis
pytest -q          # 50 tests: fake LLM, hash embeddings, isolated test database
ruff check .
```

The tests cover tenant isolation, ingestion and chunking, retrieval, the tool guardrails, escalation, streaming, multilingual detection, memory, damage claims, knowledge gaps, CSAT and the email and WhatsApp channels.

## Project structure

```
SupportDesk-AI/
├── app/
│   ├── api/            # FastAPI routes, schemas, dependencies
│   ├── core/           # config, DB sessions (tenant scoping), security, logging, rate limit
│   ├── models/         # SQLAlchemy models
│   ├── services/       # retrieval, chat loop, tools, escalation, memory, channels, topics…
│   │   └── llm/        # provider-neutral LLM wrapper (Claude, fake), retries, pricing
│   └── worker/         # RQ ingestion jobs
├── alembic/            # database migrations
├── eval/               # sample docs, golden set, eval runner
├── frontend/           # React + TypeScript web app, widget.js, demo store
├── scripts/            # seed script
├── tests/              # pytest suite
├── Dockerfile          # multi-stage: builds the frontend, then the Python API
└── docker-compose.yml
```

## Design decisions

- **Tenant isolation at the ORM layer.** A SQLAlchemy `do_orm_execute` hook adds `company_id = :tenant` to every query. Retrieval and analytics also filter explicitly. Another tenant's resources return `404`, never `403`, so their existence isn't leaked.
- **Hybrid retrieval.** Dense vectors catch paraphrases, and full-text search catches exact terms like SKUs and policy names. Reciprocal Rank Fusion combines the two without any score calibration.
- **The model never holds authority.** Tool arguments are validated with Pydantic (`extra="forbid"`). The customer's identity always comes from the JWT and never from model output. Another customer's order looks exactly like a missing one. Actions that change data create a `PendingAction` that the customer must confirm.
- **Prompt-injection defence in depth.** Untrusted text (documents, user input, memory) is wrapped in tags and declared to be data, and tag-breaking sequences and zero-width characters are neutralised. Suspicious input is flagged to the model and logged.
- **Cache-friendly prompts.** The system prompt stays static so it can be prompt-cached, while per-customer memory goes into the user turn.
- **Resilience.** Timeouts, exponential-backoff retries and server-side refusal fallback. Any LLM failure escalates to a human instead of failing silently.
- **Offline-first testing.** The fake provider and hash embeddings make the full pipeline deterministic, so CI needs no secrets.

## Roadmap

- [ ] Cloud deployment guide (Render / Fly.io / AWS)
- [ ] WhatsApp image messages
- [ ] SSO for admin users
- [ ] Shopify / WooCommerce order integrations
- [ ] Per-tenant branding and custom prompts

## Contributing

1. Fork the repo and create a branch: `git checkout -b feature/my-change`
2. Install hooks: `pre-commit install`
3. Make sure `pytest` and `ruff check .` pass
4. Open a pull request

## License

Released under the [MIT License](LICENSE).

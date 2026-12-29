<p align="center">
  <img src="banner%20and%20logo/echo.%20Signal%20Waves.png" alt="Echo — Grounded AI Conversation Simulation" width="100%" />
</p>

<h1 align="center">Echo</h1>

<p align="center">
  <strong>Local-first AI conversation simulation grounded in your own chat archives.</strong><br />
  Upload a conversation, choose both participants, review observed communication habits, and chat with an AI that separates present-day banter from source-cited shared history.
</p>

<p align="center">
  <a href="https://github.com/iabasraza/Echo/actions/workflows/checks.yml">
    <img src="https://github.com/iabasraza/Echo/actions/workflows/checks.yml/badge.svg?branch=main" alt="CI Checks" />
  </a>
  <img src="https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white" alt="Python 3.12+" />
  <img src="https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/React_19-TypeScript_&_Vite-61DAFB?logo=react&logoColor=black" alt="React 19" />
  <img src="https://img.shields.io/badge/Storage-SQLite_%2B_ChromaDB-0C3B2E" alt="SQLite + ChromaDB" />
</p>

<p align="center">
  <a href="#features">Features</a> •
  <a href="#quick-start">Quick Start</a> •
  <a href="#architecture">Architecture</a> •
  <a href="#workflows--capabilities">Workflows</a> •
  <a href="#api-reference">API Reference</a> •
  <a href="#testing--evaluation">Testing</a> •
  <a href="#security-privacy--operations">Operations</a> •
  <a href="#project-structure">Project Structure</a>
</p>

---

> **Simulation & Privacy Notice:** Echo is an AI simulation, not a real person. **New chats are temporary by default** (held only in your browser tab). Saving a chat session or remembering individual facts for future chats are separate, explicit opt-in choices. Transcripts, embeddings, and SQLite databases remain on your machine; only bounded context for configured chat replies is sent to your LLM provider.

---

## Features

| Capability | What It Does |
| --- | --- |
| **Transcript Ingestion** | Imports dated WhatsApp exports (`day-first` / `month-first`) and explicit undated speaker-labelled `.txt` files into SQLite with duplicate protection, pagination, keyword search, and JSON export. |
| **Reviewable Persona & Style** | Analyzes speaker-pair habits locally across 9 dimensions (address, humor, reply length, greetings, comfort, disagreement, language switching, etc.) with separate approval for personal cues and optional writing-style controls. |
| **Shared Conversation Engine** | Plans every turn to handle casual present-day scenes, historical recall, or mixed questions in one message—checking factual claims against exact source quotes before replying. |
| **Hybrid Retrieval & Reply Examples** | Combines local `all-MiniLM-L6-v2` vector search (ChromaDB) with rarity-weighted lexical matching (including Urdu/Roman Urdu aliases). Opt-in tone examples are retrieved separately and never count as factual citations. |
| **Adaptive Conversation Mood** | Adjusts conversational pace, humor, and initiative per chat with gradual 30-minute recovery toward neutral, plus instant **Reset mood** and disable controls. |
| **Temporary Chats & Live Memory** | Starts every chat in temporary mode (up to 4 exchanges in tab memory). Saved sessions persist turns locally, while **Remember for future chats** manages standalone live memories with full retraction, restoration, and deletion. |
| **Summaries, Timeline & Review** | Generates local extractive summaries, people/topic/event candidates, and a chronological event timeline—all source-linked with revision-checked confirm, correct, and reject workflows. |
| **Local Operations & Guardrails** | Ships with optional `ECHO_API_TOKEN` bearer auth, privacy-safe `X-Request-ID` JSON request logging, per-process rate limits, consistent SQLite backups, and full profile deletion. |

---

## Project Status

Echo tracks its original engineering foundation alongside Phases 8–15 in [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md).

| Area | Status | Highlights |
| --- | --- | --- |
| **Foundation (Milestones 1–10)** | Complete | FastAPI server, WhatsApp & undated parsers, SQLite storage, hybrid ChromaDB retrieval, extractive artifacts, grounded OpenAI adapter, sessions, style profiles, bearer auth, backups, and CI. |
| **Phase 8 — Conversation Persona** | Complete | Local speaker-pair habit review across 9 patterns with separate opt-in for personal forms of address and cues. |
| **Phase 9 — Conversation Engine** | Complete | Unified turn planner for casual scenes, historical recall, and mixed messages with independent claim/quote verification. |
| **Phase 10 — Reply Examples** | Complete | Separate local search for pair-scoped tone examples (opt-in) inspected independently of factual citations. |
| **Phase 11 — Conversation Mood** | Complete | Per-chat pace, humor, and initiative with 30-minute decay, topic softening, and instant reset/toggle controls. |
| **Phase 12 — Chat Retention** | Complete | Temporary chats by default; optional saved sessions and independent live-memory review, retraction, and deletion. |
| **Phase 13 — Web Workspace** | Complete | Guided import, speaker confirmation, background history preparation, persona review, chat-first layout, and Tools drawer. |
| **Phase 14 — Fidelity Evaluation** | Automated checks passed · Human review pending | 29/29 fictional cases passing locally across 4 language groups ([report](output/evaluation/report.md) · [offline review UI](output/evaluation/review.html)). |
| **Phase 15 — Deployment Readiness** | Verified locally · Remote release pending | Loopback production checks, job limits, cancel/resume, backup/restore, and rollback ([operations guide](backend/README.md#phase-15-local-operations)). |

---

## Quick Start

### Prerequisites
- **Python 3.12+** (tested on macOS)
- **Node.js 22.12+** (tested with Node 24)
- An OpenAI API key *(optional — imports, search, persona/style analysis, timeline, and artifact review all run locally without any API key)*

### 1. Start the Backend

```sh
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

- Health check: [`http://127.0.0.1:8001/health`](http://127.0.0.1:8001/health) → `{"status":"ok"}`
- Interactive API docs: [`http://127.0.0.1:8001/docs`](http://127.0.0.1:8001/docs)
- SQLite database is created automatically at `backend/data/profiles/echo.db`.
- Semantic indexing uses a local `all-MiniLM-L6-v2` ONNX model via ChromaDB (~79 MB download on first nonempty index build; offline thereafter, with anonymized telemetry disabled).

### 2. Configure the LLM Provider *(for chat replies)*

Copy `backend/.env.example` to `backend/.env` and configure a model that supports the OpenAI Responses API and [Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs):

```env
LLM_PROVIDER=openai
OPENAI_API_KEY=your-local-key
LLM_MODEL=your-available-model
LLM_TIMEOUT_SECONDS=20
LLM_MAX_OUTPUT_TOKENS=1600
```

Restart Uvicorn after editing `backend/.env` (process environment variables take precedence). Never commit real `.env` files.

### 3. Open the Web Workspace

Keep the backend running on port **8001**. In a second terminal:

```sh
cd frontend
npm ci
npm run dev
```

Open [`http://127.0.0.1:5173/`](http://127.0.0.1:5173/) (Vite proxies API requests to FastAPI on the same origin).

#### Guided Workspace Flow
1. **Import:** Create a profile, click **Set up a chat**, and upload a `.txt` export (WhatsApp or undated speaker-labelled) or reuse a saved import.
2. **Confirm Speakers:** Select **I am** and **Model replies from**. Echo prepares your semantic index locally in the background while you review habits (supports **Cancel**, **Resume**, and **Retry**).
3. **Review Persona:** Inspect the suggested communication habits, expand **More patterns and personal cues** to edit optional cues, decide whether to share reply examples, and click **Enable persona and start chat**.
4. **Chat:** Start in **temporary mode** or click **Save chat** before sending the first message. Select **Remember for future chats** → **Save memory** to keep a single statement across chats.
5. **Inspect & Manage:** Click **Inspect sources** on cited replies, **View tone examples** on example-guided replies, or open **Tools** for **Transcript**, **Memory**, **Timeline**, **Persona**, **Style**, and **Review**.

---

## Architecture

```text
┌───────────────────────────────────────────────────────────────────────────┐
│                         React + TypeScript Workspace                      │
│   Chat (Temporary / Saved) · Guided Setup · Persona · Mood · Tools Drawer │
└────────────────────────────────────┬──────────────────────────────────────┘
                                     │ HTTP / JSON (Vite proxy → :8001)
┌────────────────────────────────────▼──────────────────────────────────────┐
│                             FastAPI Backend                               │
│                                                                           │
│  ┌──────────────┐   ┌──────────────┐   ┌───────────────────────────────┐  │
│  │   Parsers    │──▶│    SQLite    │──▶│ Local Analyzers & Generators  │  │
│  │  WhatsApp &  │   │ Profiles,    │   │ • Persona habits & cues       │  │
│  │  Undated TXT │   │ Messages,    │   │ • Writing style metrics       │  │
│  └──────────────┘   │ Sessions,    │   │ • Extractive summaries &      │  │
│                     │ Live Memory  │   │   event timeline              │  │
│                     └──────┬───────┘   └───────────────────────────────┘  │
│                            │                                              │
│            ┌───────────────┴───────────────┐                              │
│            ▼                               ▼                              │
│  ┌──────────────────────┐       ┌────────────────────────┐                │
│  │   Hybrid Retrieval   │       │  Reply-Example Search  │                │
│  │  ChromaDB (MiniLM) + │       │  Pair-scoped adjacent  │                │
│  │  Lexical / Urdu map  │       │  exchanges (opt-in)    │                │
│  └──────────┬───────────┘       └───────────┬────────────┘                │
│             └──────────────┬────────────────┘                             │
│                            ▼                                              │
│  ┌─────────────────────────────────────────────────────────────────────┐  │
│  │                    Shared Conversation Engine                       │  │
│  │  Plan Turn → Build Bounded Context → Generate (OpenAI / Local) →    │  │
│  │  Validate Exact Quotes, Grounding (City/Price/Denials) & Claims     │  │
│  └─────────────────────────────────────────────────────────────────────┘  │
└───────────────────────────────────────────────────────────────────────────┘
```

---

## Workflows & Capabilities

### Grounded Chat & Verification
- **Unified Turn Planning:** Every message starts with a structured planning call over bounded recent turns. Casual turns can invent and continue a present-day scene without polluting the evidence index.
- **Mixed Questions:** Asking *"How was your day and where did we first meet?"* splits the reply into conversational banter and source-backed recall, separating **Inspect sources** from casual text.
- **Strict Grounding:** Historical answers must cite retrieved message IDs or active live-memory IDs with **exact quotes**. City and price questions are checked against surrounding denials, cancellations, or proposals; a separate verification call confirms that citations support every factual claim before a turn is returned or saved (unsupported verdicts return HTTP `502`).
- **Bounds & Resilience:** Questions are capped at 220 characters; up to 8 recent turns (≤ 4,000 chars) and up to 3 reviewed summary hints are forwarded. Provider timeouts, connection errors, and 5xx responses retry once; rate limits return `429` with `Retry-After`, exhausted timeouts `504`, outages `503`, and model refusals `refused`.

### Temporary Chats, Saved Sessions & Live Memory
- **Temporary by Default:** The browser keeps up to 4 exchanges and mood state in tab memory via `temporary_context`. Reloading, closing, or switching chats clears it without creating a SQLite session.
- **Persistent Sessions:** Opt in via **Save chat** (`POST /profiles/{profile_id}/sessions`). Turns persist across restarts with optimistic concurrency (`session_revision`; stale writes return `409`), topic tracking, and duplicate/cooldown-controlled optional follow-up questions.
- **Independent Live Memory:** **Remember for future chats** saves explicit user statements (`source=live`) shared across sessions within the same profile, searchable via rarity-weighted keywords + Urdu/Roman Urdu aliases (up to 20 statements / 4,000 chars). Retracting or deleting a memory resets recent context, topics, and follow-ups across the profile.

### Transcript Formats & Migrations
- **WhatsApp Exports:** Supports standard dated WhatsApp exports with explicit `date_order` (`day-first` or `month-first`), multiline messages, Unicode, and source line preservation.
- **Undated Speaker-Labelled Text:** Choose **Speaker-labelled text (undated)** and list exact participant labels (one per line without trailing colons). Only standalone `Label:` lines start a message; timestamps remain `null` (**Date unknown**) and are never inferred.
- **Automatic Schema Upgrades:** On startup with an older SQLite DB, Echo creates a local backup (`backend/data/profiles/echo.pre-undated-<id>.db`) and upgrades transactionally with rollback on failure.

<details>
<summary><strong>Examples: Undated Transcript Format & Standalone CLI Parser</strong></summary>

#### Undated speaker-labelled input (`speakers: ["Sara", "Ali"]`)
```text
Sara:
Shall we study Python?
A checklist:
Practice functions

Ali:
Good idea.
```
*Only standalone lines matching a configured label plus `:` start a new message (`A checklist:` stays inside Sara's message).*

#### Standalone CLI parser (from `backend/` with `.venv` active)
```sh
python -m app.parser tests/fixtures/whatsapp_sample.txt \
  --date-order day-first \
  --output data/profiles/default/processed/sample.json
```
*(Refuses to overwrite an existing output file.)*

</details>

### Persona, Reply Examples, Mood, Style & Artifact Review
- **Persona (`Tools → Persona`):** Preview local speaker-pair observations across 9 habits before saving. Nicknames and familiarity cues default to **Do not use** and require explicit approval. Saved Style settings take precedence where the two overlap.
- **Reply Examples:** Opt-in per profile (**Share matching reply examples with the model**). Sends up to 3 short exchanges (≤ 900 chars) from the selected pair for tone guidance only—inspected via **View tone examples** and strictly isolated from factual citations.
- **Mood (`Echo's mood`):** Adapts energy and playfulness per chat, softens on topic changes, decays one step toward neutral every 30 minutes, and can be reset or disabled at any time without affecting persona or history.
- **Style & Review Panels (`Tools → Style`, `Tools → Review`, `Tools → Timeline`):** Measure speaker writing patterns locally (bounded to 1,000 messages / 100,000 chars), run offline sample diagnostics, browse chronological events, and confirm/correct/reject extractive summaries and reference candidates with optimistic revision checks (`409` on conflict; original generated records are always preserved).

<details>
<summary><strong>Examples: Key API Request Payloads (Import, Chat, Session, Live Memory, Style, Artifact)</strong></summary>

#### Import WhatsApp transcript (`POST /profiles/{profile_id}/imports`)
```json
{
  "title": "Python discussion",
  "date_order": "day-first",
  "transcript": "14/10/2026, 09:01 - Ali: Shall we study Python?\n14/10/2026, 09:02 - Sara: Yes, let's start with functions."
}
```

#### Stateless or session-backed chat (`POST /chat`)
```json
{
  "profile_id": "your-profile-id",
  "session_id": "your-session-id",
  "session_revision": 0,
  "message": "What were our Python plans?"
}
```

#### Explicit live memory in a saved session (`POST /chat`)
```json
{
  "profile_id": "your-profile-id",
  "session_id": "your-session-id",
  "session_revision": 1,
  "message": "For this demo, I am learning Python.",
  "remember": ["For this demo, I am learning Python."]
}
```
*(For temporary chats, send `{"content": "I prefer studying at night."}` to `POST /profiles/{profile_id}/live-memories`.)*

#### Enable reviewed style (`PATCH /profiles/{profile_id}/style`)
```json
{
  "revision": 1,
  "settings": {
    "enabled": true,
    "length": "brief",
    "tone": "casual",
    "emoji_usage": "occasional"
  }
}
```

#### Correct an artifact (`PATCH /profiles/{profile_id}/artifacts/{artifact_id}`)
```json
{
  "revision": 1,
  "status": "corrected",
  "content": "The conversation discusses plans to study Python."
}
```

</details>

---

## API Reference

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Health check (always public) |
| `POST` / `GET` | `/profiles` | Create or list profiles |
| `DELETE` | `/profiles/{profile_id}` | Permanently delete a profile, its records, and vector collection |
| `POST` | `/profiles/{profile_id}/imports` | Parse and store a WhatsApp or undated speaker-labelled transcript |
| `GET` | `/profiles/{profile_id}/conversations` | List imported conversations |
| `GET` | `/profiles/{profile_id}/messages` | Browse/search messages (`q`, `conversation_id`, `limit`, `offset`) |
| `GET` | `/profiles/{profile_id}/conversations/{conversation_id}/export` | Export a conversation as JSON |
| `GET` / `POST` / `DELETE` | `/profiles/{profile_id}/preparation` | Inspect setup status, start background indexing, or cancel preparation |
| `POST` | `/profiles/{profile_id}/memories/index` | Synchronously build or rebuild the profile's semantic index |
| `GET` | `/profiles/{profile_id}/memories/search` | Hybrid semantic + lexical search (`q`, `limit`, `min_score`) |
| `POST` | `/profiles/{profile_id}/artifacts/generate` | Generate extractive summaries and reference candidates |
| `GET` | `/profiles/{profile_id}/artifacts` | Browse artifacts (`kind`, `status`, `conversation_id`, `limit`, `offset`) |
| `GET` | `/profiles/{profile_id}/artifacts/timeline` | Browse chronological event timeline |
| `GET` / `PATCH` | `/profiles/{profile_id}/artifacts/{artifact_id}` | Inspect linked sources or confirm/correct/reject an artifact |
| `POST` | `/chat` | Generate a grounded/conversational reply (temporary or session-backed) |
| `POST` / `GET` | `/profiles/{profile_id}/sessions` | Create or list persistent chat sessions |
| `GET` | `/profiles/{profile_id}/sessions/{session_id}` | Read session revision, topic, turn count, and mood |
| `PATCH` | `/profiles/{profile_id}/sessions/{session_id}/mood` | Reset, enable, or disable adaptive mood for a session |
| `GET` | `/profiles/{profile_id}/sessions/{session_id}/turns` | Paginated history of saved turns |
| `GET` | `/profiles/{profile_id}/sessions/{session_id}/turns/{turn_id}/reply-examples` | Inspect tone examples used for a specific turn |
| `GET` / `POST` | `/profiles/{profile_id}/live-memories` | Browse active/retracted memories or save a standalone statement |
| `PATCH` / `DELETE` | `/profiles/{profile_id}/live-memories/{memory_id}` | Retract, reactivate, or permanently delete a live memory |
| `GET` | `/profiles/{profile_id}/persona/speakers` | List speaker labels in a selected `conversation_id` |
| `POST` | `/profiles/{profile_id}/persona/preview` | Preview local speaker-pair habits without saving |
| `GET` / `PUT` | `/profiles/{profile_id}/persona` | Read or replace the reviewed persona (revision-checked) |
| `GET` / `PATCH` | `/profiles/{profile_id}/style` | Read or update reviewed style settings (revision-checked) |
| `POST` | `/profiles/{profile_id}/style/analyze` | Analyze a speaker's writing statistics locally |
| `POST` | `/profiles/{profile_id}/style/evaluate` | Compare sample text against saved style settings and baseline |

---

## Testing & Evaluation

### Automated Test Suites (Offline, No API Key Required)

```sh
# Backend tests (from backend/ with .venv active)
python -m pip install -r requirements-dev.txt
python -m pytest -q

# Frontend tests, typecheck, and production build (from frontend/)
npm test
npm run build
npm run preview   # preview dist/ locally with backend on :8001
```

- All unit and integration tests use temporary databases, fictional transcripts, deterministic test embeddings, and mocked provider responses.
- The [GitHub Actions Checks workflow](https://github.com/iabasraza/Echo/actions/workflows/checks.yml) runs Python 3.12 `pytest` + `pip check` and Node 24 `npm ci`, `npm test`, TypeScript checks, and `npm run build` on every push to `main` and pull request.

### Opt-In Model & Retrieval Evaluations

| Evaluation | Command (from `backend/`) | What It Measures |
| --- | --- | --- |
| **Hybrid Retrieval Smoke Eval** | `python -m scripts.evaluate_retrieval` | Tests real `all-MiniLM-L6-v2` + lexical hybrid ranking on 7 English/Urdu/Roman Urdu queries (hybrid: **7/7** vs vector-only: **4/7**). |
| **Grounded Chat Eval** | `python -m scripts.evaluate_chat` *(or `--mlx-model /path/to/model`)* | Imports a 4-message fixture and runs 5 factual + abstention questions end-to-end through `/chat`. |
| **Phase 14 Fidelity Suite** | See [backend/scripts/fidelity/README.md](backend/scripts/fidelity/README.md) | Compares 29 fictional cases across 4 language groups; outputs [report.md](output/evaluation/report.md) and [review.html](output/evaluation/review.html). |

---

## Security, Privacy & Operations

- **External Processing Boundary:** When chat is configured, Echo sends the question, bounded recent turns, retrieved excerpts, speaker labels/timestamps, applicable reviewed summary hints, active live memories, mood cues, and (if opted in) up to 900 chars of reply examples to OpenAI with `store: false` *(not a zero-data-retention guarantee)*. Source archives and ChromaDB indexes stay local.
- **Bearer-Token Access Control (`ECHO_API_TOKEN`):** Leave unset for loopback-only development. Before exposing Echo beyond `127.0.0.1`, set a strong random token in `backend/.env` or the process environment. Every route except `GET /health` (including `/docs` and `/openapi.json`) then requires `Authorization: Bearer <token>` (constant-time verified, never logged). The frontend prompts for the token and holds it in tab memory until reload. Use HTTPS for any remote access.
- **Privacy-Safe Request Logs:** Every response includes `X-Request-ID`. Backend JSON logs record only method, route template, status, duration, and outcome—never bodies, queries, raw URLs, headers, client IPs, or profile/session IDs. Default Uvicorn access logs are disabled at startup.
- **Consistent Backups & Profile Deletion** (from `backend/`):

```sh
# Owner-only (0600) live SQLite backup
python scripts/manage_data.py backup --dest data/profiles/echo-backup.db

# Permanently remove a profile, its records, and vector snapshots
python scripts/manage_data.py delete-profile --profile-id <id>
```

See [Phase 15 Local Operations](backend/README.md#phase-15-local-operations) for concurrency limits, rate limits, restore procedures, and rollback steps.

---

## Project Structure

```text
Echo/
├── .github/workflows/checks.yml   # Python 3.12 + Node 24 CI pipeline
├── banner and logo/               # Project banner and brand assets
├── backend/
│   ├── app/
│   │   ├── main.py                # FastAPI entrypoint, middleware, and /health
│   │   ├── api.py                 # Profiles, imports, browsing, export, and memory index/search
│   │   ├── chat.py                # Chat endpoint and conversation orchestration
│   │   ├── generation.py          # Turn planning, reply generation, and localized reminders
│   │   ├── casual.py              # Casual chat classification and scene handling
│   │   ├── context.py             # Bounded history, summary hints, and factual context assembly
│   │   ├── claims.py              # Claim review and exact-quote citation validation
│   │   ├── grounding.py           # City, price, and denial verification against quoted sources
│   │   ├── retrieval.py           # Chunking, MiniLM embeddings, and ChromaDB snapshots
│   │   ├── lexical.py             # Rarity-weighted keyword matching and Urdu/Roman Urdu aliases
│   │   ├── memory_search.py       # Search indexing and ranking for active live memories
│   │   ├── reply_examples.py      # Separate pair-scoped search for conversational tone examples
│   │   ├── sessions.py            # Persistent sessions, turns, topics, and live memory CRUD
│   │   ├── mood.py                # Per-chat pace/humor state and 30-minute recovery
│   │   ├── persona.py             # Speaker-pair reply extraction and habit analysis
│   │   ├── persona_patterns.py    # Local pattern observations and cue candidates
│   │   ├── persona_api.py         # Profile-scoped persona preview and review routes
│   │   ├── style.py               # Writing statistics, reviewed settings, and local evaluator
│   │   ├── voice.py               # Shared persona/style prompt preference resolver
│   │   ├── artifacts.py           # Extractive summaries, references, and timeline extraction
│   │   ├── artifact_api.py        # Artifact generation, timeline, inspection, and review routes
│   │   ├── preparation.py         # Background history preparation, progress, cancel, and retry
│   │   ├── llm.py                 # Provider interface, OpenAI Responses adapter, and config
│   │   ├── database.py            # SQLAlchemy models and SQLite session management
│   │   ├── migrations.py          # Backed-up transactional SQLite schema upgrades
│   │   ├── security.py            # Bearer-token auth and per-process rate limiting
│   │   ├── observability.py       # Private X-Request-ID JSON logging and redaction
│   │   ├── maintenance.py         # Live SQLite backup and profile cleanup helpers
│   │   ├── parser/                # WhatsApp + undated speaker-labelled parsers & CLI
│   │   └── prompts/               # Turn planning, casual, grounded, and verification prompts
│   ├── scripts/
│   │   ├── fidelity/              # Phase 14 multi-language fidelity evaluation & review UI
│   │   ├── evaluate_retrieval.py  # Opt-in local embedding smoke evaluation
│   │   ├── evaluate_chat.py       # Opt-in end-to-end grounded chat evaluation
│   │   └── manage_data.py         # CLI for consistent backups and profile deletion
│   ├── tests/                     # Pytest suite with fictional fixtures and mocked providers
│   ├── data/profiles/             # Local SQLite DB and private data (Git-ignored)
│   ├── requirements.txt
│   ├── requirements-dev.txt
│   └── README.md                  # Detailed backend walkthrough and operations guide
├── frontend/
│   ├── src/
│   │   ├── App.tsx                # Profile selection, creation, and auth token prompt
│   │   ├── Workspace.tsx          # Chat workspace, sessions, mood, and source inspection
│   │   ├── ChatSetup.tsx          # Guided import, speaker confirmation, and persona review
│   │   ├── ImportPanel.tsx        # .txt file picker and existing import selector
│   │   ├── Preparation.tsx        # Background indexing progress, recovery, and model setup
│   │   ├── PersonaPanel.tsx       # Speaker selection, habit preview, and persona controls
│   │   ├── PersonaPatterns.tsx    # Observed pattern examples and cue approvals
│   │   ├── StylePanel.tsx         # Style analysis, reviewed settings, and local diagnostics
│   │   ├── ArtifactPanel.tsx      # Artifact generation, evidence inspection, and review
│   │   ├── TimelinePanel.tsx      # Chronological event timeline viewer
│   │   ├── Tools.tsx              # Tools drawer (Transcript, Memory, Timeline, Persona, Style, Review)
│   │   ├── temporaryChat.ts       # Tab-scoped temporary chat state manager
│   │   ├── api.ts                 # Typed API client, error references, and pagination
│   │   ├── reviewTypes.ts         # TypeScript contracts for style and artifact APIs
│   │   ├── styles.css             # Responsive workspace styling
│   │   └── *.test.tsx             # Vitest + React Testing Library regression suites
│   ├── vite.config.ts             # Local API proxy and Vitest configuration
│   └── README.md                  # Frontend setup and component guide
├── output/evaluation/             # Phase 14 evaluation reports, ratings, and review HTML
├── DEVELOPMENT_PLAN.md            # Active roadmap (Phases 8–15)
├── echo_project_handoff.md        # Original engineering milestones and architecture notes
└── README.md
```

---

## Current Limits & Further Reading

- **Evaluation & Release Gate:** Phase 14 automated checks pass locally, while human style/safety review and hosted-model evaluation remain pending before any remote release.
- **Embeddings & Languages:** Local `all-MiniLM-L6-v2` embeddings are primarily English-oriented; hybrid lexical matching improves Urdu/Roman Urdu recall, but multilingual quality still requires broader validation.
- **Group Chats & Deduplication:** Adjacent-message reply matching can misidentify recipients in group chats. Duplicate detection covers whole normalized files (not partially overlapping exports).
- **Import Limits & Hosting:** Browser `.txt` imports submit JSON up to 2,000,000 characters (8 MB client cap); multipart upload and PDF parsing are not implemented. Keep Echo bound to `127.0.0.1` for local use until remote deployment hardening is approved.

**Documentation:**
- [Development Plan (Phases 8–15)](DEVELOPMENT_PLAN.md)
- [Backend Walkthrough & Local Operations](backend/README.md)
- [Frontend Setup & Component Guide](frontend/README.md)
- [Phase 14 Fidelity Protocol](backend/scripts/fidelity/README.md)
- [Original Engineering Handoff](echo_project_handoff.md)

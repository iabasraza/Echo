<p align="center">
  <img src="banner%20and%20logo/echo.%20Signal%20Waves.png" alt="Echo — Signal Waves Banner" width="100%" />
</p>

<h1 align="center">Echo</h1>

<p align="center">
  <strong>Upload a chat transcript, choose a person, and talk with a grounded AI reflection of their voice.</strong><br/>
  Zero fine-tuning · Hybrid local retrieval · Cross-session memory · English, Urdu &amp; Roman Urdu
</p>

<p align="center">
  <a href="https://github.com/iabasraza/Echo/actions/workflows/checks.yml">
    <img src="https://github.com/iabasraza/Echo/actions/workflows/checks.yml/badge.svg?branch=main" alt="CI Checks" />
  </a>
  <img src="https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white" alt="Python 3.12+" />
  <img src="https://img.shields.io/badge/FastAPI-0.143-009688?logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=111" alt="React 19" />
  <img src="https://img.shields.io/badge/TypeScript-7-3178C6?logo=typescript&logoColor=white" alt="TypeScript" />
  <img src="https://img.shields.io/badge/Local--First-SQLite%20%2B%20ChromaDB-4f7363" alt="Local-First" />
</p>

<p align="center">
  <a href="#why-echo">Overview</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#design--workspace">Design</a> ·
  <a href="#tech-stack">Tech Stack</a> ·
  <a href="#quick-start">Quick Start</a> ·
  <a href="#configuration">Configuration</a> ·
  <a href="#privacy--security">Privacy</a>
</p>

---

> [!NOTE]
> **Ethical use:** Echo is an AI simulation grounded strictly in the chat transcript you provide — it is not the real person. Only upload conversations you have the right to use.

---

## Why Echo

Most persona chatbots either hallucinate generic traits or require expensive model fine-tuning. **Echo trains nothing.** Instead, it indexes your uploaded conversation locally on your machine and assembles a high-signal prompt on every turn — combining the person's real writing style, relevant past exchanges, ongoing Echo conversation memory, and turn-level conversational coaching in **a single LLM call**.

### Core Capabilities

| Capability | What it does |
| --- | --- |
| **Zero-Training Voice Mirroring** | Extracts cadence, tone, language mix, and up to 25 real reply examples from the transcript (`voice.py`). |
| **Hybrid Multilingual Retrieval** | Merges local ONNX vector search (`gte-multilingual-base`) with Urdu/Roman Urdu-aware lexical matching (`retrieval.py`, `lexical.py`). |
| **Cross-Session Echo Memory** | Remembers recent turns and topic-matched exchanges across all your Echo chats with that person (`memory.py`). |
| **Natural Dialogue & Initiative** | Coaches reciprocity and counter-questions per turn (`dialogue.py`), and optionally sends proactive openers or gentle follow-ups (`/chat/initiate`). |
| **Grounded Provenance** | Every reply stores and surfaces the exact transcript messages (**Related messages**) that informed it. |
| **Plug-and-Play Providers** | Works out of the box with an OpenAI API key (`gpt-4.1-mini` default) or any OpenAI-compatible server (Ollama, LM Studio, MLX, OpenRouter, Groq). |

---

## Architecture

Echo is a **local-first, two-tier web application**. Transcripts, vector snapshots, embeddings, and chat history never leave your local disk except for the minimal prompt context sent to your chosen LLM provider on each turn.

### System Overview

```mermaid
flowchart LR
    subgraph Client["Frontend · React 19 + Vite (127.0.0.1:5173)"]
        UI["Workspace & Chat UI"]
        Setup["Upload & Speaker Setup"]
        SettingsUI["Live Settings & Themes"]
    end

    subgraph API["Backend · FastAPI (127.0.0.1:8001)"]
        Router["REST Routers\n/profiles · /chat · /settings · /preparation"]
        Parser["Auto Parser\nWhatsApp & Labelled Text"]
        Prep["Background Indexer\npreparation.py"]

        subgraph Engine["Single-Call Context Engine"]
            Retrieval["Hybrid Retrieval\nChromaDB + Lexical RRF"]
            Voice["Voice & Style Profiler\nvoice.py"]
            Memory["Cross-Session Memory\nmemory.py"]
            Dialogue["Turn Pragmatics\ndialogue.py"]
        end

        Provider["LLM Provider Boundary\nllm.py"]
    end

    subgraph LocalData["Local Storage (backend/data/profiles/)"]
        SQLite[("SQLite\necho.db")]
        Chroma[("ChromaDB\nVector Snapshots")]
        ONNX["Local ONNX Model\ngte-multilingual-base"]
    end

    subgraph LLM["Model Provider"]
        OpenAI["OpenAI Responses API\n(default: gpt-4.1-mini)"]
        Compat["OpenAI-Compatible Server\n/chat/completions"]
    end

    UI & Setup & SettingsUI -->|Same-origin Vite proxy| Router
    Router --> Parser --> SQLite
    Router --> Prep --> ONNX --> Chroma
    Router --> Engine
    SQLite --> Retrieval & Voice & Memory
    Chroma & ONNX --> Retrieval
    Retrieval & Voice & Memory & Dialogue --> Provider
    Provider -->|OPENAI_API_KEY| OpenAI
    Provider -->|LLM_BASE_URL| Compat
```

### What Happens on a Single Message (`POST /chat`)

```mermaid
sequenceDiagram
    actor User
    participant App as React Workspace
    participant Chat as ChatService (chat.py)
    participant Local as SQLite + ChromaDB + ONNX
    participant LLM as Model Provider

    User->>App: Sends message
    App->>Chat: POST /chat (profile_id, session_id, revision, message)
    Chat->>Local: Load session history + participants + transcript
    Chat->>Local: Hybrid search (semantic ONNX + lexical overlap)
    Chat->>Local: Fetch cross-session Echo memory (recent + word-matched)
    Chat->>Chat: Build voice style + similar real examples + turn coaching cue
    Chat->>LLM: Single inference call (reply.txt + history + message)
    LLM-->>Chat: Generated reply
    Chat->>Local: Persist user & assistant turns + source message IDs
    Chat-->>App: Reply + sources + updated session_revision
    App-->>User: Renders reply with "Related messages" provenance
```

---

## Design & Workspace

Echo's interface is crafted for calm, long-form reading and natural conversation rather than generic chatbot chrome:

- **Dual Mineral-Green Themes** ([`theme.ts`](frontend/src/theme.ts), [`styles.css`](frontend/src/styles.css))
  - **Soft Sage (Day):** Warm archival parchment canvas (`#f6f7f4`) paired with Echo's deep pine navigation rail (`#2e3d36`) and muted sage accents (`#4f7363`).
  - **Quiet Pine (Night):** Low-glare dark sage palette designed for late-night conversations.
- **Focused Workspace** ([`Workspace.tsx`](frontend/src/Workspace.tsx))
  - Keyboard-accessible resizable sidebar rail with multi-profile switching, saved sessions, and AI-generated contextual chat titles.
  - Inline **Related messages** drawer showing the dated transcript snippets that grounded each reply.
- **Live Settings Panel** ([`SettingsPanel.tsx`](frontend/src/SettingsPanel.tsx))
  - Switch between **OpenAI API** and **OpenAI-compatible** servers, paste an API key at runtime, and tune temperature, max tokens, memory passages, style examples, Echo memory depth, and proactive messaging — all without touching code.

---

## Tech Stack

| Layer | Technologies |
| --- | --- |
| **Backend API** | Python 3.12+, FastAPI `0.143`, Uvicorn `0.54`, Pydantic v2 `2.14`, HTTPX `0.28` |
| **Storage & Persistence** | SQLite + SQLAlchemy `2.1` (with schema migrations), ChromaDB `1.5`, FileLock `4.2` |
| **Local Embeddings & Search** | ONNX Runtime `1.32`, Hugging Face `tokenizers`, quantized `gte-multilingual-base` (~360 MB, downloaded once) |
| **Frontend** | React `19.3`, TypeScript `7`, Vite `8.3`, custom CSS design tokens (zero heavy UI framework overhead) |
| **Testing & Quality** | Pytest (137 backend tests with offline fake embeddings/LLM), Vitest `5` + React Testing Library (14 frontend tests), GitHub Actions CI |

---

## Quick Start

You need **Python 3.12+** and **Node.js 22.12+**.

### 1. Clone and install

```sh
git clone https://github.com/iabasraza/Echo.git
cd Echo
```

**Backend:**

```sh
cd backend
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
cp -n .env.example .env
```

**Frontend:**

```sh
cd ../frontend
npm ci
```

### 2. Plug in your API key

Open `backend/.env` and add your OpenAI key:

```env
OPENAI_API_KEY=sk-your-key-here
```

`LLM_MODEL` defaults to **`gpt-4.1-mini`** automatically — no extra model config required.

> [!TIP]
> Prefer not to edit `.env`? You can start the servers right away and paste your API key directly in **Settings -> AI Model** inside the app. (Keys entered in the UI stay in memory for the current session; put them in `backend/.env` to persist across restarts.)

<details>
<summary><strong>Using a local or OpenAI-compatible server (Ollama, LM Studio, MLX, OpenRouter, Groq)</strong></summary>

Set `LLM_PROVIDER`, `LLM_BASE_URL`, and `LLM_MODEL` in `backend/.env` (or configure them in **Settings -> AI Model**):

```env
LLM_PROVIDER=openai_compatible
LLM_BASE_URL=http://127.0.0.1:8080/v1
LLM_MODEL=your-model-name
# Optional for local servers; required for hosted OpenAI-compatible APIs:
OPENAI_API_KEY=
```

</details>

### 3. Run Echo

Start the backend and frontend in two separate terminals:

```sh
# Terminal 1 — from backend/ with .venv active
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

```sh
# Terminal 2 — from frontend/
npm run dev
```

Open **<http://127.0.0.1:5173/>** in your browser:

1. Create a profile and upload a chat export (`.txt`).
2. Pick who you want to talk to (and your own name in the chat).
3. Wait a moment while Echo prepares the local index (the first run downloads the ~360 MB multilingual embedding model once), then start chatting.

---

## Supported Transcript Formats

Just upload the `.txt` file — [`app/parser/auto.py`](backend/app/parser/auto.py) detects the format and date order automatically:

- **WhatsApp exports:** `14/10/2026, 09:01 - Ali: hello` (automatically distinguishes `DD/MM` vs `MM/DD` dates and skips media/deleted placeholders).
- **Speaker-labelled plain text:** `Sara: hello` or a `Sara:` header line above her message.

---

## Configuration

All environment variables live in [`backend/.env.example`](backend/.env.example):

| Variable | Default | Description |
| --- | --- | --- |
| `OPENAI_API_KEY` | *(empty)* | API key for OpenAI (or Bearer token for an OpenAI-compatible provider). |
| `LLM_PROVIDER` | `openai` | `openai` (Responses API) or `openai_compatible` (`/chat/completions`). |
| `LLM_MODEL` | `gpt-4.1-mini` | Model identifier (defaults to `gpt-4.1-mini` for `openai`). |
| `LLM_BASE_URL` | *(empty)* | Base URL (e.g. `http://127.0.0.1:8080/v1`) when `LLM_PROVIDER=openai_compatible`. |
| `LLM_TIMEOUT_SECONDS` | `60` | Provider HTTP timeout (`1`–`180` seconds). |
| `LLM_MAX_OUTPUT_TOKENS` | `1600` | Maximum tokens per reply (`256`–`4096`). |
| `LLM_TEMPERATURE` | `0.8` | Sampling temperature (`0.0`–`1.5`). |
| `ECHO_API_TOKEN` | *(empty)* | Optional Bearer token protecting all endpoints except `/health`. |
| `ECHO_REQUIRE_HTTPS` | `0` | Set to `1` behind TLS (requires `ECHO_API_TOKEN`). |

---

## Privacy & Security

- **Local-first storage:** Transcripts, SQLite databases, and ChromaDB snapshots live exclusively in `backend/data/profiles/` (gitignored).
- **Secrets stay out of the database:** Non-secret UI preferences persist in SQLite, while API keys are never written to SQLite.
- **Private observability:** Structured request logs record latency, status codes, and provider call counts — never message text or credentials.
- **Loopback by default:** Keep servers bound to `127.0.0.1`, or enable `ECHO_API_TOKEN` and `ECHO_REQUIRE_HTTPS=1` before exposing Echo over a network.
- **Backup & deletion:** Built-in CLI at `backend/scripts/manage_data.py` supports clean SQLite backups and full profile deletion (see [Backend guide](backend/README.md)).

---

## Project Structure

```text
Echo/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app, lifespan, middleware, /health
│   │   ├── api.py               # Profiles, transcript imports, speakers, people
│   │   ├── chat.py              # Single-call reply & proactive initiation service
│   │   ├── retrieval.py         # Local ONNX embeddings + ChromaDB + hybrid RRF search
│   │   ├── lexical.py           # Multilingual tokenization (English, Urdu, Roman Urdu)
│   │   ├── voice.py             # Style profiling, real reply examples & openers
│   │   ├── memory.py            # Cross-session Echo conversation memory
│   │   ├── dialogue.py          # Turn-level conversational pragmatics & coaching
│   │   ├── sessions.py          # Chat sessions, optimistic revisions & AI titles
│   │   ├── preparation.py       # Background indexing worker & status polling
│   │   ├── settings.py          # Runtime model & context settings API
│   │   ├── llm.py               # OpenAI & OpenAI-compatible provider client
│   │   ├── database.py          # SQLAlchemy models & SQLite session management
│   │   ├── migrations.py        # Safe local schema upgrades
│   │   ├── security.py          # Bearer token auth, HTTPS enforcement, rate limits
│   │   ├── observability.py     # Privacy-safe structured request logging
│   │   ├── parser/              # Auto-detecting WhatsApp & labelled-text parsers
│   │   └── prompts/             # reply.txt & initiate.txt prompt templates
│   ├── scripts/manage_data.py   # Backup and profile deletion CLI
│   └── tests/                   # 137 offline pytest unit & integration tests
├── frontend/
│   ├── src/
│   │   ├── App.tsx              # App shell, profile bootstrap & token prompt
│   │   ├── Workspace.tsx        # Main chat workspace, sidebar & source drawer
│   │   ├── SettingsPanel.tsx    # Live profile, chat, memory, model & theme settings
│   │   ├── ChatSetup.tsx        # Guided import & speaker selection flow
│   │   ├── ImportPanel.tsx      # File upload & existing transcript picker
│   │   ├── PeoplePanel.tsx      # Target & user speaker selector
│   │   ├── Preparation.tsx      # Index progress bar & model connection helper
│   │   ├── History.tsx          # Searchable imported transcript viewer
│   │   ├── theme.ts             # Soft Sage (Day) / Quiet Pine (Night) theme manager
│   │   └── api.ts               # Typed API client
│   └── vite.config.ts           # Dev server & same-origin API proxy
└── .github/workflows/checks.yml # Automated backend & frontend CI checks
```

---

## Testing & Verification

All tests run completely offline with fake embeddings and a fake LLM — no API key or model download required.

```sh
# Backend tests (from backend/ with .venv active)
python -m pip install -r requirements-dev.txt
python -m pytest -q

# Frontend tests & production build (from frontend/)
npm test
npm run build
```

---

## Further Reading

- **[Backend Guide](backend/README.md)** — Deep dive into the message pipeline, API docs (`/docs`), and backup/restore runbook.
- **[Frontend Guide](frontend/README.md)** — Component map and frontend development scripts.

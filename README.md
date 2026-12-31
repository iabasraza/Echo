<p align="center">
  <img src="banner%20and%20logo/echo.%20Signal%20Waves.png" alt="Echo" width="100%" />
</p>

# Echo

[![Checks](https://github.com/iabasraza/Echo/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/iabasraza/Echo/actions/workflows/checks.yml)

Upload a chat, pick a person from it, and talk with an AI version of them. It
answers in their words, phrases and style, and it remembers the chat you uploaded.
It works in English, Urdu and Roman Urdu.

Echo is an AI simulation, not the real person. Use chats you have the right to use.

## How it works

1. **Upload.** Echo reads a WhatsApp export or a speaker-labelled text file into a local database.
2. **Prepare.** It splits the chat into passages and indexes them on your computer.
3. **Chat.** For each message, Echo finds related passages and similar past replies,
   describes how the person writes, and asks the AI model for one reply.

Nothing is trained. Everything the model knows about the person comes from the chat itself.

## Run it

You need Python 3.12+ and Node.js 22.12+.

**1. Backend**

```sh
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp -n .env.example .env
```

**2. Pick a model** in `backend/.env`.

OpenAI:

```env
LLM_PROVIDER=openai
OPENAI_API_KEY=your-key
LLM_MODEL=your-model
```

Or a model on your own Mac (Apple silicon). Run `pip install mlx-lm`, start
`./scripts/start_local_llm.sh` in its own terminal, and use:

```env
LLM_PROVIDER=openai_compatible
LLM_BASE_URL=http://127.0.0.1:8080/v1
LLM_MODEL=mlx-community/gemma-4-e4b-it-4bit
```

The script downloads Gemma 4 E4B (about 5 GB) the first time. In our small test it wrote
much better Urdu than Qwen3 4B. Set `ECHO_LOCAL_MODEL` to use another model.
Ollama and LM Studio also work through `LLM_BASE_URL`.

**3. Start both servers**, each in its own terminal:

```sh
# from backend/, with .venv active
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

```sh
# from frontend/
npm ci
npm run dev
```

Open <http://127.0.0.1:5173/>. Preparing your first chat downloads the search model
(about 360 MB, once).

## Privacy

- Your chats, the search index and saved conversations stay in `backend/data/profiles/`, which Git ignores.
- With OpenAI, each message sends your text, recent turns and related parts of the
  imported chat to OpenAI. With a local model, nothing leaves your computer.
- Keep the servers on `127.0.0.1`, or set `ECHO_API_TOKEN` first.

## More

- [Backend guide](backend/README.md): code map, API, backups
- [Frontend guide](frontend/README.md)
- [Original project idea](echo_project_handoff.md)

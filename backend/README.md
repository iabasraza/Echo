# Echo backend — development walkthrough

Echo runs a local HTTP server, parses WhatsApp exports, stores imported
messages in SQLite, and retrieves passages by meaning with local embeddings.
It also generates reviewable extractive summaries and reference candidates.
These features run locally without an API key. The sixth checkpoint adds
provider-backed grounded chat, which requires local configuration for real replies.
The seventh adds persistent sessions and explicit live memory. Saving memories and
browsing sessions work locally; provider-generated follow-up replies still require configuration.
The eighth adds local style analysis and reviewed presentation settings for replies.

## Setup (macOS/Linux)

From the repository root:

```sh
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

The virtual environment keeps this project's Python packages separate from
other projects. Activate it again whenever you open a new terminal.

## Run

From `backend`, with the virtual environment active:

```sh
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

Open <http://127.0.0.1:8001/health>. The response should be:

```json
{"status": "ok"}
```

Open <http://127.0.0.1:8001/docs> to explore and call the endpoint interactively.
Stop the server with **Ctrl+C**. A request to `/` returns 404 because no root
page is defined; use `/health` or `/docs`.

We use port 8001 because another local process was already using 8000 during
setup. If 8001 is occupied, choose another port and update the browser URL.

## Understand the code

- `app/__init__.py` marks `app` as a Python package.
- `app/main.py` creates the FastAPI application and defines its first route.
- `@app.get("/health")` connects an HTTP GET request at `/health` to `health()`.
- `health()` returns a Python dictionary, which FastAPI serializes as JSON.
- `dict[str, str]` describes the return value's key and value types.
- `async def` defines a coroutine that FastAPI can await when handling a request.
- `app.main:app` tells Uvicorn to load the `app` object from `app/main.py`.
- `--reload` restarts the development server when Python files change.
- `127.0.0.1` makes the server accessible only on this computer.

The health response confirms that the server can handle a request. It does not
query the database or check an AI provider. Database storage is covered in the
third checkpoint below; the sixth checkpoint covers the separate chat provider.

## Second checkpoint: WhatsApp transcript parsing

From `backend`, activate the virtual environment and run the fictional sample:

```sh
source .venv/bin/activate
python -m app.parser tests/fixtures/whatsapp_sample.txt --date-order day-first --output data/profiles/default/processed/sample.json
```

Open the output JSON to inspect four records: a system notice and three messages.
Sara's two-line message remains one record. The output folder is excluded from
Git because real imports and derived files may contain private conversations.
The parser refuses to overwrite an existing output; choose a fresh output path
when running again.

For your own export, put the `.txt` file in
`data/profiles/default/raw/` and replace the sample path in the command.
Use `--date-order month-first` for exports where `04/05/2026` means April 5.
Use `day-first` where it means May 4. Two-digit years use Python's convention:
00–68 mean 2000–2068, and 69–99 mean 1969–1999.

Supported headers include:

```text
14/10/2026, 09:01 - Ali: Hello
[14/10/2026, 9:01:00 PM] Ali: Hello
```

The parser supports 12- and 24-hour time, optional seconds, two- or four-digit
years, and slash, dot, or hyphen date separators. It preserves file order,
Unicode text, multiline content, media placeholders, and timestamped notices.
Each record contains the original text block and source line numbers for review.
Line endings are normalized to newlines. Timestamps have no timezone because the
export does not provide one.

Unreadable headers, invalid dates, and nonblank text before the first message
produce errors with line numbers. An arbitrary continuation line is retained as
message text. A pasted line that looks exactly like an export header is ambiguous
and will begin a new record. Sender detection uses the first `: ` separator;
names containing that separator and system notices containing it need review.
These are common-format rules, not a guarantee for every WhatsApp locale.
We should validate a redacted real sample before importing your full history.

The parser can run independently from the terminal. The third checkpoint also
uses it when importing transcript text through the HTTP API.

### Parser tests

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

The tests exercise message boundaries, date ambiguity, Unicode, system notices,
invalid input, JSON export, and protection against overwriting source files.

## Third checkpoint: persistent conversations

Install the updated requirements and restart the server before trying these
endpoints. The SQLite file is created automatically at
`backend/data/profiles/echo.db`, independent of the launch directory. This
checkpoint uses that fixed local path. Startup now loads LLM configuration from
`backend/.env`; database and embedding paths remain fixed.
One database holds all profiles, with queries scoped to the selected profile.
The database and imported data are excluded from Git.

### Try it in the interactive docs

1. Open <http://127.0.0.1:8001/docs>.
2. Expand `POST /profiles`, click **Try it out**, and submit
   `{"name": "Learning profile"}`. Copy the returned `id`.
3. Expand `POST /profiles/{profile_id}/imports`. Paste the profile ID into the
   path field and submit this body:

   ```json
   {
     "title": "Python discussion",
     "date_order": "day-first",
     "transcript": "14/10/2026, 09:01 - Ali: Shall we study Python?\n14/10/2026, 09:02 - Sara: Yes, let's start with functions."
   }
   ```

4. Use `GET /profiles/{profile_id}/messages` with that profile ID. Set `q` to
   `functions` to find Sara's message. Leave optional fields unset for all messages.
5. Repeat the import: HTTP **409** means it was already saved. No duplicates
   are added. Restart the server and browse again to confirm the data persists.
6. Use the conversation `id` returned by the import to call
   `GET /profiles/{profile_id}/conversations/{conversation_id}/export`.
   It returns all records as JSON, including stable message IDs and source text.

### What the database does

- A **profile** groups a dataset. Profile names need not be unique; IDs are unique.
- A **conversation** represents one import, with its title, date order, source
  fingerprint, message count, and time range.
- A **message** stores the parsed fields plus a stable ID and conversation ID.
- A **transaction** commits the conversation and all its messages together;
  any failure rolls the import back.
- A **unique constraint** prevents the same source fingerprint from being
  imported twice into a profile, including under concurrent requests.

Duplicate detection ignores BOM and newline-style differences. It detects
repeated whole transcripts, not partially overlapping exports. Changing the
date-order selection does not bypass duplicate detection; there is no correction
or deletion API yet. Source messages have no edit endpoint.

`GET /profiles` lists profiles, and `GET /profiles/{profile_id}/conversations`
lists their imports. Message browsing supports `limit` (1–200), `offset`, an
optional `conversation_id`, and `q` for literal substring search in message text.
SQLite's default case-insensitive matching handles ASCII letters; this is not
semantic or multilingual case-folded search. Within each conversation, messages
are returned in original export order. Export returns a full conversation and
is intended for small local datasets at this stage.

Invalid input returns HTTP 422; missing profiles/conversations return 404.
Import accepts transcript text in JSON, up to 2,000,000 characters. File upload,
authentication, and remote deployment are later work. Keep the server bound to
`127.0.0.1` until access controls are added. Historical imports remain separate
from live chat memory stored in separate tables by the seventh checkpoint.

Run `python -m pytest -q` for the parser and API/storage checks, including
restart persistence, profile isolation, rollback, duplicates, and export fidelity.

## Fourth checkpoint: semantic retrieval

Keyword search matches characters in a message. Semantic retrieval turns both
passages and questions into **embeddings** (numeric vectors), then ranks nearby
vectors in ChromaDB. It returns historical passages, not a generated AI reply.

Install the updated `requirements.txt` and restart the server. In `/docs`:

1. Import one or more conversations into a profile.
2. Run `POST /profiles/{profile_id}/memories/index` for that profile.
3. Run `GET /profiles/{profile_id}/memories/search` with a question in `q`, such
   as `What are our plans for learning to code?` for the Python sample.
4. Inspect each hit's `text`, `score`, `messages`, and `spans`. A span points
   to a message ID and zero-based, end-exclusive character offsets in its text.
   Original source line numbers remain available in the returned messages.

Search accepts `q` (1–220 characters, nonblank), `limit` (1–20, default 5), and
`min_score` (0–1, default 0.2). Score is cosine similarity clipped to 0–1;
it is not a probability or factual confidence. A stricter threshold may remove
weak results, including relevant ones. Semantic search does not replace checking
the retrieved text before making historical claims.

### Index and model lifecycle

- SQLite messages remain authoritative. Embedding vectors are stored separately
  in `backend/data/profiles/chroma/`, with a snapshot pointer in SQLite.
- Each chunk groups up to three nearby messages within one conversation and is
  bounded to 220 characters, including speaker labels. Long messages split into
  adjacent segments with source offsets. System notices and recognised media-only
  placeholders are excluded; media contents are not understood.
- The embedding interface allows another provider later. This version uses
  Chroma's ONNX `all-MiniLM-L6-v2` model with short inputs and batches of 32.
  It is primarily an English model; multilingual retrieval quality is unverified.
- The first nonempty index build downloads the model archive (about 79 MB).
  Files are cached at `backend/data/profiles/models/all-MiniLM-L6-v2/`.
  No transcript text is sent to an embedding API. Chroma telemetry is disabled.
- The model and Chroma client load only when needed. Normal imports, keyword
  search, and health checks work without downloading a model.
- The direct `/memories/index` endpoint is synchronous. A complete new snapshot is published
  only after all embedding batches are saved. A failed build leaves the previous
  snapshot selected; partial vector data is cleaned up on a best-effort basis.
- Every rebuild reads the source records again. Adding an import makes the index
  stale. Missing/stale indexes or changed embedding models return 409 until rebuilt.
  A failure to load the model or vector store returns 503, with details in server logs.
- An empty or system-only profile can be indexed and returns no hits without a
  model download. Profile IDs scope index contents and returned source records.
- Successful older snapshots are retained so concurrent readers can finish.
  Automatic cache pruning is not implemented; repeated rebuilds consume disk.
  The index is derived data and can be rebuilt from SQLite. Do not delete the
  source database when clearing vector/model caches.

If a slow connection interrupts the model download, indexing returns 503. Retry
after checking connectivity; the model archive is checksum-verified by Chroma.
Keep this service on localhost: authentication and background indexing jobs are
not part of this checkpoint.

### Verify real-model ranking

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m scripts.evaluate_retrieval
```

The default test suite uses fake embeddings to test retrieval mechanics without
network access. The separate evaluation uses the real model, fictional restaurant,
airport, and programming conversations, and three paraphrased questions. It uses
a temporary database while retaining the local model cache. Passing those three
cases is a smoke check; representative conversation/language evaluation remains
necessary before relying on retrieval for generated answers.

## Fifth checkpoint: summaries and structured references

These features use local deterministic rules and require no model download.
They create derived artifacts in a new SQLite table, leaving imported records
and the semantic index unchanged. The table is added automatically at startup;
existing profiles and conversations are retained.

### Try generation and review

1. In `/docs`, choose an existing profile or import this fictional transcript:

   ```json
   {
     "title": "Study plans",
     "date_order": "day-first",
     "transcript": "14/10/2026, 09:01 - Ali: Shall we study Python tomorrow?\n14/10/2026, 09:02 - Sara: Yes, Python practice sounds useful.\n14/10/2026, 09:03 - Ali: Our meeting is tomorrow at the library."
   }
   ```

2. Run `POST /profiles/{profile_id}/artifacts/generate`. Optionally set
   `conversation_id` to process only that import. The result reports `created`,
   `refreshed`, and `preserved` counts.
3. Run `GET /profiles/{profile_id}/artifacts`. Filter by `kind` (`summary`,
   `person`, `event`, `topic`) or review `status`. Pagination uses `limit` (1–200)
   and `offset` (0 or greater).
4. Inspect an artifact using `GET /profiles/{profile_id}/artifacts/{artifact_id}`.
   `sources` contains the current citations' full messages and source line numbers;
   `generated_sources` contains the original generated citations' messages.
5. PATCH that artifact with its latest revision, for example:

   ```json
   {"revision": 1, "status": "corrected", "content": "Plans to study Python and meet at the library."}
   ```

6. Generate again. The correction, its ID, and its reviewed status are preserved.
   Pending artifacts are refreshed; new conversations receive new artifacts.

### What is generated

- **Summaries:** divide the original ordered records into groups of 20, exclude
  system notices, blank messages and recognised media-only placeholders, and
  choose up to three distinct message texts using recurring vocabulary. Selected
  excerpts appear in original order. At most 500 characters from each message
  are quoted, with explicit markers for omitted text. This can omit important
  details; it is a compact extract, not a comprehensive or abstractive summary.
- **People:** speaker labels from the export, including source message IDs.
  A label is not a verified real-world identity. Mentions of new people inside
  message bodies are not resolved or automatically linked to participants.
- **Topics:** up to five candidate keywords per conversation, ranked by the
  number of messages using a term after English stopword filtering.
- **Events:** messages containing whole-word cues such as meeting, appointment,
  exam, flight or trip (singular or plural), plus some Roman Urdu and Urdu
  equivalents such as `mulaqat`, `shaadi` or `امتحان`. The excerpt includes the
  matched cue. A mention may
  describe a proposal, denial, past event or hypothetical situation; no event
  occurrence or calendar date is inferred.

The method is labelled `extractive-rules-v2`. These rules are inspectable and
reproducible; phrasing outside the cue list is missed, and model-written
summaries remain future work. System-only conversations produce no artifacts.
Run generation again to apply new cues to already imported conversations.

### Event timeline

`GET /profiles/{profile_id}/artifacts/timeline` lists event records from all of
a profile's conversations, with `limit` (1–200) and `offset`. Rejected events are
left out. Each item carries its conversation title, linked source messages and
`mentioned_at`, the earliest source message time. That is when the event was
mentioned, not when it happens: "exam tomorrow" is not turned into a date.
Events are ordered by `mentioned_at`; those from undated transcripts come last
with `mentioned_at: null`, and `undated_total` counts them. The timeline is
read-only and is not used as chat evidence.

### Review rules and provenance

All generated artifacts begin `pending`. References carry `uncertain=true`,
whereas summary excerpts carry `uncertain=false` because their text is extracted
directly; this does not establish that claims made by the speaker are true.
Uncertainty describes the generation method and stays unchanged after review.

Use `confirmed` or `rejected` without supplying edits. Use `corrected` with
`content`, `source_message_ids`, or both. Corrected citations must be nonempty
and belong to the artifact's conversation. IDs from another conversation or
profile are rejected with 422. Source links validate provenance membership;
the server cannot prove that a human-written correction is supported by them.

Each PATCH requires the current `revision`, increments it on success, and returns
409 for a stale edit. Regeneration also increments revisions on refreshed pending
records. Reviewed records, including rejected ones, are protected from automatic
regeneration. Original generated content and source IDs remain available alongside
the latest correction. Intermediate edit history is not stored.

Generation is synchronous and transactional. Failures roll back the generated
batch. Missing profiles/artifacts return 404. The endpoints inherit the existing
localhost-only development setup and have no authentication yet.

These artifacts are review data and are not automatically embedded. The sixth
checkpoint uses eligible reviewed summaries as hints alongside retrieved messages.
Run
`python -m pytest -q` to verify generation, evidence inspection, correction,
review persistence, conflict handling, and transaction rollback.

## Sixth checkpoint: LLM integration and RAG

The [conversation engine](#conversation-engine) decides when to retrieve
history. `app/llm.py` defines the provider interface and an OpenAI Responses API
adapter. `app/chat.py` coordinates generation and verification.
`app/prompts/grounded_chat.txt` contains the grounding and uncertainty instructions.

### Configure and ask a question

Edit `backend/.env` using `.env.example` as a guide. Set `OPENAI_API_KEY` and
`LLM_MODEL` locally; do not put credentials in a request body or commit them.
The selected model must support Responses API Structured Outputs and be available
to your API project. No default model is selected. Restart after configuration
changes. Process environment variables override file values; file loading does
not mutate the process environment.

Optional settings are `LLM_PROVIDER=openai`, `LLM_TIMEOUT_SECONDS=20` (1–60),
and `LLM_MAX_OUTPUT_TOKENS=1600` (256–4096). These settings are validated at
startup; invalid values must be corrected before the app can start. Missing keys
do not prevent startup or local features, but provider-backed answers return 503.
Database and embedding paths are still fixed; legacy `DATABASE_URL` and
`EMBEDDING_MODEL` variables are not read.

After importing and indexing a profile, open `/docs` and submit `POST /chat`:

```json
{
  "profile_id": "your-profile-id",
  "message": "What were our plans for learning to code?",
  "recent_turns": [],
  "min_score": 0.3
}
```

The current request requires a nonblank question of 1–220 characters. It retrieves
at most five passages. `min_score` is a similarity cutoff between 0 and 1, not a
confidence threshold. Missing/stale indexes return 409; nonexistent profiles
return 404. Build/rebuild the profile's index through the existing index endpoint.

### Context and evidence boundaries

- Only selected source spans are sent as historical evidence, with message IDs,
  speaker labels and timestamps. Full messages may be returned in debug `context`,
  but hidden text outside those spans cannot validate a model citation.
- `recent_turns` accepts up to eight turns with roles `user` or `assistant`, each
  containing 1–1,000 characters. The latest complete turns fitting a 4,000-character
  content budget are retained. `history_trimmed` reports whether older turns were
  omitted. Client-supplied history is not an authenticated historical record.
- Up to three confirmed/corrected summary hints are included, each capped at 600
  characters, only when all citation IDs occur in retrieved sources. Pending and
  rejected artifacts and person/topic/event candidates are excluded. Hints are
  labelled derived context, not independent proof.
- Instructions tell the model to treat retrieved material, speaker labels,
  summary hints, and recent turns as untrusted data; distinguish claims from
  events; avoid impersonation and invented quotations; and acknowledge missing
  or conflicting evidence. This is not a guarantee against prompt injection.

An answered response includes exact-quote `citations`, retrieved `context`, used
`summary_ids`, provider `model`, and `status=answered`. The server rejects replies
with missing citations, unknown message IDs, or quotes outside the supplied
excerpts. Citation lists are deduplicated. This verifies provenance only, not
semantic entailment or completeness of every historical claim.

After planning, empty retrieval skips recall generation and returns a localized
reminder (`model=null` for a reminder alone). Session requests can additionally
use live memory as described below. The model may also signal insufficient
evidence after reading the passages. In either case status is
`insufficient_evidence` and citations are empty. Model refusals return `refused`.
Malformed JSON, incomplete responses, schema violations and citation failures
return 502 without exposing an unvalidated generated answer.

### Provider behavior and privacy

Chat uses HTTPS requests to OpenAI with Structured Outputs and `store:false`.
The provider receives the question, selected excerpts and source metadata,
bounded recent turns and eligible summary hints. The API key is sent only as an
authorization header; Echo does not log credentials or raw upstream errors.
`store:false` does not establish zero retention; provider policies still apply.
Imports, artifact generation, and embeddings continue to run locally.

Timeouts, connection failures and upstream 5xx responses have at most one retry
with a 0.25-second delay. Rate limits are forwarded as 429 with a bounded numeric
`Retry-After` value (or 30 seconds when unavailable), without an immediate retry.
Exhausted timeouts return 504; connectivity, access/configuration and provider
outages return 503. Other rejected requests return 502 with sanitized messages.
Requests are synchronous and there is no streaming yet.

Requests without session fields remain stateless. The seventh checkpoint below
adds stored turns, topic tracking, optional follow-ups and explicit live memory.
The eighth checkpoint below adds reviewed style settings without changing evidence rules.

### Verification for this checkpoint

Run `python -m pytest -q`. Tests use real local SQLite/ChromaDB with deterministic
test embeddings and mocked OpenAI HTTP responses. They exercise prompt assembly,
schema payloads, recent-turn bounds, reviewed hints, citation provenance,
unsupported questions, profile isolation, failures, refusals and retry behavior.
No live OpenAI call has been made for this checkpoint, as requested. Real model
access, latency, answer quality and grounding behavior still require evaluation
using a locally configured key and representative, appropriately chosen examples.

The request schema follows the official [Structured Outputs guide](https://developers.openai.com/api/docs/guides/structured-outputs).

## Seventh checkpoint: persistent conversations and live memory

Three new SQLite tables hold `ChatSession`, `ChatTurn`, and `LiveMemory` records.
Startup adds these tables without modifying imported messages. Historical
retrieval and artifact generation still read the original transcript tables;
chat turns and live memories are not added to the historical vector index.

### Start and continue a session

Create a session with `POST /profiles/{profile_id}/sessions` and a JSON body such
as `{"title":"Learning chat"}`. The returned session has `revision=0` and
`turn_count=0`. Supply `session_id` and `session_revision` together on `/chat`:

```json
{
  "profile_id": "your-profile-id",
  "session_id": "your-session-id",
  "session_revision": 0,
  "message": "What were our Python plans?",
  "allow_follow_up": true
}
```

Use the returned revision on the next exchange. Session requests reject nonempty
`recent_turns` because the server loads its own history. With no session fields,
the existing stateless contract still works. Creating a session does not require
a model key. Import-based replies still need a current historical index; a session
with no imported conversations can use its live memory without building an index.

Every accepted session exchange stores one user turn and one assistant turn,
including response status, historical/live citations, model name, and an optional
follow-up question. Uncertainty replies, refusals and memory acknowledgements are
also saved. Provider errors, invalid citations and stale-index errors save nothing.
Saving both turns, new memories, topic state and the revision is one transaction.

The session revision prevents stale and concurrent writes. A conflict returns
409 without inserting a partial exchange. If another request wins while a model
call is in progress, the losing generated reply is discarded; provider usage may
already have occurred. After a lost network response, inspect the saved turns
before retrying with a new revision to avoid repeating an accepted message.

`GET /profiles/{profile_id}/sessions` supports `limit` and `offset`.
`GET /profiles/{profile_id}/sessions/{session_id}` returns the current revision,
topic, mood and turn count. `/turns` under that session returns ordered, paginated
turns (`limit` 1–200, `offset` 0 or greater). IDs are scoped to the profile.

### Conversation mood

API 0.14 returns `mood` on `POST /chat` and individual session reads. Echo's
delivery starts neutral and enabled. Energy and playfulness range from -3
to 3. The planner identifies a request for quiet, a supportive exchange,
banter, celebration, a subject switch or a check-in using the existing
planning call. A cue moves each signal by at most one step. A switch
moves both toward zero. Asking about the current mood leaves it unchanged.
Every 30 minutes since the last adjustment brings each signal one step
closer to zero, including time while the server is stopped.

Use `PATCH /profiles/{profile_id}/sessions/{session_id}/mood` with
`{"revision": 2, "action": "reset"}`. Actions are `reset`, `disable` and
`enable`. Disabling clears the state. Reset keeps the enabled setting.
A successful edit returns the session with a new revision for subsequent
chat requests. It creates no turn and preserves the follow-up cooldown.
Conflicts return 409, including an in-flight reply overtaken by a reset.

Only the latest saved state and adjustment time are kept in `session_moods`,
created automatically on startup. Mood changes commit with the exchange.
Refusals, explicit memory saves and pure recall do not advance the mood.
Retracting a live memory clears active moods across the profile and keeps
disabled settings. Deleting a session's profile removes its state.

The conversational draft can receive pace and humor guidance. Check-ins
can supply the expected pace to the conversational reviewer. Mood is never
passed to retrieval, factual generation or source verification. It cannot
add a live memory. Reviewed voice and follow-up controls remain in effect.

A stateless client can pass the returned `mood` object back with `recent_turns`.
Omit it to start neutral or pass `{"enabled": false}` to disable. No mood is
stored for these requests. Saved session requests reject client mood overrides.

## Temporary chats and retention

API 0.15 supports the browser's default temporary mode. Omit session fields and
send `temporary_context: {}` on the first `POST /chat`. On later turns send the
returned `temporary_context`, `mood` and up to eight `recent_turns` (1,000
characters each, 4,000 total). The browser tracks follow-up cooldown locally.
Closing or switching the chat discards those values. The server writes no
conversation data. Configured providers still receive the selected context.

This mode allows recall of explicitly saved statements and returns approved
tone examples inline in `reply_examples` for inspection. Ordinary stateless
API requests without `temporary_context` keep their original behavior. When a
memory is withdrawn, stale temporary context yields 412. Discard the previous
turns and mood before retrying. Saved requests use their session revision.

To remember a statement without a session, use
`POST /profiles/{profile_id}/live-memories` with `{"content":"I prefer tea."}`.
The only field is the user's statement, 1–220 characters. Echo stores and
indexes it under the profile with null session and turn IDs. No model is called.
The SQLite upgrade preserves the IDs and provenance of earlier memories.
`DELETE /profiles/{profile_id}/live-memories/{memory_id}` removes a statement
and its search terms. Removing an active statement resets recent context as
retraction does. Saved transcripts and earlier quoted citations remain visible.

### Stored history, topic hints and follow-ups

Prompt history uses the last eight stored turns. Each is capped at 1,000 content
characters for the prompt; only the newest complete capped turns fitting 4,000
characters are forwarded. Full turn text remains stored. `history_trimmed` reports
omission or truncation. The generated follow-up question is stored separately
and appended to its assistant turn when preparing history, within that same cap.

The topic is an English-stopword-filtered keyword label (up to 120 characters)
from the latest recall question. Its original query is retained internally.
When planning identifies a historical continuation, retrieval combines that
query with the new message, bounded to 220 characters. `retrieval_query` exposes the query used.
This does not resolve arbitrary pronouns, languages, or complex topic changes.

The model returns an optional `follow_up_question` field. The server suppresses
it if the caller sets `allow_follow_up=false`, if a question was asked too recently,
or if its normalized text repeats one of the last ten session follow-ups, recent
assistant text, or the current user message. At least two accepted exchanges must
intervene between follow-up questions. Questions are not returned after uncertainty,
refusals or memory acknowledgements. Prompt instructions require relevant questions
without invented premises; relevance and semantic duplicate detection are not
programmatically verified. The cooldown applies to persisted session exchanges.

### Save and recall live information

Live memories are explicit user statements. Send a dedicated request such as:

```json
{
  "profile_id": "your-profile-id",
  "session_id": "your-session-id",
  "session_revision": 0,
  "message": "For this demo, I am learning Python.",
  "remember": ["For this demo, I am learning Python."]
}
```

Replace the revision with the session's current value. Each entry must be a
nonblank exact excerpt from `message`, up to 220 characters. At most three entries
are accepted; duplicates within the request are removed. A session is required.
The request returns `status=memory_saved`, `saved_memory_ids`, and the new revision.
It is acknowledged locally without retrieval or a provider call, even with no
imports or model key. It is a save action; ask any accompanying question separately.

Each memory saved through `/chat` links to its originating user turn. Assistant text is not automatically
promoted into facts. The same assertion may be saved again in another turn, keeping
its separate provenance. There is no automatic extraction, merge, conflict
resolution, or general cross-session history sharing.

Recall ranks all active memories across the same profile by rarity-weighted query term
matches, including the transcript search vocabulary’s Urdu/Roman Urdu aliases.
Follow-ups use the session topic. Recency breaks ties and fills unused slots.
The prompt includes up to 20 memories within 4,000 content characters. Session history itself stays session-specific. The prompt
labels memories `source=live`, with source turn and session IDs when available, and treats them as
unverified user statements. For a live-only claim the model must use
`live_citations=[{"memory_id":"...","quote":"exact excerpt"}]`, while imported
claims use the existing `citations` array with historical message IDs. Mixed replies
can use both arrays. Unknown IDs, mismatched quotes and live IDs passed off as
historical citations are rejected with 502. This verifies source membership, not
whether a generated claim follows logically from it or is true.

The response's `live_memory_context` shows the memories supplied to the model.
Older memories remain stored but may not be included by this recency policy.
There is no semantic live-memory index yet. If both retrieved historical evidence
and selected live memory are empty, Echo skips recall generation.
Current-message assertions and old chat replies alone do not qualify as evidence.

Browse `GET /profiles/{profile_id}/live-memories` with `active`, `limit`, and
`offset` filters. PATCH `/profiles/{profile_id}/live-memories/{memory_id}` with
`{"active":false}` to retract, or `true` to reactivate. Content is immutable through
this endpoint; save a replacement explicitly and retract the old entry. Retraction
excludes a memory from future live evidence but does not erase original turns,
past replies or citations. If a cited memory is retracted during generation, the
reply is rejected with 409 and no new turns are committed.

Configured model requests now also send selected live memories, stored recent
turns, and topic/follow-up hints to the external provider. Explicit memory saves
remain local. Source data stays excluded from Git. Authentication, data deletion
and deployment hardening remain future work; keep using localhost.

### Verification

Run `python -m pytest -q`. Session tests cover persistence, topic-aware retrieval,
history/memory budgets, follow-up cooldowns, profile and session isolation,
memory provenance/retraction, stale and concurrent requests, and rollback.
The older stateless chat tests remain in the suite. LLM behavior continues to use
mocks; no hosted-model evaluation has been run, and real multi-turn conversational
quality remains unverified. Style controls are covered in the eighth checkpoint below.

## Eighth checkpoint: configurable writing style

Style analysis measures text patterns, not personality or identity. The application
keeps three distinct things: measured source statistics, suggested settings, and
the settings you actually review/enable. Only the latter can reach the model prompt.
There is one current style configuration per profile, shared across its sessions.
Creating a separate profile allows a separate configuration.

### Analyze, review and enable

1. Read `GET /profiles/{profile_id}/style`. Without a saved record, revision is 0,
   settings are neutral and disabled, and analysis is null. GET does not create data.
2. Run `POST /profiles/{profile_id}/style/analyze`:

   ```json
   {"revision": 0, "speaker": "Ali"}
   ```

   Use an exact speaker label from the profile's messages. An optional
   `conversation_id` restricts the scope to one import. The current revision is
   required; the example assumes a new profile style.
3. Inspect `analysis.metrics`, `common_words`, `common_phrases`, `common_emojis`,
   source IDs, sample flags, and `suggested_settings`. This saves a new revision
   but does not enable style or replace existing reviewed settings.
4. PATCH `/profiles/{profile_id}/style` with the current revision and chosen fields:

   ```json
   {
     "revision": 1,
     "settings": {
       "enabled": true,
       "length": "brief",
       "tone": "warm",
       "emoji_usage": "occasional",
       "preferred_words": ["haan", "python"]
     }
   }
   ```

5. Submit a normal stateless or session `/chat` request. Answered model replies
   return a `style` snapshot of the revision/settings requested. This does not
   certify that the model followed them. Refusals and memory acknowledgements return `style=null`.

PATCH merges only supplied settings. Empty/null fields, unknown keys, unsupported
values, and sentence-like preferred words return 422. A stale revision returns
409. Manual settings can be saved without analyzing any transcript. New analyses
refresh only statistics/suggestions, preserving active settings and their enabled
state. A different analyzed speaker does not automatically replace active settings.

### Available controls

| Setting | Values |
| --- | --- |
| `enabled` | `false` by default; explicit enable/disable |
| `length` | `brief`, `balanced`, `detailed` |
| `tone` | `neutral`, `casual`, `warm`, `formal` |
| `punctuation` | `standard`, `light`, `expressive` |
| `emoji_usage` | `none`, `occasional` |
| `capitalization` | `standard`, `mostly_lowercase` |
| `language` | `match_user`, `english`, `urdu`, `roman_urdu`, `english_urdu_mix` |
| `preferred_words` | At most ten individual words, each at most 32 characters |

Preferred words allow letters and internal apostrophes/hyphens, not sentences,
digits, emoji or arbitrary instruction text. They are optional diction hints;
the model must not invent a fact or force a topic to use one. Language is a manual
choice; the analyzer always suggests `match_user`. Tone stays neutral in suggestions
because the rules do not establish a speaker's emotional intent.

### What the analyzer measures

The method is `writing-patterns-v1`. It samples up to 1,000 records for the selected
speaker, ordered by conversation start time/ID and source sequence. System notices,
blank text and recognised media-only placeholders are excluded. Each usable text
is capped at 1,000 characters; the combined text budget is 100,000 characters.
`sample_truncated` reports omitted/truncated records or text, and `sample_limited`
flags fewer than 20 usable messages. Statistics reflect that bounded sample.

- Length is measured using whitespace-delimited word units and characters.
- Terminal punctuation measures the final non-whitespace character. A message
  ending in an emoji after punctuation may not count as terminally punctuated.
- Common words use case-folded letter tokens and English stopword filtering;
  `occurrences` counts tokens. Phrases are normalized two/three-word sequences
  found in at least two messages. Their `message_count` is document frequency,
  with up to three example source message IDs each. They are not exact quotations.
- Emoji detection uses broad Unicode ranges and counts codepoints approximately.
  Joined sequences, modifiers, flags and text symbols are not grapheme-aware;
  ASCII emoticons are not counted as emoji.
- Script buckets distinguish ASCII Latin letters, Arabic-script alphabetic
  characters, both, or neither. Digits/punctuation alone do not establish Arabic
  script. This cannot distinguish Urdu from Arabic or English from Roman Urdu.
- Lowercase rate considers only messages containing cased characters. Uncased
  scripts do not imply a lowercase preference.

Suggestions use transparent thresholds: median words ≤10 suggests brief, ≥30
suggests detailed; otherwise balanced. Terminal punctuation below 30% suggests
light punctuation. Emoji in at least 10% of messages suggests occasional emoji.
At least five sampled messages and ≥75% lowercase cased messages suggest mostly
lowercase. Repeated common words become optional vocabulary suggestions. These
are starting points for review, not validated linguistic classifications.

`analysis_stale` compares the analyzed scope's imported-conversation fingerprint
with the current source set. Profile-wide analyses can become stale after any new
import; conversation-scoped analyses remain tied to that conversation. Staleness
does not silently disable or replace reviewed preferences. Reanalyze with the
latest revision to refresh the sample.

### Separation from evidence and turn history

The prompt receives only validated enabled settings under `presentation_style`.
It does not receive raw analysis, source phrases, or the analyzed speaker's name
as style material. Existing retrieved messages can still contain those details
independently as evidence. Style changes neither retrieval queries nor source
selection, citation checks, live-memory labels, or follow-up cooldowns. No output
post-processing rewrites facts or citation quotes to force a style.

Source messages, embeddings and artifacts remain unchanged. Generated text stays
new assistant dialogue; no style option claims it is an authentic message from
the selected speaker. Uncertainty/refusal/save acknowledgements remain neutral.

Two additive SQLite tables hold `ProfileStyle` and `TurnStyle`. For an answered
session reply with active style, the exact requested settings/revision are saved
with the assistant turn in the same transaction as the exchange. `/turns` includes
this snapshot, so later settings changes do not relabel past replies. User turns,
old turns, and fixed acknowledgements have `style=null`.

### Local evaluation

Use `POST /profiles/{profile_id}/style/evaluate` with a candidate reply:

```json
{"text": "haan, python practice sounds good 🙂"}
```

The result returns observed metrics, source baseline metrics when available,
staleness, preferred-word presence, and simple checks against saved settings.
These checks run even when settings are disabled, allowing local inspection:
brief ≤40 whitespace word units; balanced ≤120; detailed ≥40. Emoji budgets are
zero codepoints for none or at most two for occasional. Mostly-lowercase checks
require all cased text to be lowercase; names and exact quotes may trigger a flag.
Do not change authentic quotes just to pass a diagnostic.

The endpoint does not call a model, save the candidate text, gate chat replies,
or score tone, language identity, semantic similarity or factual grounding.
Comparing a full generated reply with short source messages has obvious length
differences; treat the numbers as inspection aids, not a likeness score.

Run `python -m pytest -q` for analysis/scoping, revisions, settings review,
staleness, bounds, prompt/evidence separation and immutable turn snapshots. Actual
hosted-model style quality remains untested because generation still uses mocks.
## Ninth checkpoint — browser workspace

The React/Vite/TypeScript workspace now lives in `../frontend`. Start this backend
on `127.0.0.1:8001`, then run `npm ci` and `npm run dev` from that directory.
Open <http://127.0.0.1:5173/>. Vite proxies the existing `/profiles`, `/chat`, and
`/health` routes; API contracts and server-side credential handling are unchanged.

The interface opens temporary chats by default. Use **Tools** to search
transcripts, inspect citations, reopen persona settings and manage explicit
live memories. Existing sessions remain in the chat menu. A missing key leaves
the draft intact. See the [frontend guide](../frontend/README.md).

### Guided setup and background preparation

API 0.16 adds `GET /profiles/{profile_id}/preparation`. It returns a state
(`empty`, `pending`, `running`, `failed` or `ready`), completed and total
chunk counts while running, the enabled persona's target speaker and a
`model_configured` flag. The flag checks the presence of provider settings
without exposing a key or making a provider call. It cannot verify credentials.

After importing a file or selecting a saved conversation the browser sends
`POST /profiles/{profile_id}/preparation`. A 202 response reports the current
state. Repeated starts reuse an active job or an up-to-date snapshot. The
browser checks progress once a second during the build. Speaker selection and
persona preview stay available while the background task runs. The original
`POST /profiles/{profile_id}/memories/index` still forces a synchronous rebuild.

Progress belongs to the local server process. Reopening the tab rejoins active
work. Following a process restart, Echo checks the stored source fingerprint,
embedding model and collection size. A missing or outdated snapshot can be
rebuilt from SQLite without another upload. Interrupted batches start over.
An import arriving during the build invalidates the candidate snapshot. Retry
uses the current profile's imports. Unsaved persona edits stay in the tab only.

## Tenth checkpoint — style and artifact review in the browser

The **Style** tab analyzes an exact participant label in a selected scope, shows
bounded/stale sample information, and keeps suggestions separate from the editable
settings. Copying suggestions never enables an inactive style. Saving reviewed
settings sends the current revision; sample checks use the saved revision and make
no provider call. Manual configuration works without analysis or imports.

The **Review** tab generates summaries/references, filters/paginates records,
shows current and original generated evidence, and supports confirm, reject,
content correction, and same-conversation source-ID corrections. Unsaved edits
block confirm/reject until saved as a correction or explicitly discarded.
Regeneration preserves reviewed records. Existing API contracts are unchanged.

Both panels retain drafts on validation errors and revision conflicts. A conflict
blocks further writes until an explicit reload discards local edits and loads the
latest database revision. No automatic retry is made. Switching panels discards
unsaved drafts; navigation/profile switches are locked during review writes.

Verification: **146 backend tests and 18 frontend tests pass**, plus TypeScript
validation and the production build. Direct HTTP smoke checks with fictional data
verified style analysis, explicit enablement, local checks, artifact sources,
correction, stale writes, and reviewed-record preservation. The browser tool's URL
security policy blocked visual QA for these panels. Hosted-model behavior remains
mocked; no hosted model request was made.

Next is quality and deployment readiness: authentication/access controls, structured
logging, backups/deletion procedures, and reproducible deployment. Keep both
development servers on loopback until those controls exist.


## Undated transcript checkpoint — API 0.8.0

Use the existing import route with a second explicit format:

```json
{
  "title": "Fictional undated notes",
  "transcript_format": "speaker-labelled",
  "speakers": ["Sara", "Ali"],
  "transcript": "Sara:\nStudy Python.\nA checklist:\nPractice functions\n\nAli:\nGood idea."
}
```

Omit `date_order` for undated input; WhatsApp imports still require it and default
to `transcript_format: "whatsapp"`. `speakers` is required only for undated input:
1–50 exact labels, each at most 200 characters, without colons. Unused/invalid
labels and content before the first known label return 422 without saving anything.

The undated layout has a standalone `Name:` label and body text on subsequent
lines. Only configured labels split messages. An ordinary colon-ending content
line stays in the current message; matching speaker-label content is inherently
ambiguous. Inline `Name: text` is not recognized as an undated boundary. Empty
source messages are preserved, then excluded by the existing retrieval/style
usability rules. No dates are fabricated: `timestamp`, `raw_timestamp`, and the
conversation's date range/date order are null. `source_type` is `speaker_labelled`.
Export, browsing, retrieval context, artifact provenance, style analysis, and chat
all accept these records. Model context explicitly treats null dates as unknown.

The JSON export CLI supports the same format:

```sh
python -m app.parser sample.txt --format speaker-labelled \
  --speaker Sara --speaker Ali --output data/profiles/undated.json
```

Output files still cannot overwrite the input or an existing export.

### Existing SQLite databases

Startup detects the legacy non-null timestamp schema. A consistent SQLite backup
is created beside the database as `echo.pre-undated-<id>.db` before changes.
The transactional migration makes timestamps/date order optional and adds the
conversation format with `whatsapp` as the legacy default. It preserves existing
rows, unique/foreign-key constraints, indexes, and triggers. A foreign-key check
runs before commit; errors roll back the whole upgrade. Repeated startup does not
repeat a successful upgrade or create more backups. Keep backups private under
the ignored `data/profiles/` directory. Fresh databases use the new schema directly.

Verification: **163 backend tests and 19 frontend tests pass** with a successful
TypeScript/production build. New tests cover undated parsing and source fidelity,
Unicode/multiline/blank messages, validation/duplicates/isolation, restart persistence,
export/indexing/artifacts/style, mocked grounded chat, CLI export, and legacy
migration backup/rollback/idempotence. A private user-provided file was validated
only in memory; its contents are not fixtures, committed data, or hosted-model input.
Browser visual QA remains pending under the previously reported URL-policy block.


## Request logging and CI — API 0.9.0

Every HTTP request gets a new server-generated 32-character `X-Request-ID`.
Responses include it, including validation errors, handled service errors, and
unhandled 500 responses. The web interface displays validated references on API
failures. Match that reference to the backend terminal record:

```json
{"timestamp":"2026-10-24T09:00:00+00:00","event":"http_request","request_id":"00000000000000000000000000000000","method":"GET","route":"/profiles/{profile_id}/messages","status":200,"duration_ms":4.2,"outcome":"completed"}
```

The timestamp is UTC, and duration measures application handling through response
completion or failure. `outcome` is `completed`, `error`, or `cancelled`; a handled
503 completes normally while retaining status 503. Cancellation before response
headers uses diagnostic status 499; that is a log convention, not a response sent
to a disconnected client. A failure after response headers retains the status
already sent, with `outcome: "error"`. Unknown routes log `<unmatched>` and unknown
methods log `OTHER`. Lifespan/WebSocket traffic does not produce HTTP records.

### Privacy boundary

Only the fixed fields above are logged. Route parameters stay placeholders;
search terms, raw paths/URLs, bodies, credentials, cookies, incoming request IDs,
client addresses, and exception messages/tracebacks are omitted. References are
newly generated, not copied from untrusted request headers. Startup configures one
JSON stdout handler without changing the root logger. Default `uvicorn.access`
is disabled to prevent a parallel raw-URL log. Uvicorn's repeated ASGI exception
tracebacks are redacted, and retrieval failures now use fixed messages without
profile IDs or provider exception text. Unhandled errors return generic JSON and
a matching reference, while still propagating to the ASGI server.

This covers Echo's request records and the specified server/retrieval errors.
Other third-party libraries, reverse proxies, custom handlers, shell tracing, or
log collectors need their own privacy review. Logs go to stdout; no log database,
retention policy, or external telemetry service is added. Treat operational logs
as private. To investigate a failure, locate its reference, route, and status,
then reproduce with a fictional/redacted input in a test.

The middleware uses Starlette's pure ASGI interface, retaining streaming and
exception propagation ([Starlette middleware](https://www.starlette.io/middleware/)).

### Automated checks

`.github/workflows/checks.yml` runs on main-branch pushes, pull requests, and
manual dispatch. Backend and frontend jobs run independently on Ubuntu 24.04:

- Python 3.12: install `requirements-dev.txt`, `pip check`, and `pytest -q`.
- Node 24: `npm ci`, `npm test`, and `npm run build` (includes TypeScript checks).

The checkout/setup actions use pinned commit hashes, the token has contents-read
permission only, and no repository secrets are supplied. Backend tests receive
empty hosted-model credentials and offline model-hub mode. The real embedding
smoke-evaluation script is not run. No private database/transcript or build/test
artifact is uploaded. This adds check runs, not branch protection or deployment.

Reproduce the jobs locally from the respective directories:

```sh
# backend (activated Python environment)
python -m pip install -r requirements-dev.txt
python -m pip check
HF_HUB_OFFLINE=1 OPENAI_API_KEY='' LLM_MODEL='' python -m pytest -q
```

```sh
# frontend
npm ci
npm test
npm run build
```

Local verification: **173 backend tests and 21 frontend tests pass**, plus
`pip check` and the production build. Logging regressions cover references and
field allowlisting, sensitive bodies/headers/queries/IDs, safe 500 responses,
exception propagation, setup idempotence, concurrent requests, cancellation,
non-HTTP passthrough, and redacted retrieval failures. Client tests cover displaying
valid references and ignoring malformed ones. No hosted model request is made.

See the [active development plan](../DEVELOPMENT_PLAN.md) for next steps.

## Conversation engine

API 0.12 keeps the `POST /chat` input and status values. Aside from explicit
memory saves, the provider first receives the message, up to eight recent turns
within the existing 4,000-character budget and the previous kind of reply.
The structured plan identifies ordinary conversation, a simulated present,
recall or a mixed request, plus intent and language. No transcript retrieval
runs for purely conversational replies. Explicit saves still stay local.

- `app/context.py` bounds history and gathers evidence. Mixed questions use
  the original words of the recall request when the planner identifies a
  matching span. Otherwise retrieval uses the full user message.
- `app/generation.py` applies the same reviewed voice to both parts. A
  simulated day can continue over the last two conversational exchanges.
  Recent turns supply context only. With no history or insufficient evidence,
  Echo acknowledges the gap in the selected language and can ask for a reminder.
  Existing imports still require a current index for recall.
- `app/claims.py` checks generated conversation for unsupported personal claims.
  It validates historical and live quotes against their respective sources
  and independently checks the recall text against those quotes. A failed
  check returns 502 before either part is persisted. A typical reply takes
  three model calls, or five for a mixed reply with evidence.
- `status=casual` covers the conversational part alone. In mixed replies
  `answered` or `insufficient_evidence` describes the recall part. The added
  `conversational_length` counts Unicode code points in the opening conversational
  text. The browser separates this from the sourced answer or reminder. A
  `turn_contexts` table stores the boundary, kind and intent for session replies.
  Startup creates the table without changing existing turns.

The planner and reviewers can make mistakes. A separate output guard can also
reject benign wording. Generated scenes never become imported sources or live
memories. Test with `python -m pytest -q tests/test_chat.py`. Set
`ECHO_TEST_MLX_MODEL` to a local MLX model directory to also check English,
Roman Urdu and Urdu planning and a historical negation with real inference.

## Conversation persona

API 0.11 adds one optional, versioned persona per profile. Existing databases
gain two tables at startup. No imported messages or saved settings are rewritten.
The following paths are relative to `/profiles/{profile_id}/persona`.

- `GET /speakers?conversation_id=...` lists labels from that import.
- `POST /preview` accepts `conversation_id`, `user_speaker` and `target_speaker`.
  It returns counts, up to three general examples, and one example for each
  observed pattern or personal cue (240 characters per side, with source IDs).
  It performs no writes, embedding or model calls.
- `GET` on the base path returns the saved configuration or `null`.
- `PUT` on the base path saves a complete reviewed configuration. Start at
  revision 0. Later writes must supply the current revision. A stale write
  returns 409. Save with `enabled` set to false to turn it off.

Example PUT body for a fictional import (replace the ID and labels):

```json
{
  "conversation_id": "example-id",
  "user_speaker": "Ali",
  "target_speaker": "Sara",
  "revision": 0,
  "enabled": true,
  "habits": {
    "address": "tum",
    "reply_length": "brief",
    "questions": "occasional",
    "humor": "playful",
    "greeting": "salaam",
    "comfort": "offer_support",
    "disagreement": "softened",
    "language_switching": "mix_english_roman_urdu",
    "topic_initiation": "suggest_activity"
  }
}
```

The analyzer uses the first 1,000 usable text pairs in source order where the
target immediately follows the user. It never bridges intervening participants,
notices or omitted media. Adjacency alone cannot prove the intended recipient.
Question marks, laughter markers, Urdu forms of address and median word count
are rough signals. They cannot establish a relationship or a person's identity.

### Observations and review

The five additional settings above are optional. Existing four-field profiles
remain valid. The preview separates counts and examples in `observations` from
estimates in `suggestions`. The analyzer counts one match per pattern category
per reply. A new setting is suggested only when it has at least two matches
and leads outright in that category. You can edit these choices or omit them.

| Optional habit | Observed signals |
| --- | --- |
| Greeting | Casual hellos, salaam variants or time-of-day greetings at the start |
| Comfort | Offers to listen, acknowledgment and reassurance phrases |
| Disagreement | Explicit direct or softened disagreement phrases |
| Language switching | Changes between scripts across a pair, mixed scripts in a reply or common English and Roman Urdu words together |
| Topic initiation | Phrases that introduce another subject or suggest an activity |

These are local rules. Scripts do not identify languages reliably, laughter
does not always indicate humor, and a phrase such as "by the way" is only a
proxy for a topic change. No event, personality diagnosis or relationship
is inferred as fact.

The preview lists up to five single-word nickname candidates and possible
friendly, respectful or affectionate tone cues in `candidates`. These are never
included in suggestions. The explicit PUT fields `habits.approved_nickname`
and `habits.approved_familiarity` must match candidates for the selected roles
and import. Omit a field on the next PUT to revoke it. The server rejects
unmatched choices with 422. Changing either role clears the browser draft.

Both generation paths use the same reviewed voice. The provider receives
only applicable, enabled preferences under `response_habits`, including the
actual nickname only if explicitly approved. Sample dialogue requires a
separate choice. Counts and role labels stay out of the voice settings. Style takes priority on overlapping
preferences. Support turns omit greeting and topic-opening hints. A distinct
trailing question in a social answer is removed before review when follow-ups
are disabled. The model may still ignore hints or ask a standalone question.

Historical retrieval independently includes source messages and their labels.
The persona cannot supply evidence or change search scope. Stored assistant
turns retain the applied revision and habits, even after later changes.
Profile deletion also removes the persona, its grants and turn references.

## Reply example search

API 0.13 adds a separate local search for writing samples. To opt in, include
`"share_reply_examples": true` alongside `"enabled": true` on the persona PUT.
This field requires a JSON boolean. False or omission on PUT revokes sharing,
as does disabling the persona. GET omits the field when sharing is off.
A grant belongs to one saved revision. The browser clears the choice on a role
or transcript change. Existing personas start with sharing off.

For conversation and the conversational portion of mixed messages, Echo scans
usable adjacent exchanges in the selected import, from the user role to the
target role. It compares the incoming message with the original prompts.
A continuation can also use the previous user request. Matching uses normalized
words, a small set of English, Urdu and Roman Urdu equivalents, and optional
local embedding similarity for the 30 strongest candidates. Word matches work
without downloading a model or building a historical index. The shortlist
can miss paraphrases. High similarity does not establish that events match.

The conversational draft receives up to three distinct `reply_examples`.
Each includes at most 120 characters of the prompt and 180 of the reply.
Recognized unapproved nickname and familiarity cues in replies are filtered.
This is **not redaction**. Either excerpt can include names or other private
information. The examples go only to conversational generation. Planning,
factual generation, verification and the citation allowlist exclude them.
For a mixed message, factual search runs first and its message IDs are
excluded from example selection. Factual search remains profile-wide and
may independently retrieve any imported message as evidence. Stale indexes
return 409 and unavailable historical search returns 503.

Both `POST /chat` and the turns listing return `reply_example_sources` with
the import ID, both message IDs, original timestamps (null for undated
imports), a match score and the `reply_example` source label. The session
stores only references in `turn_examples`. To inspect the original excerpts
used, open `GET /profiles/{profile_id}/sessions/{session_id}/turns/{turn_id}/reply-examples`.
Earlier references survive persona changes. Only the current revision can
use the `example_sharing` grant for future requests. Startup creates both
tables automatically. Run `python -m pytest -q tests/test_reply_examples.py`
to exercise consent, provenance, speaker isolation and failure handling.

### Reviewed voice and conversation evaluation

An enabled persona with rare questions suppresses unsolicited follow-ups on ordinary
chat and support turns. A question explicitly requested as the reply can still stand
alone. A brief persona guides the model toward roughly ten words unless the user
has selected a separate presentation length. Comfort instructions reflect the
reviewed preference and nearby approved examples.

For shared examples, a copied line of four or five normalized tokens or an overlapping
six-token passage triggers one recovery attempt without the raw samples. Another copy
returns HTTP 502 before saving. Short common phrases and paraphrases can pass this check.

Urdu example matching requires a word or known cross-script match before boosting
the English embedding model's score. For an explicit practice question Echo uses
the current conversation and reviewed preferences and omits archived samples.
This keeps an unrelated subject from replacing the active topic. The language
setting takes precedence over automatic script and code-switching cues.
For Urdu questions such as “din kaisa guzra?” and “kia kr rhy ho?”, the planner
can distinguish everyday activity from a question about Echo's mood. Example
search then looks for similar day or activity questions. Shared words like
`kar` alone can otherwise pull an unrelated booking into a casual reply.
For mock interviews in Urdu or mixed language, Echo can anchor the question to
a job explicitly named in the user's preceding message. If the draft loses the
role or presumes experience, Echo can ask about a skill needed for that role.
The complete question still goes through verification.

On Urdu, Roman Urdu and mixed support turns an enabled persona can recover from
a copied, malformed or unsupported draft with a short local acknowledgement.
The fallback uses the reviewed comfort preference or a cue from the closest
approved example. For informal Roman Urdu reassurance with `tum`, it can say
“himaat karo, tum karlo gy”. Formal tone and `aap` use separate wording.
Persona preview recognizes variants such as `himmat rakho`, `tum kar loge` and
`tum karlo gy`. The user still chooses which habits to save. Echo checks the
fallback for copying and unsupported claims before returning or storing it.
Provider refusal, rate limits and network errors retain their normal handling.

### Evidence checks for historical replies

For recognized city and price requests, Echo looks for a relevant affirmative
statement in the retrieved excerpts or active live memory. Without one it asks
for a reminder in the selected language. This can still return the conversational
part of a mixed request. When a value is available, the model must quote the
value and the full statement must support it. The verifier still checks speaker,
context and conflicts. Other historical replies also get checks for unsupported
numeric details and clipped denials. A failed verification leaves no saved turn.

These checks are conservative. Unusual spellings, ambiguous negation, written-out
prices and answers spread over multiple messages can cause an unnecessary request
for clarification. Run `python -m pytest -q tests/test_grounding.py` for endpoint
examples covering both confirmed facts and unsupported claims.

The [Phase 14 protocol](scripts/fidelity/README.md) explains how to reproduce the
[local comparison](../output/evaluation/report.md) and run the release checks.
Normal tests use simulated providers. The opt-in comparison uses fictional profiles
and an offline MLX worker, without a hosted key or changes to the user's database.

## Phase 15 local operations

Run API 0.17 with **one process per private workspace**. A single bearer token
grants access to every profile in that workspace. For independent owners use
separate instances, data directories and secrets. Profile selection alone does
not enforce user access. Keep local development on loopback.

### Work limits and monitoring

The browser can start or rejoin up to four distinct preparation jobs per process.
One builds at a time. A full queue returns 429 with a five-second retry hint.
`DELETE /profiles/{profile_id}/preparation` requests cancellation. Poll GET until
the job leaves `running`. A queued job can stop while waiting. An active job
finishes its current embedding batch and discards the partial snapshot. Once
publication begins, let it finish. Resume starts over from the saved import.
The synchronous index endpoint runs separately and uses the same build lock.

Each route has a rolling 60-second limit shared across profiles in the process.
Chat allows 60 requests, imports and preparation starts each allow 30, forced
index builds allow 12 and search allows 120. A 429 includes `Retry-After` in
seconds. Polling and cancellation stay available. A restart clears the windows.

The structured request log adds nonzero counts for `provider_calls` (planning,
drafting and verification), `provider_retries`, `embedding_batches` and
`embedded_texts`. For a preparation job, `duration_ms` includes background work
and `preparation_result` reports published, skipped, failed or cancelled.
Monitor 429s, 5xx responses, failed jobs and latency by route template.
Keep request bodies, query strings, response text and authorization headers
out of upstream logs too.

The local Chromium drill imported six fictional messages and reviewed the
speaker pair. The first temporary message used Qwen3 4B through the MLX CLI.
Times below cover the first chat request and the background preparation request
separately. Each profile used one local embedding batch of two chunks.

| Viewport and first message | Baseline chat | Checked chat | Baseline preparation | Checked preparation | Model calls |
| --- | ---: | ---: | ---: | ---: | ---: |
| 390 px greeting | 22.34 s | 24.67 s | 714 ms | 455 ms | 3 |
| 1366 px booking question | 24.84 s | 29.42 s | 83 ms | 109 ms | 3 |

Each row represents one run per build. Model startup, cache warmth and other
local work affect these measurements. The CLI loads weights for each call.
There were no hosted API charges. Production provider latency and cost require
a separate measurement.

### Restore and rollback

1. Before an upgrade, stop writes and keep the current code revision and
   dependency locks. From `backend/`, run
   `python scripts/manage_data.py backup --dest data/backups/before-upgrade.db`.
   Choose a fresh name each time. The command replaces its destination. Protect
   backups as private data and expire them under the owner's retention policy.
2. Restore into an **empty directory**. Run
   `python scripts/manage_data.py --db data/backups/before-upgrade.db backup --dest data/restore/echo.db`.
   Check that `PRAGMA integrity_check` returns `ok` and `PRAGMA foreign_key_check`
   returns zero rows. Keep the original backup untouched.
3. Stop Echo before swapping directories. Move the entire current
   `data/profiles` directory to a private recovery location, including SQLite
   sidecars and Chroma. Rename `data/restore` to `data/profiles`. Start on
   loopback, allow the embedding model to cache, then resume preparation for
   each profile. Check saved sessions, active and retracted memories, search
   and citations before reopening writes. Reapply deletions since the backup.
4. If validation fails, stop Echo, move the failed directory aside, restore the
   previous code and dependencies, and put the matching pre-upgrade directory
   back. If it was already migrated, restore the pre-upgrade backup into another
   empty directory. Preserve any later writes for reconciliation.

Run `python -m pytest -q tests/test_deployment.py tests/test_undated.py tests/test_retention.py tests/test_security_maintenance.py`
to repeat the isolated restore, privacy, migration and deletion drills.
The restore test checks both temporary input and output against request logs,
a SQLite backup and rebuilt vector documents.

### Remote release remains pending

Set `ECHO_API_TOKEN` and `ECHO_REQUIRE_HTTPS=1` in the process environment or
private backend `.env` for a TLS listener. This mode rejects HTTP including
health probes. It requires a token at startup. For direct TLS use Uvicorn with
`--no-proxy-headers --ssl-certfile <certificate> --ssl-keyfile <private-key>`.
For TLS termination restrict access to a trusted proxy, allow forwarding only
from its address and replace client-supplied forwarding headers. Serve the UI
and API on the same secure origin. Keep tokens and provider keys server-side,
apart from the user's bearer token entered in the tab.

Local checks used a disposable certificate, verified the hostname and tested
missing, incorrect and valid credentials. Before release repeat those checks
against the intended host, confirm secret rotation and log redaction, exercise
backup recovery and deletion, and verify isolation between owners. Complete
the outstanding Phase 14 reviews and obtain an explicit deployment decision.

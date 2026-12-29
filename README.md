# Echo

Upload a conversation and choose whose replies Echo should model. Echo is an AI
simulation. The [development plan](DEVELOPMENT_PLAN.md) tracks eight phases
from personality review to deployment, including a fictional present, dynamic
moods and temporary chat. **New chats are temporary by default.**
Saving individual facts for future chats is a separate choice.

**Current stage:** a local React workspace connected to a working FastAPI backend.
The backend parses WhatsApp exports and explicit undated speaker-labelled text,
stores conversations in SQLite, and supports message browsing, keyword search,
semantic retrieval, reviewable summaries and references, and JSON export.
Saved sessions persist turns, track a simple topic, and keep explicitly saved
live memory separate from imported history.
Each profile can also analyze a speaker's writing patterns and apply reviewed
presentation settings to model replies.
The grounded chat endpoint is implemented with an OpenAI adapter; provider behavior
is tested with mocked HTTP responses. The frontend supports profile selection,
saved chat sessions, guided transcript import, background history preparation,
citation inspection, live-memory review, style settings, and source-backed
summary/reference review. A live hosted-model evaluation
remains pending.

## Progress

| Checkpoint | Status | What works |
| --- | --- | --- |
| Backend foundation | Complete | FastAPI server, health endpoint, interactive API docs, Python dependencies |
| Transcript parsing | Implemented and tested | Dated WhatsApp exports and explicit undated speaker labels, multiline text, Unicode, source lines, JSON export |
| Structured storage | Implemented and tested | Profiles, transactional imports, SQLite persistence, duplicate protection, pagination, keyword search, conversation export |
| Semantic retrieval | Implemented and smoke-evaluated | Local embeddings, bounded context chunks, persistent ChromaDB indexes, source-linked results, stale-index detection |
| Summaries and references | Implemented with local rules | Extractive segment summaries, participant labels, candidate topics/events, source inspection, correction and review |
| Grounded AI replies | Implemented; provider tested with mocks | Responses API adapter, bounded evidence/history, exact-quote citation checks, uncertainty and provider failure handling |
| Conversation continuity | Implemented; model behavior mocked | Persistent sessions/turns, topic-aware short follow-ups, question cooldown, explicit live memory and retraction |
| Style profiles | Implemented; generation mocked | Speaker-scoped statistics, reviewed settings, prompt integration, turn snapshots, local diagnostics |
| Conversation persona | Phase 8 complete | Review nine conversation habits with examples and separately approve personal forms of address |
| Conversation engine | Phase 9 complete | Continue a simulated day, recall shared history and inspect the sources behind a mixed answer |
| Reply examples | Phase 10 complete | Search the chosen pair’s replies for tone with separate approval and inspect examples independently of factual sources |
| Chat retention | Phase 12 complete | Temporary by default, optional saved sessions and independent memory review, retraction and deletion |
| Conversation mood | Phase 11 complete | Adapt pace, humor and initiative per chat, with gradual recovery and reset controls |
| Web interface | Phase 13 complete | Guided upload, speaker confirmation, background preparation and persona review. Chat opens first, with archive and settings in Tools |
| Conversation evaluation | Phase 14 release held | [Local model comparison](output/evaluation/report.md) across four language groups with [offline human review](output/evaluation/review.html) |
| Deployment readiness | Phase 15 verified locally | [Operating limits, measurements, restore and rollback](backend/README.md#phase-15-local-operations) · Remote release pending |

See [Tests](#tests) for the current verification commands.
The frontend suite covers explicit saves, source display, retraction, provider
errors, conflict refresh, file-to-JSON import, browsing queries, and API errors/paging.
Undated tests cover explicit boundaries, unknown dates, empty source messages,
provenance, legacy database migration/backup/rollback, export, retrieval, artifacts,
style, mocked chat, and CLI export.
Review-panel tests cover explicit style enablement, suggestion/draft separation,
local diagnostics, stale analysis, scoped generation, linked evidence, corrections,
confirm/reject payloads, revision conflicts, validation failures, and unsaved-edit guards.
The backend suite covers parsing, API
validation, profile isolation, persistence after restart, transaction rollback,
duplicate detection, search, and export fidelity. Retrieval tests also cover
chunk bounds, provenance, model changes, incomplete builds, and stale indexes.
Artifact tests cover source links, segment boundaries, profile isolation,
correction validation, revision conflicts, atomic generation, and review persistence.
Chat tests cover prompt boundaries, unsupported questions, quote/source validation,
profile isolation, provider retries, rate limits, refusals, and configuration loading.
Session tests cover restart persistence, concurrent writes, history/memory budgets,
follow-up cooldowns, explicit memory provenance, retraction, and atomic saves.
Style tests cover source scoping, bounded analysis, configuration revisions,
stale samples, prompt/evidence separation and stored style snapshots.
The import/search/export flow has also been checked against the running HTTP server.

## Run locally

Development currently uses Python 3.12 on macOS. From the repository root:

```sh
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

- [Health endpoint](http://127.0.0.1:8001/health) returns `{"status":"ok"}`.
- [Interactive API docs](http://127.0.0.1:8001/docs) let you create profiles,
  import transcripts, browse messages, and export conversations.

Stop the server with **Ctrl+C**. Imports, search, and artifact review need no API key.
Model-generated chat replies require local OpenAI configuration; see below.
The application creates its SQLite database automatically at
`backend/data/profiles/echo.db`. Configuration currently uses that fixed local
path. Startup loads the LLM settings from `backend/.env`; process environment
variables take precedence. Database and embedding paths remain fixed.
Semantic retrieval uses a local `all-MiniLM-L6-v2` ONNX embedding model and
ChromaDB. The first nonempty index build downloads the model (about 79 MB);
subsequent builds and searches can run offline with the cached files. Message
text is embedded locally. Chroma's anonymized telemetry is disabled. Chat sends
selected context to OpenAI when configured.

## Open the web interface

Keep the backend running on port **8001**. In a second terminal, from the
repository root (Node.js 22.12+; tested with Node 24):

```sh
cd frontend
npm ci
npm run dev
```

Open [Echo workspace](http://127.0.0.1:5173/). Vite forwards API requests to
FastAPI on the same browser origin. This is a local development setup; it is
not a published deployment. The backend still serves its API docs on port 8001.

1. Create a profile and choose **Set up a chat**. You can use a saved import or
   select a `.txt` file. Choose the date order for WhatsApp or enter the exact
   participant labels for undated text. Click **Import transcript**.
2. Choose **I am** and **Model replies from**, then **Confirm speakers**.
   Echo prepares your history locally while you review how the other person
   replies. The first run may download a model of about 79 MB.
3. Review the suggested habits. Expand **More patterns and personal cues** to
   edit optional settings. Sharing example exchanges with the model is opt-in.
   Choose **Enable persona and start chat** to open a fresh AI simulation.
4. Start typing in temporary mode or choose **Save chat** before the first
   message. To keep just one statement across chats, select **Remember for
   future chats** and click **Save memory**. Manage it under **Tools → Memory**.
5. Use **Inspect sources** below a cited reply to see the evidence. Open
   **Tools → Transcript** to search the original messages directly.

If you leave during preparation, reopen the same profile. Echo checks progress
and offers **Resume preparation** or **Retry preparation** when needed.
Choose **Continue setup** or **Import transcript** to reopen a saved import.
You may need to reselect speakers and review unsaved edits. Existing saved
chats reopen from the conversation menu. If model settings are missing, open
**How to connect** for instructions. Local setup and archive search still work.

The browser stores only the selected profile ID in localStorage. SQLite holds
imported transcripts, saved turns and explicitly remembered statements.
Temporary chat stays in the tab. Keep provider keys on the server.
The UI displays saved source quotes and identifiers, rather than full surrounding
source records. The **Style** and **Review** tabs expose the existing style and
artifact APIs; the API docs remain available for full endpoint inspection.

```sh
cd frontend
npm test          # UI and API client tests with mocked network responses
npm run build     # TypeScript checks and production assets in frontend/dist
npm run preview   # Local build preview, still needs backend on port 8001
```

Chrome checks used the production build with fictional transcripts, local
embeddings and a local chat model. The 390 px flow imported undated text and
received a greeting. The 1366 px flow imported a WhatsApp export and received
a cited answer. A 768 px check exercised reload, retry and missing credentials.
No hosted model call was made.

### Import speaker-labelled text without dates

In **Import transcript**, choose **Speaker-labelled text (undated)**. Choose your `.txt` file
and enter every participant label exactly as it appears, one per line **without
its trailing colon**. For example, enter `Sara` and `Ali` for this fictional file:

```text
Sara:
Shall we study Python?
A checklist:
Practice functions

Ali:
Good idea.
```

Only standalone lines matching the configured labels plus `:` begin a message;
`A checklist:` stays inside Sara's text. Inline `Sara: message` is not this format.
Matching participant-label lines inside message content are inherently ambiguous;
review the imported messages under **Tools → Transcript**. Empty source messages are retained
and skipped by retrieval/style analysis. File order, raw records, and source lines
are preserved. Timestamps and raw timestamps are `null`, shown as **Date unknown**.
No dates or elapsed times are inferred, including in model context.

API imports use `transcript_format: "speaker-labelled"`, `speakers: ["Sara", "Ali"]`,
and no `date_order`. Existing WhatsApp requests remain valid with `date_order` and
an omitted format. Duplicate detection still covers the whole normalized file in
one profile; selecting different labels does not create a second copy.

On first startup with an older SQLite database, Echo creates a local
`backend/data/profiles/echo.pre-undated-<id>.db` backup, then upgrades the schema
transactionally. Historical records, constraints, indexes, and triggers are
preserved; failure rolls back the upgrade. Backups contain private data and remain
under the same Git-ignored directory. Fresh databases need no migration backup.

### Set up a conversation persona

1. To change a reviewed persona, open **Tools → Persona**. Choose the transcript, **I am**
   and **Model replies from**. The order matters.
2. Select **Preview habits** to inspect consecutive replies and examples locally.
   Expand the matches for greetings, comfort, disagreement, language switching
   and topic openings. A match is a clue, especially in group chats where the
   intended recipient may be unclear.
3. Edit the estimates. Set optional patterns to **No preference** to leave them
   out. To use a possible nickname or tone cue, approve it separately. Both
   default to **Do not use** and stay out of **Use suggested habits**.
4. Check **Enable persona for future replies** and click **Save reviewed persona**.
   The choice applies to this profile. Changing speakers requires a new preview.
   Saved Style settings take precedence where the two overlap.
5. Optionally check **Share matching reply examples with the model** and save.
   This lets Echo send up to three short exchanges from this pair to guide
   conversational replies. Both sides can contain private details. Leave this
   off to use only the reviewed habits for tone. Clear it and save to revoke.
6. On a reply that used examples, open **View tone examples** to see the
   excerpts and their dates. **Inspect sources** shows evidence for factual
   answers separately. A tone example never counts as a citation.

The preview needs neither an index nor a model. Historical chat still searches
the entire profile. Use separate profiles for archives that must stay separate.
See [persona analysis](backend/README.md#conversation-persona) for details.

### Adjust Echo’s mood

Open **Echo’s mood** above the messages. The setting starts on for each chat.
Asking Echo to slow down, joking or sharing good news can shift the pace.
Try “Can we take things slowly?” followed by “Why so quiet?” A topic change
softens the effect. Each step fades after 30 minutes. **Reset mood** brings
Echo back to neutral. Clear **Adapt mood in this chat** to turn it off.

These controls leave the persona and messages intact. The current state
affects conversational tone only. The model can still miss a cue. See the
[API details](backend/README.md#conversation-mood) for stateless requests.

### Review style and derived records

- **Style:** enter a participant's exact transcript label and choose the analysis
  scope. Analysis saves measured patterns and suggestions, leaving your settings
  draft unchanged. Copy suggestions into the draft if useful, review the controls,
  explicitly select enablement, and click **Save reviewed settings**. Manual settings
  also work without analysis. The local sample checker uses the saved revision,
  not the unsaved draft; it does not assess tone, identity, or factual accuracy.
- **Review:** choose a conversation scope and generate summaries/references using
  local rules. Filter by record kind or status, open a record, and inspect current
  linked source messages alongside the original generated content/evidence. Confirm
  or reject the saved record, or edit content/source IDs and save a correction.
  Corrections preserve original transcript messages and original generated records.
  Confirm/reject are disabled while edits are unsaved.
- **Conflicts:** both panels submit the revision they loaded. A 409 keeps the local
  edits and blocks another write until you deliberately reload the latest saved
  record. Reload buttons explicitly discard local edits; writes are never retried
  automatically. Switching panels discards their unsaved drafts too.

These panels use no hosted model calls. Direct HTTP checks with a fictional
transcript verified analysis, explicit style enablement, sample diagnostics,
revision conflicts, source inspection, corrections, and preservation on regeneration.
Automated visual checks for this checkpoint remain pending: the browser tool's
URL security policy blocked access to the local page. Component tests and the
TypeScript/build check pass; no replacement browser path was used.

For a learning guide to the React components, see [frontend/README.md](frontend/README.md).

## Request references and automated checks

Echo now adds an `X-Request-ID` response header. If an API request fails, the web
interface displays that reference beside its error. Use it to find the matching
JSON request log in the backend terminal. The log includes the method, route
**template**, status, duration, and outcome; it excludes request/response bodies,
queries, raw URLs, client-supplied request IDs, headers, client addresses, and
profile/session IDs. Default Uvicorn access logging is disabled at application
startup because it would otherwise include raw URLs. Unexpected errors return a
generic JSON response; Uvicorn exception details and retrieval errors are redacted.
Third-party/custom process logging is outside this request-log contract.

The [Checks workflow](https://github.com/iabasraza/Echo/actions/workflows/checks.yml)
runs on pushes to `main`, pull requests, and manual dispatch. Separate jobs run
Python 3.12 tests plus `pip check`, and Node 24 `npm ci`, UI tests, TypeScript, and
the production build. Actions are pinned to commit hashes; workflow permissions
are read-only. Tests use fictional input/mocked providers without credentials or
hosted-model evaluation. CI does not deploy, upload private data, or run the
opt-in real embedding evaluation. Repository branch-protection settings are not
changed by adding a workflow.

See [backend/README.md](backend/README.md#request-logging-and-ci--api-090) for
log fields, privacy limits, and how to reproduce a failed CI check locally.

## Access control, backups, and data deletion

- **Bearer-token access control (`ECHO_API_TOKEN`):** leave blank for local-only
  development. Before exposing Echo beyond localhost, set a strong random value
  in `backend/.env` or the process environment. Every route except `GET /health`
  (including `/docs` and `/openapi.json`) then requires
  `Authorization: Bearer <token>`, verified with constant-time comparison and
  never logged. The web workspace prompts for this token and holds it in tab memory until reload. Use HTTPS for remote access.
- **SQLite backups:** from `backend/`, create a consistent owner-only (`0600`)
  backup while the app is running:

  ```sh
  python scripts/manage_data.py backup --dest data/profiles/echo-backup.db
  ```

- **Profile data deletion:** permanently remove one profile, its transcripts,
  derived artifacts, chat sessions, live memories, style settings, and semantic
  index collection via API (`DELETE /profiles/{profile_id}`) or CLI:

  ```sh
  # Also cleans up owned snapshots for a profile deleted by an older version.
  python scripts/manage_data.py delete-profile --profile-id <id>
  ```

## Try the current workflow

1. In the interactive docs, call `POST /profiles` with
   `{"name":"Learning profile"}` and copy the returned ID.
2. Call `POST /profiles/{profile_id}/imports` using that ID and this JSON body:

   ```json
   {
     "title": "Python discussion",
     "date_order": "day-first",
     "transcript": "14/10/2026, 09:01 - Ali: Shall we study Python?\n14/10/2026, 09:02 - Sara: Yes, let's start with functions."
   }
   ```

3. Call `GET /profiles/{profile_id}/messages`. Set `q` to `functions` to find
   Sara's message, or leave it unset to browse all messages.
4. Repeat the import to see duplicate protection: HTTP **409**, with no extra
   messages saved.
5. Use the returned conversation ID with the export endpoint to inspect all
   records, including stable IDs and source text.
6. Call `POST /profiles/{profile_id}/memories/index` to build the semantic index.
   The first build may take longer while the model downloads.
7. Call `GET /profiles/{profile_id}/memories/search` with `q` set to
   `What are our plans for learning to code?`. Results contain ranked passages,
   similarity scores, source messages, and character spans. Rebuild the index
   after importing more conversations.
8. Call `POST /profiles/{profile_id}/artifacts/generate`, then
   `GET /profiles/{profile_id}/artifacts` with `kind=summary` to see extractive
   summaries. Use `kind=person`, `event`, or `topic` to inspect reference candidates.
9. Copy an artifact ID into `GET /profiles/{profile_id}/artifacts/{artifact_id}`
   to inspect the source messages. Use PATCH on the same path to confirm,
   correct, or reject it. See the review example below.
10. After configuring the model, use `POST /chat` with the profile ID and a question
    to generate a reply with validated source quotes.

## Grounded chat

Create or edit `backend/.env` using [the configuration template](backend/.env.example):

```env
LLM_PROVIDER=openai
OPENAI_API_KEY=your-local-key
LLM_MODEL=your-available-model
LLM_TIMEOUT_SECONDS=20
LLM_MAX_OUTPUT_TOKENS=1600
```

Choose a model available to your API project that supports the Responses API and
[Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs).
The model is explicitly configured; Echo does not select one automatically.
Restart the server after changing settings. Never commit the real `.env` file.

Import conversations and build the selected profile's semantic index, then use:

```json
{
  "profile_id": "your-profile-id",
  "message": "What were our plans for learning to code?",
  "recent_turns": [],
  "min_score": 0.3
}
```

`POST /chat` retrieves up to five passages and returns `answer`, `status`,
`citations`, the retrieved `context`, any reviewed `summary_ids` used as hints,
`history_trimmed`, and the provider `model`. Inspect the source messages and
character spans in `context` to assess the evidence.
Session requests additionally return `session_id`, `session_revision`, `topic`,
`retrieval_query`, `follow_up_question`, `live_citations`, `live_memory_context`,
and `saved_memory_ids`. Live citations point to new user statements, not imports.

- Each ordinary message starts with a structured planning call using bounded
  recent conversation. Casual replies can invent a present-day detail and
  continue it. Generated scenes never enter the evidence index.
- Ask "How was your day and where did we first meet?" to get both parts in one
  message. Echo reviews each part separately. **Inspect sources** applies to
  the recall portion. Without enough evidence, Echo returns
  `insufficient_evidence` with a localized reminder and no citations.
- For recognized city and price questions, Echo looks for the exact value in
  a quote and checks the surrounding statement for a denial, cancellation or
  proposal. A missing or unsupported value leads to a request for a reminder.
  For example, a booking without a price cannot justify saying the trip was free.
- An answered reply must cite retrieved historical message IDs or selected live
  memory IDs with exact quotes from supplied evidence. The two source types use
  separate citation arrays. Invalid citations that reach validation return 502.
- After exact quotes pass validation, a separate call to the configured model checks whether
  the citations support every factual claim in the answer and follow-up. It receives the
  draft, question, retrieval query, retrieved excerpts, selected live memories, and citations.
  An unsupported or uncertain historical verdict returns HTTP 502 before Echo saves the exchange.
  Verification adds one model call per candidate answer and can make judgment errors.

The question is limited to 220 characters to match the current retrieval inputs.
You may supply up to eight recent user/assistant turns, each up to 1,000 characters;
only the latest complete turns fitting 4,000 content characters are forwarded.
For stateless requests, recent turns are client-provided context, not historical
evidence. Session requests load their history from storage instead. Up to three
reviewed summary hints are included when all their source IDs occur in retrieval.
Unreviewed/rejected artifacts and people/event/topic candidates are not forwarded.

**External processing:** configured chat sends the question, bounded recent turns,
retrieved excerpts, speaker labels/timestamps, and applicable reviewed summary hints
to OpenAI. Both browser modes can include selected active live memories.
Saved sessions also supply topic and follow-up context. Conversational generation can receive Echo’s simulated pace and humor.
With example sharing enabled, the conversational draft also receives
up to 900 characters of original message text from the selected pair. Requests use `store:false`; this is not a claim of zero data retention.
Source records and local vector indexes remain on your machine.

Provider timeouts, connection failures, and 5xx errors receive at most one retry.
Rate limits return 429 with `Retry-After`; exhausted timeouts return 504;
configuration/connectivity/provider outages return 503. Refusals return `refused`.
Omitting session fields keeps requests stateless. Session-backed requests save
validated exchanges; explicit memory saves can be acknowledged without a model.

**Verification:** provider requests/responses are mocked in tests. No live OpenAI
call has been made for this checkpoint. A successful mocked test is not evidence
of hosted-model access, output quality, or resistance to all prompt injections.

## Temporary chat

The browser holds up to four exchanges and the current mood in this tab.
Closing the chat, switching chats or profiles, or reloading clears this context.
Echo creates no session and saves no turns, mood, summaries or chat index.
Provider processing still applies. The browser sends `temporary_context: {}`
with the first `POST /chat`, then returns the previous response's
`temporary_context` and `mood` alongside bounded `recent_turns`.
This enables recall of approved profile memories even without a saved session.

**Remember for future chats** applies only to the current draft. In temporary
mode, this separate action sends only `{"content":"I prefer studying at night."}`
to `POST /profiles/{profile_id}/live-memories`. It creates a searchable
statement with no linked session or turn. To ask a question, send it separately.

## Persistent sessions and live memory

1. Create a session with `POST /profiles/{profile_id}/sessions` and body
   `{"title":"Learning chat"}`. Copy its `id` and initial `revision` (0).
2. Include both fields in `/chat` requests:

   ```json
   {
     "profile_id": "your-profile-id",
     "session_id": "your-session-id",
     "session_revision": 0,
     "message": "What were our Python plans?"
   }
   ```

3. Use the returned `session_revision` for the next request. History is loaded
   automatically; do not also supply `recent_turns`.
4. Browse saved exchanges with
   `GET /profiles/{profile_id}/sessions/{session_id}/turns`. Session state and turns
   survive restarts. A stale revision returns 409; reload the session and check
   its saved turns before retrying a request whose response was lost.

In a saved session, use a separate memory request to link the statement to its original user turn.

```json
{
  "profile_id": "your-profile-id",
  "session_id": "your-session-id",
  "session_revision": 0,
  "message": "For this demo, I am learning Python.",
  "remember": ["For this demo, I am learning Python."]
}
```

Replace the revision with the current value. Each `remember` entry must be an exact
excerpt from the current message (up to three entries). The request saves a
user/assistant pair and returns `memory_saved` locally, without retrieval or a
provider call. If you also have a question, ask it in the next request.

Active live memories are shared across sessions **within the same profile**;
turn history remains session-specific. They carry `source=live`. Only statements
from saved sessions have a `source_turn_id`. Assistant-generated text is never
automatically saved as a fact. Recalled statements use a separate `live_citations`
array with memory IDs and exact quotes. They are user assertions, not verified
truth or evidence of an imported historical event.

Browse `/profiles/{profile_id}/live-memories` and PATCH an item's path with
`{"active":false}` to exclude it from future live evidence, or `true` to reactivate.
DELETE the same item to remove the memory and its search terms permanently.
Retracting or deleting an active memory resets recent context, topics and follow-up questions across the profile. Earlier turns and citations remain visible locally. Other active memories and imported transcripts remain eligible evidence. Restoring a memory makes its saved statement available again.
Recall searches all active saved memories in the profile using the current question and,
for brief follow-ups, the session topic. Shared words and supported Urdu/Roman Urdu
aliases contribute to the ranking. Rarer matches count more, with recency breaking
ties and filling remaining slots. Up to 20 statements and 4,000 characters reach
the model. Existing saves become searchable automatically on startup.

The topic is a keyword label from the latest recall request. When the planner
recognizes a historical follow-up, retrieval also uses the earlier query.
Continuing a fictional scene leaves that historical topic intact. Follow-up questions
are a separate response field: they are optional, suppressed after uncertainty,
refusals and memory acknowledgements, and rate limited to allow at least two
intervening session exchanges. Normalized duplicates of the last ten follow-ups
or recent assistant text are suppressed. Set `allow_follow_up=false` to disable.
Actual question relevance and multi-turn language quality remain unverified with
a live model.

## Configurable conversational style

Style controls presentation. Evidence and citations still come from the separate
historical/live-memory paths. Analysis runs locally and is **disabled by default**;
it does not enable or overwrite your reviewed settings.

1. Read `GET /profiles/{profile_id}/style` to obtain the current revision (0 before
   any style has been saved).
2. Run `POST /profiles/{profile_id}/style/analyze` using a speaker label copied
   from imported messages:

   ```json
   {"revision": 0, "speaker": "Ali"}
   ```

3. Inspect `analysis`, `suggested_settings`, and the source message IDs. The
   measurements include length, terminal punctuation, common words and normalized
   repeated phrases, approximate emoji usage, lowercase habits, and script mixing.
4. Review settings, then PATCH `/profiles/{profile_id}/style` using the new revision:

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

5. Chat normally. An answered model reply reports the requested `style` revision
   and settings; session turns retain that snapshot for inspection. To disable,
   PATCH `{"revision":2,"settings":{"enabled":false}}` using the latest revision.

Other controls include punctuation, capitalization, language, and optional preferred
words. Values are bounded enums or individual words; there is no free-form persona
instruction field. Settings apply across the selected profile's sessions. They can
also be configured manually before analysis. PATCH changes only supplied fields;
stale revisions return 409.

Analysis samples at most 1,000 matching speaker records, 1,000 text characters per
usable message, and 100,000 total text characters. Sample limitations/truncation
are reported. Fewer than 20 usable messages are flagged as a limited sample.
Latin/Arabic-script mixing is a rough script measure: it does not identify Urdu,
Arabic, Roman Urdu, personality, or relationships. Unicode emoji counts are
approximate, and phrases are normalized word sequences rather than authentic quotes.
New imports in the analyzed scope mark analysis stale; your reviewed settings remain.

`POST /profiles/{profile_id}/style/evaluate` with
`{"text":"python practice sounds good 🙂"}` compares the supplied text's broad
metrics with the analyzed baseline and saved settings. It checks simple length,
emoji and lowercase bands and reports preferred-word presence. It makes no model
call, does not change the profile, and does not score tone, language identity,
semantic similarity, or factual grounding.

Only enabled, reviewed settings reach the generation prompt. Raw style samples,
statistics, phrases and the analyzed speaker's name are not forwarded as style
context. Optional vocabulary is a diction hint, not evidence or permission to add
facts. Citation quotes are never rewritten for style. Reminders respect language
and address settings. Refusals and memory-save messages remain neutral. Style similarity of actual hosted-model
replies is still unverified; tests use mocked generation and synthetic comparisons.

## Summaries and reference review

This checkpoint needs no API key or model download. It uses **extractive
summaries**: up to three informative original-message excerpts from each segment
of 20 imported records, in source order. Excerpts are capped at 500 text characters
and labelled when truncated. They are selected examples, not a complete account
of everything discussed or an AI-written paraphrase.

People candidates are participant labels from the export. Topic candidates use
frequent non-stopword terms; event candidates use English event words such as
`meeting`, `flight`, and `appointment`. These rules may miss or misclassify
references, especially in other languages. They do not infer real identities,
event dates, whether plans happened, or relationships between people.

Every artifact includes source message IDs and starts with review status `pending`.
Reference candidates also carry `uncertain=true`. That flag describes the original
rule-based extraction; review status separately records your decision. Inspect
the supporting messages before reviewing a candidate.

To correct an artifact, PATCH its path with the latest `revision`:

```json
{
  "revision": 1,
  "status": "corrected",
  "content": "The conversation discusses plans to study Python."
}
```

Use `{"revision":1,"status":"confirmed"}` or
`{"revision":1,"status":"rejected"}` for decisions without changing fields.
A correction may also provide `source_message_ids`; all must belong to the same
conversation. The server returns the updated revision. An outdated revision
returns HTTP 409 so you can reload before editing again.

Original generated text and citations remain available alongside the latest
reviewed version. Regeneration refreshes pending records and preserves confirmed,
corrected, and rejected records. It never changes imported messages. Full edit
history, automatic entity resolution, and AI-written summaries are later work.
Reviewed summaries can now be supplied to chat as hints alongside source evidence.

The flow so far is:

```text
WhatsApp text → parser → validated messages → SQLite → browse/search/export
                                               ↓
                                      chunks → embeddings → ChromaDB
                                                               ↓
                                 question → embedding → ranked source passages
                                                                  ↓
                                      bounded prompt → LLM → citation validation → reply
```

For standalone parsing, run this from `backend` with the virtual environment active:

```sh
python -m app.parser tests/fixtures/whatsapp_sample.txt \
  --date-order day-first \
  --output data/profiles/default/processed/sample.json
```

The fixture is fictional. Choose a new output filename if one already exists;
the parser refuses to overwrite files.

## API endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Confirm the server responds |
| POST / GET | `/profiles` | Create or list profiles |
| POST | `/profiles/{profile_id}/imports` | Parse and save transcript text from JSON |
| GET | `/profiles/{profile_id}/conversations` | List imported conversations |
| GET | `/profiles/{profile_id}/messages` | Browse or search using `q`, `conversation_id`, `limit`, and `offset` |
| GET | `/profiles/{profile_id}/conversations/{conversation_id}/export` | Export a conversation as JSON |
| GET / POST | `/profiles/{profile_id}/preparation` | Check setup and model configuration or start background history preparation |
| POST | `/profiles/{profile_id}/memories/index` | Build or rebuild the profile's semantic index |
| GET | `/profiles/{profile_id}/memories/search` | Search by meaning using `q`, `limit`, and `min_score` |
| POST | `/profiles/{profile_id}/artifacts/generate` | Generate summaries/references, optionally scoped by `conversation_id` |
| GET | `/profiles/{profile_id}/artifacts` | Browse using `kind`, `status`, `conversation_id`, `limit`, and `offset` |
| GET / PATCH | `/profiles/{profile_id}/artifacts/{artifact_id}` | Inspect evidence or review/correct an artifact |
| POST | `/chat` | Generate a reply using retrieved source passages and optional recent turns |
| POST / GET | `/profiles/{profile_id}/sessions` | Create or list persistent chat sessions |
| GET | `/profiles/{profile_id}/sessions/{session_id}` | Read revision, topic, turn count and mood |
| PATCH | `/profiles/{profile_id}/sessions/{session_id}/mood` | Reset, disable or enable the mood in this chat |
| GET | `/profiles/{profile_id}/sessions/{session_id}/turns` | Browse saved turns with pagination |
| GET / POST | `/profiles/{profile_id}/live-memories` | Browse memories or explicitly save a standalone statement |
| PATCH / DELETE | `/profiles/{profile_id}/live-memories/{memory_id}` | Retract, reactivate or delete a live memory |
| GET | `/profiles/{profile_id}/persona/speakers` | List speaker labels for a selected `conversation_id` |
| POST | `/profiles/{profile_id}/persona/preview` | Inspect a local draft based on replies between two participants |
| GET / PUT | `/profiles/{profile_id}/persona` | Read or replace the reviewed persona with a revision check |
| GET / PATCH | `/profiles/{profile_id}/style` | Inspect or update reviewed style settings using revisions |
| POST | `/profiles/{profile_id}/style/analyze` | Measure a selected speaker, optionally scoped by `conversation_id` |
| POST | `/profiles/{profile_id}/style/evaluate` | Compare supplied text with saved settings and baseline metrics |

## Tests

From `backend`, with the virtual environment active:

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Tests use temporary databases and fictional transcripts.
Provider tests use mocked HTTP responses and fictional credentials; they make no
OpenAI calls. No live provider key is required to run the suite.
Automated retrieval tests use deterministic test embeddings and real ChromaDB;
they do not download a model. To evaluate the actual local embedding model on
seven fictional English, Urdu, and Roman Urdu queries, run this separately from `backend`:

```sh
python -m scripts.evaluate_retrieval
```

The evaluation checks whether each expected source ranks first. It may download
the model on first use. This is a small smoke evaluation, not a representative
benchmark for your conversations or languages.

On the seven-query fixture, the local MiniLM model alone ranked 4/7 expected sources
first. Hybrid ranking reached 7/7. Search and chat combine vector candidates with
profile-specific, rarity-weighted keyword matches. A small vocabulary links common
Urdu and Roman Urdu spellings to English terms. Scores use the higher of cosine
similarity and a blend of 85% keyword coverage with 15% cosine similarity.
Rebuild each existing profile’s index once to enable the new search format.

### Evaluate transcript-grounded replies

From `backend/`, run `python -m scripts.evaluate_chat` to use the configured OpenAI model.
For local inference, install the MLX LM CLI and pass `--mlx-model /path/to/model`.
The runner uses a temporary database, imports a fictional four-message transcript, and
sends five questions through the chat endpoint. It uses a zero retrieval threshold so
the model sees the evidence even for unanswerable questions. Each result includes
the delivered answer, citations, and a pass/fail verdict. A failed case yields a
nonzero exit status.

The answer key checks the requested city, speaker, and quoted evidence for two
bookings. Three questions require abstention because a completed trip, a house
purchase, and a ticket price are unsupported. These checks apply to the evaluation
fixture. Production chat also reviews the draft against its cited evidence before returning it.

## Repository structure

```text
Echo/
├── .github/workflows/checks.yml # Backend/frontend CI checks
├── backend/
│   ├── app/
│   │   ├── main.py              # Application startup and health endpoint
│   │   ├── api.py               # Profiles, imports, browsing, and export
│   │   ├── artifact_api.py      # Artifact generation, inspection, and review
│   │   ├── artifacts.py         # Extractive summaries and reference rules
│   │   ├── chat.py              # Conversation orchestration and chat API
│   │   ├── context.py           # Bounded history and factual retrieval
│   │   ├── generation.py        # Planning, generation and reminders
│   │   ├── claims.py            # Claim review and quote validation
│   │   ├── grounding.py         # Check factual values, numbers and denials against quoted sources
│   │   ├── reply_examples.py    # Separate local search for conversational tone
│   │   ├── llm.py               # Provider interface, OpenAI adapter, settings
│   │   ├── mood.py              # Conversation pace, humor and time-based recovery
│   │   ├── sessions.py          # Persistent turns, live memory, topic/revision handling
│   │   ├── preparation.py       # Background preparation, progress and retry
│   │   ├── persona.py           # Paired replies and response habits
│   │   ├── persona_patterns.py  # Local observations and candidate cues
│   │   ├── persona_api.py       # Profile-scoped preview and review
│   │   ├── voice.py             # Shared generation preferences
│   │   ├── style.py             # Writing statistics, settings, and local comparison
│   │   ├── prompts/             # Grounding instructions
│   │   ├── database.py          # SQLAlchemy schema and SQLite connections
│   │   ├── migrations.py        # Backed-up SQLite upgrade for unknown dates
│   │   ├── observability.py     # Private request metadata and error references
│   │   ├── retrieval.py         # Chunking, embeddings, and vector snapshots
│   │   └── parser/              # WhatsApp parser and command-line entry point
│   ├── tests/                   # Parser and storage/API tests, fictional fixture
│   ├── scripts/                 # Opt-in real-model retrieval and conversation evaluations
│   ├── data/profiles/            # Local database and private data; ignored by Git
│   ├── requirements.txt
│   ├── requirements-dev.txt
│   └── README.md                # Detailed walkthrough and parser behavior
├── frontend/
│   ├── src/App.tsx              # Profile selection and creation
│   ├── src/Workspace.tsx        # Sessions, chat, and source quotes
│   ├── src/ChatSetup.tsx        # Guided transcript, speakers and persona review
│   ├── src/ImportPanel.tsx      # File selection and existing imports
│   ├── src/Preparation.tsx      # Progress, recovery and model setup
│   ├── src/Tools.tsx            # Transcript browsing and live memory
│   ├── src/PersonaPanel.tsx     # Participant selection, preview and review
│   ├── src/PersonaPatterns.tsx  # Pattern evidence and cue approvals
│   ├── src/StylePanel.tsx       # Analysis, reviewed settings, local diagnostics
│   ├── src/ArtifactPanel.tsx    # Source inspection, generation, record review
│   ├── src/reviewTypes.ts       # Typed style/artifact API contracts
│   ├── src/api.ts               # Typed requests, errors, and pagination
│   ├── src/styles.css           # Responsive workspace styling
│   ├── src/*.test.*             # UI and API-client regression tests
│   ├── vite.config.ts          # Local API proxy and test setup
│   └── README.md               # Frontend setup and learning guide
├── DEVELOPMENT_PLAN.md          # Active roadmap, Phases 8-15
├── echo_project_handoff.md      # Original engineering milestones
└── README.md
```

## Current limits and next steps

- Phases 8 through 13 are complete. Phase 14 compares 29 fictional chat requests
  per version with a local model. The [evaluation protocol](backend/scripts/fidelity/README.md)
  explains the automated checks and outstanding human review. Hosted-model evaluation remains planned.
- Reply matching uses adjacent messages, which can misidentify the intended
  recipient in a group. Search may miss paraphrases. See the
  [matching and privacy details](backend/README.md#reply-example-search).
- Semantic results rank similarity; scores are not evidence that an answer is
  true. `min_score` can suppress weak matches but cannot reliably detect every
  question without an answer. Validate retrieval on your own examples before RAG.
- The local embedding model is primarily suitable for English. The small multilingual
  comparison exposed unreliable replies. More independent examples and human review are needed.
- Browser setup prepares history in the background. Use **Cancel preparation** to stop after the current batch and **Resume preparation** to restart from the saved import. The direct index API is
  synchronous. A server restart can require rebuilding from the saved import.
  Historical search returns 409 for a missing or stale index. SQLite remains
  the source of truth.
- The web interface reads `.txt` exports and submits transcript text as JSON,
  up to 2,000,000 characters (client file cap: 8 MB). Multipart upload and PDF
  parsing are not implemented.
- The parsers support common WhatsApp layouts and explicit undated labels. Validate a small redacted real
  sample before importing a full history; locale-specific formats and pasted
  header-shaped text may need additional handling.
- Duplicate detection covers whole transcripts, ignoring BOM and newline-style
  differences. Partially overlapping exports are not deduplicated.
- Keep the app on `127.0.0.1` for local development. Optional bearer authentication
  is available. Remote deployment is pending.
- Keep private transcripts, generated exports, databases, credentials, and virtual
  environments out of Git. Store private data under `backend/data/profiles/`,
  which is ignored by Git.

See the [backend walkthrough](backend/README.md) for step-by-step examples and
the [project handoff](echo_project_handoff.md) for the original architecture.

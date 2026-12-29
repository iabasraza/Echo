# Echo web workspace

This checkpoint turns the existing API into a browser application using React,
TypeScript, and Vite. It uses the real backend; there is no production demo mode
or simulated assistant. Network responses are mocked only in tests.

## Run it

Use Node.js 22.12 or newer (Node 24 was used for verification).
Start FastAPI in one terminal:

```sh
cd backend
source .venv/bin/activate
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

In a second terminal, from the repository root:

```sh
cd frontend
npm ci
npm run dev
```

Open <http://127.0.0.1:5173/>. Both servers must be running. The Vite proxy
forwards `/profiles`, `/chat`, and `/health` to port 8001. Keep these servers
bound to loopback. Optional bearer authentication is available.

```sh
npm test         # UI and client regressions with mocked fetch
npm run build    # TypeScript validation + optimized dist assets
npm run preview  # Preview the build locally; backend still required
npm run format   # Format source/configuration
```

The build is not served by FastAPI automatically. Preview uses Vite's local
proxy; a remote deployment will need its own serving/proxy arrangement.
No frontend environment file or API key is required. Do not put secrets in
browser code or `VITE_*` variables.

## Learn the flow

1. **App.tsx** loads the profile list and lets you create/select a profile.
   React holds the current screen. Only the selected profile ID goes into localStorage.
2. **Workspace.tsx** opens a temporary chat and lists saved conversations.
   **temporaryChat.ts** keeps up to eight messages in the tab and limits
   follow-up context to 4,000 characters. Closing, switching or reloading
   clears temporary messages and mood. Configured providers still process
   messages and selected context. Use **Save chat** before sending to keep
   future turns locally. Saved requests include the current session revision
   and the interface reloads the stored turns after success.
3. **api.ts** gives the components typed JSON requests and readable errors.
   A 409 session conflict refreshes the conversation before a deliberate retry;
   there is no automatic chat resubmission. Provider errors keep the draft.
   Turn/session/memory pagination retrieves older records too.
4. **ChatSetup.tsx** guides the user through **ImportPanel.tsx** and
   **PersonaPanel.tsx**. Choose an existing import or a text export up to 8 MB
   and 2,000,000 characters. **Preparation.tsx** starts the background build
   and polls during active work. Returning to the profile checks the server
   before offering a retry. No duplicate upload is needed.
5. **Tools.tsx** contains direct transcript search and memory controls.
   **Tools** opens the optional inspector beside chat on wide screens.
   On narrow screens, **Back to chat** returns to the same conversation.

The useful distinction: **state is the current screen; SQLite is the saved
record**. Reloading the page reconstructs the screen from the API. Profile
workspaces are keyed by ID so changing profile clears the previous screen's
state. Read effects cancel requests when their selection changes.

## Try it without a model key

Create a profile. Type “I prefer studying in the evening”, select
**Remember for future chats**, and click **Save memory**. Only this statement
is stored in temporary mode. Saving a statement works without a model key.
Open **Tools → Memory** to retract, restore or delete it. Withdrawing an active
statement clears temporary context. Saved messages and quotes remain visible.
Reload and choose an existing chat from the menu to reopen its stored turns.

Choose **Set up a chat** and import `../backend/tests/fixtures/whatsapp_sample.txt`
using day-first dates. Choose Ali as yourself and Sara for replies. Confirm the
speakers while Echo prepares history. The first build may download a local model.
Review the small sample and choose **Enable persona and start chat**.
Open **Tools → Transcript** to search for `functions`.

AI replies require a configured model. Expand **How to connect**, set
`OPENAI_API_KEY` and `LLM_MODEL` in `backend/.env`, restart the backend and
choose **Recheck settings**. Failed requests retain your draft.
Explicit memory saves still work locally.

## Evidence and limits

Try a mixed request such as “How was your day and where did we first meet?”
Echo labels the conversational part as an AI simulation. **From sources**
marks the recall portion when it has citations. **Unconfirmed** marks a
reminder when Echo lacks evidence. The split survives a reload in saved chats.

**Inspect sources** displays the saved exact quotes and IDs from a reply,
labelled as imported message or live memory. It does not display the whole
surrounding transcript or treat a quote as a guarantee of factual correctness.
Saved quotes describe the evidence at reply time; memories may later be retracted.

Frontend tests cover temporary context and storage, memory creation and deletion, stored-turn display, source quotes,
retraction, provider failure drafts, conflict revisions, file-to-JSON submission,
browsing without an empty query, error normalization, and multi-page evidence.
Review tests additionally cover explicit style enablement, retained drafts, stale
analysis, diagnostics, generation scope, artifact filtering/paging, source-backed
corrections, confirm/reject payloads, conflicts, invalid source IDs, and unsaved
correction guards. An import-form regression also checks explicit undated labels
and omission of date order.
The suite uses jsdom and mocked fetch. Setup tests cover existing imports,
speaker selection, progress after reload, retry while editing a persona and
model configuration guidance.

Chrome checks used the production build, file inputs, a disposable database
and fictional transcripts. Tests at 390 and 1366 px reached local model replies
and searched the archive. A 768 px check interrupted preparation, retried the
saved import and verified draft preservation without credentials.

## Reviewed style and derived records

Open **Tools → Style** to load the saved settings and a separate editable draft.
Analyze a participant using their exact imported label (e.g. `Sara`) and an
optional conversation scope. Analysis writes a new revision with metrics and
suggestions. It does not enable style or replace the draft. Small/truncated
samples and stale analyses are labelled. Review the measured words/phrases and
copy the suggestions to the draft only if useful. Copying preserves the draft's
current enable switch; it never enables style for you.

Edit length, tone, punctuation, emoji use, capitalization, language, and preferred
words. Select **Enable reviewed style for future replies** explicitly and save.
Preferred words must be individual words (maximum 10), not instructions. You can
configure style manually without any imported transcript. **Check sample** makes
local checks against the saved revision; unsaved changes are excluded. It neither
stores the sample nor calls a model, and does not establish identity or accuracy.

Open **Review** to generate extractive summaries, participant labels, candidate
topics, and candidate events. Conversation scope controls generation and browsing;
kind/status filters and pagination control the list. Generating again refreshes
pending records but preserves records already reviewed. No model is needed.

Select a record and read the current linked messages, including source lines and
IDs. Expand the original generated record to compare it with a correction. You
can confirm or reject the saved record, or edit its text and source IDs then save
a correction. The source IDs must belong to the same conversation (1–100 IDs,
validated by the server). Copy message IDs exactly, one per line; full record
inspection is also available in the API docs. Confirm/reject are disabled when
corrections are unsaved, so edits cannot be silently ignored.

`StylePanel.tsx` and `ArtifactPanel.tsx` keep the loaded revision beside the draft.
`reviewTypes.ts` describes the existing API data. A stale write returns 409: edits
stay visible, writes stop, and a clearly labelled reload button lets you discard
local edits and load the latest saved record. There is no automatic retry or
silent merge. Leaving a panel discards its unsaved draft. Navigation/profile
switches are disabled during review mutations; chat refreshes do not remount an
open review panel.

The lesson is the same as in chat: **the draft is editable screen state; saving
creates a reviewed database revision**. An original message, an extractive
candidate, and a reviewed correction remain distinct records. Source messages
are never rewritten to match a style or correction.

Direct HTTP smoke checks with a fictional transcript verified the real style
analysis/save/evaluate and artifact generation/inspect/correction APIs, including
stale-revision errors and preservation of reviewed records. The 21 component/client
tests use mocked fetch. Browser automation for these new panels was blocked by
the browser tool's URL security policy, so their visual/browser QA remains
unverified. Earlier browser checks above apply to the previous workspace checkpoint.
No hosted model was called.

## Conversation mood

Expand **Echo’s mood** above the conversation. Each chat starts with
**Adapt mood in this chat** enabled. The indicator reflects Echo’s pace
and humor. Choose **Reset mood** for a neutral tone or clear the checkbox
to stop adapting. The setting applies to this conversation only. A change
preserves your draft, past messages and reviewed persona.

## Conversation persona

To edit the persona later, open **Tools → Persona** and select both roles. Preview shows up to three
general examples plus expandable evidence for each observed pattern. Review
greetings, support, disagreement, language switching and topic openings. Use
**No preference** to omit an optional habit. **Use suggested habits** leaves
personal approvals untouched. Choose a nickname or tone cue individually, or
leave **Do not use** selected. Changing either speaker clears the draft.

Reviewing the preview makes no model request and does not enable the persona.
Check **Enable persona for future replies** and save to apply the reviewed habits.
**Share matching reply examples with the model** is a separate opt-in. It allows
up to three short message pairs from this transcript to be sent for tone.
Both sides may contain private details. Changing roles or transcripts clears
the draft choice. Uncheck sharing and save to stop sending examples.

Open **View tone examples** on an assistant turn to load the excerpts and their
original dates. **Inspect sources** shows factual evidence separately. Previous
examples remain inspectable after you change the persona.

Approved nicknames may reach the model. Removing approval and saving stops
including the nickname in future persona settings. Earlier turns stay intact.
The separate **Style** panel still controls language and other presentation
settings. A conflict keeps edits visible until you explicitly reload.

See the [active plan](../DEVELOPMENT_PLAN.md) for the remaining phases.

## Event timeline

The **Timeline** tab lists possible events from every imported conversation in
the order they were mentioned, with undated ones under **Date unknown**. Open
**Source message** to check an item. Generate records and review them under
**Review**; rejected events disappear from the timeline.

## Undated speaker-labelled text

The import form now offers **WhatsApp export (dated)** and **Speaker-labelled
text (undated)**. For undated text, the date-order field is replaced by participant
labels, one per line without colons. Enter every exact label from the file. For
`Sara:` followed on the next line by text, enter `Sara`; a second participant
`Ali:` needs another entry `Ali`. Do not enter example names if your file has
different labels.

Only exact, standalone label lines delimit messages. Other colon-ending text
stays within the message. A standalone configured label inside body text is
ambiguous, so inspect the result under **Tools → Transcript**. Inline
`Sara: Hello` does not match the supported undated layout.

The request includes `transcript_format: "speaker-labelled"` and `speakers`, with
no date order. The API preserves source lines, file order, blank source messages,
and raw records; missing dates are `null` and displayed as **Date unknown**. The
model prompt is told those dates are unknown. No private input file is shipped
with this feature or its tests.

Existing databases are backed up and upgraded on backend startup. If you had
an older server running, restart it before importing with the new form. The guided flow
prepares history in the background after a successful import.


## Reporting failures and CI

API errors now include a **Request reference** when the backend supplies a valid
server-generated ID. Share that reference and the action you tried; the backend
terminal can match it to a route/status/duration record without the transcript
being included in the log. References are validated before display. The normal
draft-preservation and conflict workflows are unchanged.

GitHub's **Checks** workflow runs `npm ci`, `npm test`, and `npm run build` on Node
24, alongside a separate backend job. Frontend tests cover
reference display and malformed-header handling. CI uses mocked providers and
fictional inputs, with no private data or hosted-model credentials. This does not
publish the UI or enable branch protection.

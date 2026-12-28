# Echo development plan

Echo should let someone upload a conversation, choose both participants and chat with an AI that responds in the selected participant's style. The archive grounds shared history. Echo can invent a present-day scene without turning it into a historical record.

This is the active roadmap. Eight phases follow Phase 7. The original ten engineering milestones in the handoff describe the existing foundation and use a separate numbering system.

## Personality and conversation

### Phase 8 - Learn how two people talk
**Complete.** Choose the user and the participant whose responses Echo should model in one imported conversation. Analysis runs locally and leaves the original messages unchanged.

- **Observed replies.** Review examples, counts and sample limits for address, humor, reply length, questions, greetings, comfort, disagreement, language switching and topic openings.
- **Review controls.** Edit estimates before saving. Nicknames and familiarity cues require separate approval. They can guide tone without establishing a real relationship. Disable the persona independently of writing style.
- **Verified.** Reversing roles changes the sample. Other speakers cannot supply the selected person's replies. Previews save nothing. Only enabled, reviewed choices guide generation after a restart.

### Phase 9 - Give every message a natural reply
**Planned.** Replace the split between fixed social phrases and historical search with a shared conversation engine. Keep the chat endpoint compatible while extracting context assembly, generation and claim checking.

- Treat current conversation, fictional present and historical recall as distinct kinds of information within one reply. Apply the same reviewed voice throughout.
- Allow a fictional answer to "How was your day?" and continue it coherently. For "Where did we first meet?" use evidence or ask naturally for a reminder. Handle both requests in a single turn.
- **Acceptance.** Paraphrases in English, Urdu and Roman Urdu work without a phrase list. No invented event becomes evidence. Exact source quotes remain inspectable even when the answer is informal.

## Context and mood

### Phase 10 - Retrieve facts and response examples separately
**Planned.** Use the current topic and recent turns to decide what context would help. Keep the existing hybrid search for facts. Add a separate search over exchanges involving the selected pair.

- For "I'm nervous", find how the speaker responded to similar messages. A previous reply can guide reassurance without implying the same event happened again.
- Scope examples to the selected import and roles. Rank factual sources independently. Keep source IDs, dates and provenance. Limit context size, remove duplicates and make sending examples to a provider an explicit choice.
- **Acceptance.** A reply example alone cannot satisfy a factual claim. Speaker swaps and unrelated profiles never leak examples. Missing examples still allow conversation. Unavailable historical search is reported honestly.

### Phase 11 - Maintain a believable mood
**Planned.** Keep a temporary emotional state for each conversation, separate from the personality baseline and the user's feelings.

- Track a small set of signals such as energy and playfulness. Update them gradually from the exchange, allow recovery toward baseline over time and let the user reset or disable moods.
- Use mood to vary phrasing, initiative and response length. Avoid guilt, pressure to keep chatting and invented explanations about real people.
- **Acceptance.** "Why so quiet?" follows the current mood across turns. A topic change can soften the mood. A fresh temporary conversation starts clean. Mood cannot alter quoted evidence or establish a memory.

## Privacy and product flow

### Phase 12 - Make retention a choice
**Planned.** The current browser saves exchanges. The target default for new chats is temporary, with long-term learning off. Existing saved sessions must remain available.

- Keep a bounded working context in memory for temporary chats. Send no session creation request and write no turns, mood, summaries or indexes from that chat. Explain provider processing separately.
- Offer "Save chat" independently from "Remember for future chats". Let users review, retract and delete new memories. Never silently promote model replies or fictional details to profile facts.
- **Acceptance.** Follow-ups work while temporary chat is open. Closing it clears the context. Database and browser storage checks find no new chat content. Saved chats reopen correctly. Saving a chat alone teaches no cross-chat facts.

### Phase 13 - Make chat the main experience
**Planned.** Guide the user from a transcript to a conversation in one flow. Keep advanced controls accessible without requiring familiarity with indexing or retrieval.

- Upload a supported export, confirm speakers, prepare the index in the background, review the persona and start talking. Show progress, retry options and a clear AI simulation label.
- Put sources, the event timeline and memory management behind optional controls. Keep the retention choice visible before sending. Preserve existing imports and the ability to search the archive directly.
- **Acceptance.** A new user can complete the flow on desktop and mobile without manual API calls. Interrupted preparation resumes safely. Missing credentials and limited samples have clear recovery instructions.

## Evaluation and release

### Phase 14 - Measure fidelity and reliability
**Planned.** Add regression tests in every phase, then evaluate the combined experience with actual models. Start with fictional conversations. Use private samples only with permission.

- Hold out whole exchanges before analysis and retrieval. Compare replies with the previous version on tone, vocabulary, code-switching, relevance and continuity. Include human ratings and check for verbatim copying.
- Test mixed questions, unsupported memories, negation, changed plans, mood resets, retraction and cross-profile isolation. Report separate results for English, Roman Urdu, Urdu and mixed messages.
- **Acceptance.** Publish reproducible fixtures, model versions, failure examples, latency and cost. Require no privacy leaks or fabricated shared events on the release cases. Record remaining uncertainties before changing defaults.

### Phase 15 - Prepare for deployment
**Planned.** Keep development local while the conversation design changes. Preserve token authentication, redacted diagnostics, backups, deletion and continuous integration.

- Measure time to first reply, provider calls and indexing cost before optimizing. Add bounded background jobs, cancellation, rate limits and monitoring that excludes message text.
- Before any remote release, verify access isolation, HTTPS, secret handling, restore procedures, retention and deletion. Test migration from an existing SQLite database and document rollback.
- **Acceptance.** Pass backend and frontend suites, production build, restore drill and deployment checks. Verify that no temporary chat enters logs, backups or search indexes. Release only after an explicit deployment decision.

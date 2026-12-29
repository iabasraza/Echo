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
**Complete.** The chat endpoint now uses a shared conversation engine. It plans each reply from the message and recent turns, then builds context, generates the reply and checks claims separately.

- **Conversation.** Echo can invent a small detail about its day and continue the scene. The same reviewed voice guides conversation and historical recall.
- **Mixed questions.** Ask about today and a first meeting together. Echo checks the historical part against sources or asks for a reminder. The browser separates the two parts and shows exact source quotes.
- **Acceptance.** English, Urdu and Roman Urdu paraphrases use model planning without a phrase list. Generated scenes stay out of the evidence index. Both parts pass review before a turn is saved.

## Context and mood

### Phase 10 - Retrieve facts and response examples separately
**Complete.** Echo uses the current message and recent conversation to find examples of how the selected person replied. Historical questions still use independent hybrid search.

- **Reply examples.** For "I'm nervous", find how the speaker responded to a similar message. Only adjacent exchanges from the selected import and roles qualify. Sharing is off by default.
- **Privacy and provenance.** With permission, Echo sends up to three short, distinct exchanges to guide tone. Inspect the messages, dates and IDs separately from factual citations.
- **Verified.** Examples cannot supply citations. Changing roles or profiles isolates the search. Missing examples allow chat to continue. Historical search errors stay visible.

### Phase 11 - Maintain a believable mood
**Complete.** Each chat has its own temporary energy and playfulness. They shape Echo's delivery without changing the reviewed personality or assigning feelings to the user.

- **Continuity.** Echo can settle into a quieter tone, get playful or celebrate. A topic change softens the effect. Each signal moves one step toward neutral every 30 minutes.
- **Controls.** Reset or disable mood in a chat without losing its messages. Fresh stateless chats start neutral. Echo should never blame or pressure someone to keep talking.
- **Verified.** "Why so quiet?" reflects the current tone. Failed turns leave it unchanged. Mood cannot supply a memory, alter source quotes or carry into another session.

## Privacy and product flow

### Phase 12 - Make retention a choice
**Complete.** New chats start temporary. Choose "Save chat" before the first message to keep a conversation locally. Existing saved chats reopen from the conversation menu.

- **Temporary chats.** The tab holds up to eight messages and the current mood. Closing, switching or reloading clears them. Configured providers still process messages and selected context.
- **Remember for future chats.** Save only the words you choose. Review, retract, restore or delete them in Memory. Saving a conversation never adds profile facts on its own.
- **Verified.** Temporary follow-ups work without creating a session or changing SQLite or browser storage. Existing chats and memories survive the upgrade. Generated scenes stay out of memory.

### Phase 13 - Make chat the main experience
**Complete.** Choose a new or existing transcript, confirm both speakers and review the suggested habits. Enabling the persona opens a fresh temporary chat labelled as an AI simulation.

- **Setup.** Echo prepares history in the background while you review replies. Follow progress or retry without uploading the file again. Small samples and missing model keys have recovery instructions.
- **Chat.** Choose whether to save before sending. Open Tools to search original messages, manage memories or view the timeline. Inspect sources directly from a cited reply.
- **Verified.** Desktop and mobile browser checks reached a first reply with a local model. Reloading during preparation and retrying a failed build preserved the import. Missing credentials kept the draft intact.

## Evaluation and release

### Phase 14 - Measure fidelity and reliability
**Automated checks passed. Human review pending.** The local model passed all 29 fictional chat cases after fixes, up from 17 in the first Phase 14 run. Use private samples only with permission.

- **Voice.** English, Roman Urdu, Urdu and mixed chats use exchanges held out of the archive. Reviewer feedback shaped shorter reassurance. Echo keeps formal address separate and follows the current interview topic.
- **Reliability.** Echo checks city names and prices against confirming quotes. It asks for a reminder when evidence is missing. Tests cover changed plans, denials, mixed questions, mood reset, memory retraction and profile isolation.
- **Acceptance.** Complete human ratings for style and safety. Check for awkward phrasing, invented shared events and privacy leaks in fresh conversations before changing defaults.

### Phase 15 - Prepare for deployment
**Local checks passed. Release held.** The production build ran on loopback with a local model. Both mobile and desktop checks reached a first reply, searched the archive and cleared temporary chat on reload.

- **Operations.** Limit preparation to four jobs. Cancel and resume from the browser. Track request time, provider calls and embedding work without logging messages. Expensive routes have per-process rate limits.
- **Recovery.** Verified local HTTPS and token checks, SQLite upgrades and rollback, backup restore, index rebuild and profile deletion. Temporary test messages stayed out of logs, backups and search.
- **Release decision.** Complete Phase 14 human review. Verify the target host, access boundaries, TLS, secrets, retention and recovery before approving any remote release.

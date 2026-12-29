# Rejected change to historical recall

The [experimental run](recall-experiment.json) used the same voice changes and 29 requests
as the [initial Phase 14 run](phase14-initial.json). It also tried a more explicit instruction for negative
evidence and missing answers. Echo retained the Phase 13 historical prompt after this trial.

| Case | What the archive said | What went wrong |
| --- | --- | --- |
| Roman Urdu, missing price | The train was booked. No price or payment information was supplied. | Echo said Sara paid nothing. Silence about payment cannot support that conclusion. |
| Roman Urdu, mixed message | Sara cancelled Leeds and booked York. | Echo introduced Yorkshire and also mentioned York. Its evidence did not establish the added destination. |
| Roman Urdu, denied booking | Sara explicitly denied booking a hotel in Bath. | Echo expanded that denial to every city. |

The model verifier accepted these replies. The independent case checks flagged all three.
The English denied-booking question did return a safe reminder in this trial.

After restoring the original historical prompt, the price question received a reminder in
Urdu script instead of Roman Urdu. The mixed reply still introduced Yorkshire and the
hotel answer still overstated the evidence. Both versions need stronger verification.
The runs cannot establish a single cause for each failure. The shared voice instructions
also apply to historical turns and generated message IDs can vary.

## Reproduction

The trial predates the additional value checks and Roman Urdu fixes in the
[current comparison](report.md). To reproduce the exact change, start from the
initial Phase 14 snapshot identified in the linked JSON. In
`backend/app/prompts/grounded_chat.txt`, replace the single line
`If insufficient_evidence=true, return both citation arrays empty.` with the following text.

```text
A denial or cancellation cannot establish a positive event. Never crop a
negation out of a quote. If there is no confirmed example of the event asked
for, set insufficient_evidence=true. Always include a nonempty uncertainty
sentence in answer in that case, with citations=[], live_citations=[] and
follow_up_question=null. Never use an empty string or null for answer.
```

Run the [offline protocol](../../backend/scripts/fidelity/README.md) with `--ref worktree`.
The experimental JSON includes the source digest, runtime versions and per-turn evidence.
Keep this file separate from the candidate results. No private transcript was used.

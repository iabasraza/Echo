import { useEffect, useState } from "react";
import { api, ApiError, errorText } from "./api";
import type { Conversation } from "./api";
import { ExchangeExample, PatternReview } from "./PersonaPatterns";
import type {
  Approvals,
  Exchange,
  Observations,
  Preferences,
} from "./PersonaPatterns";

const options = {
  address: ["neutral", "tum", "aap"],
  humor: ["subtle", "playful"],
  questions: ["rare", "occasional", "frequent"],
  reply_length: ["brief", "balanced", "detailed"],
} as const;
const labels = {
  address: "Urdu form of address",
  humor: "Humor",
  questions: "Follow-up questions",
  reply_length: "Typical reply length",
};
type BasicHabits = { [K in keyof typeof options]: (typeof options)[K][number] };
type Habits = BasicHabits & Preferences & Approvals;
type Pair = {
  conversation_id: string;
  user_speaker: string;
  target_speaker: string;
};
type Persona = Pair & {
  revision: number;
  enabled: boolean;
  share_reply_examples?: boolean;
  habits: Habits;
};
type Preview = Observations & {
  reply_count: number;
  median_words: number;
  question_count: number;
  laughter_count: number;
  informal_count: number;
  formal_count: number;
  truncated: boolean;
  suggestions: BasicHabits & Preferences;
  examples: Exchange[];
};

function applySuggestions(preview: Preview, current: Habits | null): Habits {
  return {
    ...preview.suggestions,
    approved_nickname: current?.approved_nickname,
    approved_familiarity: current?.approved_familiarity,
  };
}

const empty: Pair = {
  conversation_id: "",
  user_speaker: "",
  target_speaker: "",
};

export default function PersonaPanel({
  base,
  onBusy,
  guided,
  onSaved,
}: {
  base: string;
  onBusy: (busy: boolean) => void;
  guided?: {
    conversation: Conversation;
    ready: boolean;
    onReview: (review: boolean) => void;
  };
  onSaved?: (persona: Persona) => void;
}) {
  const selected = guided?.conversation;
  const url = base + "/persona";
  const [imports, setImports] = useState<Conversation[]>([]);
  const [speakers, setSpeakers] = useState<string[]>([]);
  const [speakersLoaded, setSpeakersLoaded] = useState(false);
  const [saved, setSaved] = useState<Persona | null>(null);
  const [pair, setPair] = useState<Pair>(empty);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [draft, setDraft] = useState<Habits | null>(null);
  const [enabled, setEnabled] = useState(false);
  const [shareExamples, setShareExamples] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [reload, setReload] = useState(0);
  const [conflict, setConflict] = useState(false);

  useEffect(() => {
    onBusy(busy);
    return () => onBusy(false);
  }, [busy, onBusy]);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    setLoading(true);
    setError("");
    setNotice("");
    setPreview(null);
    Promise.all([
      selected
        ? Promise.resolve([selected])
        : api<Conversation[]>(
            base + "/conversations",
            undefined,
            "GET",
            signal,
          ),
      api<Persona | null>(url, undefined, "GET", signal),
    ])
      .then(([rows, current]) => {
        if (signal.aborted) return;
        setImports(rows);
        setSaved(current);
        const matching =
          !selected || current?.conversation_id === selected.id
            ? current
            : null;
        setPair({
          conversation_id: matching?.conversation_id ?? rows[0]?.id ?? "",
          user_speaker: matching?.user_speaker ?? "",
          target_speaker: matching?.target_speaker ?? "",
        });
        setDraft(selected ? null : (matching?.habits ?? null));
        setEnabled(!!selected || !!matching?.enabled);
        setShareExamples(!!matching?.share_reply_examples);
        setConflict(false);
      })
      .catch((e) => {
        if (!signal.aborted) setError(errorText(e));
      })
      .finally(() => {
        if (!signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [base, url, reload, selected]);

  useEffect(() => {
    setSpeakers([]);
    setSpeakersLoaded(false);
    if (!pair.conversation_id) return;
    const controller = new AbortController();
    const { signal } = controller;
    api<string[]>(
      url +
        "/speakers?conversation_id=" +
        encodeURIComponent(pair.conversation_id),
      undefined,
      "GET",
      signal,
    )
      .then((rows) => {
        if (!signal.aborted) {
          setSpeakers(rows);
          setSpeakersLoaded(true);
        }
      })
      .catch((e) => {
        if (!signal.aborted) setError(errorText(e));
      });
    return () => controller.abort();
  }, [url, pair.conversation_id, reload]);

  function choose(next: Pair) {
    setPair(next);
    setPreview(null);
    setDraft(null);
    setEnabled(!!guided);
    setShareExamples(false);
    setNotice("");
    setError("");
  }
  const locked = busy || loading || conflict;
  async function run(action: () => Promise<void>) {
    if (locked) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await action();
    } catch (e) {
      setError(errorText(e));
      if (e instanceof ApiError && e.status === 409) setConflict(true);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      {guided ? (
        <>
          <h2>{preview ? "Review the persona" : "Who’s in this chat?"}</h2>
          <p className="muted">
            {preview
              ? "Check the suggested habits and adjust anything that feels off."
              : "Choose yourself and the person whose replies Echo should simulate. The preview runs locally."}
          </p>
        </>
      ) : (
        <>
          <p className="eyebrow">AI SIMULATION</p>
          <h2>Conversation persona</h2>
          <p className="muted">
            Choose a pair to see how one person replies to the other. Preview
            runs locally. You can choose whether Echo also sends selected
            examples to the model.
          </p>
        </>
      )}
      {error && (
        <div
          role="alert"
          className="notice error"
          ref={(element) => {
            element?.scrollIntoView?.({ block: "nearest" });
          }}
        >
          {error}
        </div>
      )}
      {notice && (
        <div role="status" className="notice">
          {notice}
        </div>
      )}
      {loading ? (
        <p role="status">Loading persona…</p>
      ) : (
        !imports.length &&
        !error && (
          <p className="notice">
            Import a transcript with two participants to begin.
          </p>
        )
      )}
      {((!guided && saved) || error) && (
        <button
          className="secondary full"
          disabled={busy || loading}
          onClick={() => {
            guided?.onReview(false);
            setReload((n) => n + 1);
          }}
        >
          {guided
            ? "Reload speakers and discard edits"
            : "Reload persona and discard edits"}
        </button>
      )}
      {saved && !guided && (
        <p className="muted small">
          {saved.enabled ? "Enabled" : "Disabled"} · {saved.target_speaker}{" "}
          replying to {saved.user_speaker} · revision {saved.revision}
        </p>
      )}
      {!!imports.length && !(guided && preview) && (
        <div className="stack">
          {selected ? (
            <p className="selected-import">
              <strong>{selected.title}</strong> · {selected.message_count}{" "}
              messages
            </p>
          ) : (
            <label>
              Transcript
              <select
                disabled={locked}
                value={pair.conversation_id}
                onChange={(e) =>
                  choose({ ...empty, conversation_id: e.target.value })
                }
              >
                {imports.map((row) => (
                  <option key={row.id} value={row.id}>
                    {row.title}
                  </option>
                ))}
              </select>
            </label>
          )}
          {speakersLoaded && speakers.length < 2 && (
            <p className="notice">
              Echo needs two people with text messages. Choose another
              transcript or check the participant labels in your export.
            </p>
          )}
          {(["user_speaker", "target_speaker"] as const).map((key) => (
            <label key={key}>
              {key === "user_speaker" ? "I am" : "Model replies from"}
              <select
                value={pair[key]}
                disabled={locked || !speakers.length}
                onChange={(e) => choose({ ...pair, [key]: e.target.value })}
              >
                <option value="">Choose a participant</option>
                {speakers.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </label>
          ))}
          {pair.user_speaker && pair.user_speaker === pair.target_speaker && (
            <p className="muted small">Choose two different participants.</p>
          )}
          <button
            className={guided ? "primary" : "secondary"}
            disabled={
              locked ||
              !speakersLoaded ||
              !pair.user_speaker ||
              !pair.target_speaker ||
              pair.user_speaker === pair.target_speaker
            }
            onClick={() =>
              run(async () => {
                const result = await api<Preview>(url + "/preview", pair);
                setPreview(result);
                guided?.onReview(true);
                setDraft(
                  (current) =>
                    current ??
                    (saved &&
                    saved.conversation_id === pair.conversation_id &&
                    saved.user_speaker === pair.user_speaker &&
                    saved.target_speaker === pair.target_speaker
                      ? saved.habits
                      : applySuggestions(result, null)),
                );
              })
            }
          >
            {guided
              ? busy
                ? "Reading replies…"
                : "Confirm speakers"
              : "Preview habits"}
          </button>
        </div>
      )}
      {guided && preview && (
        <button
          className="secondary"
          disabled={busy}
          onClick={() => {
            setPreview(null);
            setDraft(null);
            guided.onReview(false);
          }}
        >
          Change speakers
        </button>
      )}
      {preview && (
        <section className="analysis-summary" aria-label="Observed replies">
          <h3>
            {pair.target_speaker} replying to {pair.user_speaker}
          </h3>
          <p className="muted small">
            Only consecutive messages count. In groups, the intended recipient
            can be uncertain.
          </p>
          <dl className="metrics">
            <div>
              <dt>Replies</dt>
              <dd>{preview.reply_count}</dd>
            </div>
            <div>
              <dt>Median words</dt>
              <dd>{preview.median_words}</dd>
            </div>
            <div>
              <dt>Questions</dt>
              <dd>{preview.question_count}</dd>
            </div>
          </dl>
          <p className="muted small">
            Laughter markers in {preview.laughter_count} replies. Informal
            address in {preview.informal_count}, formal in{" "}
            {preview.formal_count}.
          </p>
          {preview.reply_count < 20 && (
            <p className="notice">
              Small sample. Adjust the suggestions below or choose a longer chat
              with more replies between these two speakers.
            </p>
          )}
          {preview.truncated && (
            <p className="muted small">
              Showing patterns from the first 1,000 replies.
            </p>
          )}
          <details>
            <summary>Example exchanges · up to 240 characters each</summary>
            {preview.examples.map((item) => (
              <ExchangeExample key={item.reply_id} pair={pair} item={item} />
            ))}
          </details>
          <button
            className="secondary full"
            disabled={locked}
            onClick={() => setDraft(applySuggestions(preview, draft))}
          >
            Use suggested habits
          </button>
        </section>
      )}
      {draft && (
        <form
          className="stack"
          onSubmit={(event) => {
            event.preventDefault();
            if (guided && !guided.ready) return;
            void run(async () => {
              const result = await api<Persona>(
                url,
                {
                  ...pair,
                  revision: saved?.revision ?? 0,
                  enabled,
                  ...(enabled && shareExamples
                    ? { share_reply_examples: true }
                    : {}),
                  habits: draft,
                },
                "PUT",
              );
              setSaved(result);
              onSaved?.(result);
              setShareExamples(!!result.share_reply_examples);
              setNotice(
                result.enabled
                  ? "Persona enabled for future replies."
                  : "Persona saved and disabled.",
              );
            });
          }}
        >
          <h3>Review habits</h3>
          <div className="habit-fields">
            {(Object.keys(options) as (keyof BasicHabits)[]).map((key) => (
              <label key={key}>
                {labels[key]}
                <select
                  value={draft[key]}
                  disabled={locked}
                  onChange={(e) =>
                    setDraft({ ...draft, [key]: e.target.value })
                  }
                >
                  {options[key].map((v) => (
                    <option key={v} value={v}>
                      {v}
                    </option>
                  ))}
                </select>
              </label>
            ))}
          </div>
          <PatternReview
            compact={!!guided}
            pair={pair}
            preview={preview}
            draft={draft}
            locked={locked}
            onChange={(changes) => setDraft({ ...draft, ...changes })}
          />
          <p className="muted small">
            Enabled Style settings take priority for length, language and tone.
            Saving replaces the previous persona for this profile.
          </p>
          {!guided && (
            <label className="remember">
              <input
                type="checkbox"
                checked={enabled}
                disabled={locked}
                onChange={(e) => {
                  setEnabled(e.target.checked);
                  if (!e.target.checked) setShareExamples(false);
                }}
              />{" "}
              Enable persona for future replies
            </label>
          )}
          <div className="example-sharing">
            <label className="remember">
              <input
                type="checkbox"
                disabled={locked || !enabled}
                checked={shareExamples}
                onChange={(e) => setShareExamples(e.target.checked)}
              />
              Share matching reply examples with the model
            </label>
            <p className="muted small">
              Echo can send up to three short exchanges between{" "}
              {pair.user_speaker} and {pair.target_speaker} to guide tone. Both
              messages may contain private details.
            </p>
          </div>
          {guided && (
            <p className="muted small">
              This enables {pair.target_speaker}’s reviewed style for this
              profile. Starting a fresh temporary chat clears any open temporary
              messages.{" "}
              {guided.ready
                ? ""
                : "Finish preparing the history above to start."}
            </p>
          )}
          <button
            className="primary"
            disabled={locked || (!!guided && !guided.ready)}
          >
            {guided
              ? busy
                ? "Saving…"
                : "Enable persona and start chat"
              : "Save reviewed persona"}
          </button>
        </form>
      )}
    </>
  );
}

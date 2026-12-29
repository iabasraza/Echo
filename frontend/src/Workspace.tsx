import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { api, allPages, allSessions, ApiError, errorText } from "./api";
import type {
  Profile,
  Mood,
  Session,
  Turn,
  Citation,
  ReplyExampleSource,
} from "./api";
import Tools from "./Tools";
import PersonaPanel from "./PersonaPanel";
import StylePanel from "./StylePanel";
import ArtifactPanel from "./ArtifactPanel";
import TimelinePanel from "./TimelinePanel";

export default function Workspace({
  profile,
  onBusy,
}: {
  profile: Profile;
  onBusy: (busy: boolean) => void;
}) {
  const base = `/profiles/${profile.id}`;
  const [sessions, setSessions] = useState<Session[]>([]);
  const [session, setSession] = useState<Session | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);
  const [reviewBusy, setReviewBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [remember, setRemember] = useState(false);
  const [tab, setTab] = useState<
    | "sources"
    | "history"
    | "memory"
    | "import"
    | "persona"
    | "style"
    | "review"
    | "timeline"
  >("sources");
  const [citations, setCitations] = useState<Citation[]>([]);
  const [refresh, setRefresh] = useState(0);
  const bottom = useRef<HTMLDivElement>(null);
  useEffect(() => {
    onBusy(busy || loading || reviewBusy);
    return () => onBusy(false);
  }, [busy, loading, reviewBusy, onBusy]);
  useEffect(() => {
    const controller = new AbortController();
    allSessions(`${base}/sessions`, controller.signal)
      .then((rows) => {
        setSessions(rows);
        const previous = localStorage.getItem(`echo.session.${profile.id}`);
        const initial =
          rows.find((row) => row.id === previous) ?? rows.at(-1) ?? null;
        setSession(initial);
        if (!initial) setLoading(false);
      })
      .catch((e) => {
        if (!controller.signal.aborted) {
          setError(errorText(e));
          setLoading(false);
        }
      });
    return () => controller.abort();
  }, [base, profile.id]);
  const sessionId = session?.id;
  useEffect(() => {
    if (!sessionId) return;
    const controller = new AbortController();
    setLoading(true);
    setTurns([]);
    setCitations([]);
    setError("");
    setMessage("");
    setRemember(false);
    Promise.all([
      api<Session>(
        `${base}/sessions/${sessionId}`,
        undefined,
        "GET",
        controller.signal,
      ),
      allPages<Turn>(`${base}/sessions/${sessionId}/turns`, controller.signal),
    ])
      .then(([latest, rows]) => {
        setSession(latest);
        setTurns(rows);
        localStorage.setItem(`echo.session.${profile.id}`, sessionId);
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(errorText(e));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [base, sessionId, profile.id]);
  useEffect(() => {
    bottom.current?.scrollIntoView?.({ behavior: "smooth", block: "end" });
  }, [turns.length]);
  async function newSession() {
    setBusy(true);
    setError("");
    try {
      const next = await api<Session>(`${base}/sessions`, {
        title: `Chat ${sessions.length + 1}`,
      });
      setSessions([...sessions, next]);
      setSession(next);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  async function reloadSession() {
    const [latest, rows] = await Promise.all([
      api<Session>(`${base}/sessions/${sessionId}`),
      allPages<Turn>(`${base}/sessions/${sessionId}/turns`),
    ]);
    setSession(latest);
    setTurns(rows);
    setSessions((previous) =>
      previous.map((row) => (row.id === latest.id ? latest : row)),
    );
  }
  async function changeMood(action: "reset" | "enable" | "disable") {
    if (!session || busy || loading) return;
    setBusy(true);
    setError("");
    try {
      const latest = await api<Session>(
        `${base}/sessions/${session.id}/mood`,
        { revision: session.revision, action },
        "PATCH",
      );
      setSession(latest);
      setSessions((rows) =>
        rows.map((row) => (row.id === latest.id ? latest : row)),
      );
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        try {
          await reloadSession();
        } catch {
          // Show the original conflict without losing the draft.
        }
      }
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  async function send(event: FormEvent) {
    event.preventDefault();
    if (!session || !message.trim() || busy || loading) return;
    setBusy(true);
    setError("");
    let accepted = false;
    try {
      await api("/chat", {
        profile_id: profile.id,
        session_id: session.id,
        session_revision: session.revision,
        message: message.trim(),
        remember: remember ? [message.trim()] : [],
        allow_follow_up: true,
      });
      accepted = true;
      setMessage("");
      setRemember(false);
      setRefresh((value) => value + 1);
      await reloadSession();
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        try {
          await reloadSession();
        } catch {
          /* Keep the original conflict visible. */
        }
      }
      setError(
        accepted
          ? "Your message was saved, but the view could not refresh. Reload this page before sending another message."
          : `${errorText(e)}${e instanceof ApiError && e.status === 409 ? " Review the refreshed conversation before trying again." : ""}`,
      );
      if (accepted) setLoading(true);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <header className="workspace-header">
        <div>
          <p className="eyebrow">YOUR WORKSPACE / {profile.name}</p>
          <h1>Conversations, with context.</h1>
        </div>
        <button
          className="secondary"
          disabled={reviewBusy}
          onClick={() => setTab("import")}
        >
          ↥ Import transcript
        </button>
      </header>
      <div className="workspace-grid">
        <section className="chat-panel" aria-label="Chat">
          <div className="chat-toolbar">
            <label className="sr-only" htmlFor="session">
              Conversation
            </label>
            <select
              id="session"
              disabled={busy || loading || !sessions.length}
              value={sessionId ?? ""}
              onChange={(e) =>
                setSession(sessions.find((row) => row.id === e.target.value)!)
              }
            >
              {!sessions.length && (
                <option value="">No conversations yet</option>
              )}
              {sessions.map((row) => (
                <option key={row.id} value={row.id}>
                  {row.title}
                </option>
              ))}
            </select>
            <button
              className="secondary"
              disabled={busy || loading}
              onClick={newSession}
            >
              + New chat
            </button>
          </div>
          {session?.mood && (
            <details key={session.id} className="chat-mood">
              <summary>
                Echo’s mood <MoodBadge mood={session.mood} />
              </summary>
              <p>
                Echo adjusts its pace and humor in this chat. The effect fades
                with time. Resetting keeps your messages and persona intact.
              </p>
              <div>
                <label className="remember">
                  <input
                    type="checkbox"
                    checked={session.mood.enabled}
                    disabled={busy || loading}
                    onChange={(event) =>
                      changeMood(event.target.checked ? "enable" : "disable")
                    }
                  />
                  Adapt mood in this chat
                </label>
                <button
                  className="secondary"
                  disabled={!session.mood.enabled || busy || loading}
                  onClick={() => changeMood("reset")}
                >
                  Reset mood
                </button>
              </div>
            </details>
          )}
          <div
            className="turn-list"
            aria-live="polite"
            aria-busy={loading || busy}
          >
            {loading ? (
              <p className="empty">Loading conversation…</p>
            ) : !turns.length ? (
              <div className="chat-welcome">
                <span className="echo-mark">◖</span>
                <h2>Start a conversation with Echo.</h2>
                <p>
                  {session
                    ? "Say hello or ask about a past conversation."
                    : "Choose + New chat to begin."}
                </p>
                <div className="hint">
                  After importing a chat, open Persona to choose whose replies
                  Echo should model.
                </div>
              </div>
            ) : (
              turns.map((turn) => (
                <article key={turn.id} className={`turn ${turn.role}`}>
                  <p className="speaker">
                    {turn.role === "user" ? "YOU" : "ECHO"}
                    {(turn.persona || !!turn.conversational_length) &&
                      " · AI SIMULATION"}
                    {turn.status === "memory_saved" && " · MEMORY SAVED"}
                  </p>
                  <TurnContent turn={turn} />
                  {turn.follow_up_question && (
                    <p className="follow-up">{turn.follow_up_question}</p>
                  )}
                  {(turn.citations.length > 0 ||
                    turn.live_citations.length > 0) && (
                    <button
                      className="source-link"
                      onClick={() => {
                        setCitations([
                          ...turn.citations,
                          ...turn.live_citations,
                        ]);
                        setTab("sources");
                      }}
                    >
                      Inspect{" "}
                      {turn.citations.length + turn.live_citations.length}{" "}
                      source(s) ↗
                    </button>
                  )}
                  {!!turn.reply_example_sources?.length && (
                    <ReplyExamples
                      url={`${base}/sessions/${sessionId}/turns/${turn.id}/reply-examples`}
                    />
                  )}
                </article>
              ))
            )}
            {busy && (
              <p className="working" role="status">
                Working…
              </p>
            )}
            <div ref={bottom} />
          </div>
          {error && (
            <div className="notice error" role="alert">
              {error}
            </div>
          )}
          <form className="composer" onSubmit={send}>
            <label className="sr-only" htmlFor="message">
              Message
            </label>
            <textarea
              id="message"
              placeholder={
                session ? "Message Echo…" : "Create a new chat to begin…"
              }
              maxLength={220}
              value={message}
              disabled={!session || busy || loading}
              onChange={(e) => setMessage(e.target.value)}
            />
            <div className="composer-bottom">
              <label className="remember">
                <input
                  type="checkbox"
                  checked={remember}
                  disabled={!session || busy || loading}
                  onChange={(e) => setRemember(e.target.checked)}
                />{" "}
                Save this message as live memory
              </label>
              <span className="count">{message.length}/220</span>
              <button
                className="primary"
                disabled={!session || busy || loading || !message.trim()}
              >
                {remember ? "Save memory" : "Send"} ↑
              </button>
            </div>
            <p className="composer-note">
              {remember
                ? "Also saves your words for future chats in this profile. No model request is made."
                : "Chats are saved locally. Messages and selected context go to OpenAI when configured. AI replies can be wrong."}
            </p>
          </form>
        </section>
        <aside className="inspector">
          <nav className="tabs" aria-label="Workspace tools">
            {(
              [
                "sources",
                "history",
                "memory",
                "import",
                "persona",
                "style",
                "review",
                "timeline",
              ] as const
            ).map((item) => (
              <button
                key={item}
                disabled={reviewBusy}
                aria-pressed={tab === item}
                className={tab === item ? "active" : ""}
                onClick={() => setTab(item)}
              >
                {item === "history"
                  ? "Transcript"
                  : item[0].toUpperCase() + item.slice(1)}
              </button>
            ))}
          </nav>
          <div className="inspector-body">
            {tab === "sources" ? (
              <>
                <p className="eyebrow">FOLLOW THE EVIDENCE</p>
                <h2>Where a reply comes from</h2>
                <p className="muted">
                  Select “Inspect sources” below a reply to see its quoted
                  evidence. Imported history and live memories stay distinct.
                </p>
                {citations.length ? (
                  citations.map((citation, index) => (
                    <div className="evidence" key={index}>
                      <span className="badge">
                        {citation.message_id
                          ? "Imported message"
                          : "Live memory"}
                      </span>
                      <blockquote>{citation.quote}</blockquote>
                      <p className="source-id">
                        {citation.message_id ?? citation.memory_id}
                      </p>
                      <p className="muted small">
                        Quoted at reply time. A live memory may since have been
                        retracted.
                      </p>
                    </div>
                  ))
                ) : (
                  <div className="empty-card">
                    No reply selected yet.
                    <br />
                    Your sources will appear here.
                  </div>
                )}
              </>
            ) : tab === "persona" ? (
              <PersonaPanel base={base} onBusy={setReviewBusy} />
            ) : tab === "style" ? (
              <StylePanel base={base} onBusy={setReviewBusy} />
            ) : tab === "timeline" ? (
              <TimelinePanel base={base} />
            ) : tab === "review" ? (
              <ArtifactPanel base={base} onBusy={setReviewBusy} />
            ) : (
              <Tools key={`${tab}-${refresh}`} tab={tab} base={base} />
            )}
          </div>
        </aside>
      </div>
    </>
  );
}

// The API counts Unicode code points, while JS string indices count UTF-16 units.
function TurnContent({ turn }: { turn: Turn }) {
  const boundary = turn.conversational_length;
  if (boundary && turn.status !== "casual") {
    const text = Array.from(turn.content);
    return (
      <>
        <div className="turn-content">{text.slice(0, boundary).join("")}</div>
        <p className="speaker">
          {turn.status === "answered" ? "FROM SOURCES" : "UNCONFIRMED"}
        </p>
        <div className="turn-content">
          {text.slice(boundary).join("").trimStart()}
        </div>
      </>
    );
  }
  return <div className="turn-content">{turn.content}</div>;
}

type ExamplePreview = ReplyExampleSource & { prompt: string; reply: string };

function ReplyExamples({ url }: { url: string }) {
  const [items, setItems] = useState<ExamplePreview[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  return (
    <details
      className="reply-examples"
      onToggle={async (event) => {
        if (!event.currentTarget.open || items.length || loading) return;
        setLoading(true);
        setError("");
        try {
          setItems(await api<ExamplePreview[]>(url));
        } catch (e) {
          setError(errorText(e));
        } finally {
          setLoading(false);
        }
      }}
    >
      <summary className="source-link">View tone examples</summary>
      <p>
        These excerpts guided the writing style. They provide no evidence for
        factual claims.
      </p>
      {loading && <p role="status">Loading examples…</p>}
      {error && <p role="alert">{error}</p>}
      {items.map((item) => (
        <div className="evidence" key={item.reply_id}>
          <strong>
            Message · {item.prompt_timestamp?.slice(0, 10) ?? "Undated"}
          </strong>
          <blockquote dir="auto">{item.prompt}</blockquote>
          <strong>
            Reply · {item.reply_timestamp?.slice(0, 10) ?? "Undated"}
          </strong>
          <blockquote dir="auto">{item.reply}</blockquote>
          <p className="source-id">
            Import {item.conversation_id} · Message {item.prompt_id} · Reply{" "}
            {item.reply_id}
          </p>
        </div>
      ))}
    </details>
  );
}

function MoodBadge({ mood }: { mood: Mood }) {
  // Mirror the server's recovery between turns without polling or writing state.
  const [, refresh] = useState(0);
  const step = 30 * 60 * 1000;
  const age = mood.updated_at
    ? Math.max(0, Date.now() - Date.parse(mood.updated_at))
    : 0;
  const steps = Math.floor(age / step);
  const active =
    Math.max(Math.abs(mood.energy), Math.abs(mood.playfulness)) > steps;
  useEffect(() => {
    if (!mood.enabled || !mood.updated_at || !active) return;
    const timer = window.setTimeout(
      () => refresh((n) => n + 1),
      step - (age % step),
    );
    return () => window.clearTimeout(timer);
  }, [active, age, mood.enabled, mood.updated_at]);
  let label = "Steady";
  if (!mood.enabled) label = "Off";
  else if (mood.energy < -steps) label = "Quiet";
  else if (mood.playfulness > steps) label = "Playful";
  else if (mood.energy > steps) label = "Lively";
  else if (mood.playfulness < -steps) label = "Gentle";
  return <span aria-live="polite">{label}</span>;
}

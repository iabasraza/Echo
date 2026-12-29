import { useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { api, allPages, allSessions, ApiError, errorText } from "./api";
import type {
  Profile,
  Mood,
  Session,
  Turn,
  Citation,
  ExamplePreview,
} from "./api";
import { appendExchange, neutralMood, recentTurns } from "./temporaryChat";
import type { TemporaryContext, TemporaryReply } from "./temporaryChat";
import Tools from "./Tools";
import ChatSetup from "./ChatSetup";
import { usePreparation, PreparationNotice, ModelNotice } from "./Preparation";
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
  const preparation = usePreparation(base);
  const speaker = preparation.status?.target_speaker;
  const [setup, setSetup] = useState(false);
  const [sessions, setSessions] = useState<Session[]>([]);
  const [session, setSession] = useState<Session | null>(null);
  const [temporaryMood, setTemporaryMood] = useState(neutralMood);
  const [context, setContext] = useState<TemporaryContext>({});
  const pending = useRef<AbortController | null>(null);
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
    | null
    | "persona"
    | "style"
    | "review"
    | "timeline"
  >(null);
  const [citations, setCitations] = useState<Citation[]>([]);
  const [refresh, setRefresh] = useState(0);
  const tools = useRef<HTMLElement>(null);
  const composer = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    if (tab) {
      tools.current?.focus();
      tools.current?.scrollIntoView?.({ block: "nearest" });
    }
  }, [tab]);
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
        setLoading(false);
      })
      .catch((e) => {
        if (!controller.signal.aborted) {
          setError(errorText(e));
          setLoading(false);
        }
      });
    return () => controller.abort();
  }, [base, profile.id]);
  const mood = session ? (session.mood ?? neutralMood) : temporaryMood;
  const locked = busy || loading || reviewBusy;
  const clearTemporary = useCallback(() => {
    pending.current?.abort();
    setTurns([]);
    setCitations([]);
    setContext({});
    setTemporaryMood(neutralMood);
    setRemember(false);
    setMessage("");
    setError("");
  }, []);
  useEffect(() => {
    if (session) return;
    // A tab restored from the browser's back/forward cache must start fresh.
    window.addEventListener("pagehide", clearTemporary);
    return () => {
      window.removeEventListener("pagehide", clearTemporary);
      pending.current?.abort();
    };
  }, [session, clearTemporary]);
  useEffect(() => {
    if (turns.length)
      bottom.current?.scrollIntoView?.({ behavior: "smooth", block: "end" });
  }, [turns]);

  async function selectChat(id: string) {
    clearTemporary();
    setSession(null);
    if (!id) return;
    setLoading(true);
    try {
      await reloadSession(id);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setLoading(false);
    }
  }
  async function saveChat() {
    if (session || turns.length || locked) return;
    setBusy(true);
    setError("");
    try {
      const next = await api<Session>(`${base}/sessions`, {
        title: `Chat ${sessions.length + 1}`,
      });
      setSessions([...sessions, next]);
      setSession(next);
      if (!temporaryMood.enabled) {
        setSession(
          await api<Session>(
            `${base}/sessions/${next.id}/mood`,
            {
              revision: next.revision,
              action: "disable",
            },
            "PATCH",
          ),
        );
      }
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  async function reloadSession(id: string) {
    const [latest, rows] = await Promise.all([
      api<Session>(`${base}/sessions/${id}`),
      allPages<Turn>(`${base}/sessions/${id}/turns`),
    ]);
    setSession(latest);
    setTurns(rows);
    setSessions((previous) =>
      previous.map((row) => (row.id === latest.id ? latest : row)),
    );
  }
  async function forgetContext() {
    if (!session) {
      clearTemporary();
    } else {
      setCitations([]);
      await reloadSession(session.id);
    }
  }
  async function changeMood(action: "reset" | "enable" | "disable") {
    if (locked) return;
    if (!session) {
      setTemporaryMood({ ...neutralMood, enabled: action !== "disable" });
      return;
    }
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
          await reloadSession(session.id);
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
    const text = message.trim();
    if (!text || locked) return;
    setBusy(true);
    setError("");
    const controller = new AbortController();
    pending.current = controller;
    let accepted = false;
    try {
      if (session) {
        await api("/chat", {
          profile_id: profile.id,
          session_id: session.id,
          session_revision: session.revision,
          message: text,
          remember: remember ? [text] : [],
          allow_follow_up: true,
        });
        accepted = true;
      } else if (remember) {
        await api(
          `${base}/live-memories`,
          { content: text },
          "POST",
          controller.signal,
        );
        if (controller.signal.aborted) return;
        setTab("memory");
      } else {
        const reply = await api<TemporaryReply>(
          "/chat",
          {
            profile_id: profile.id,
            message: text,
            recent_turns: recentTurns(turns),
            temporary_context: context,
            mood: temporaryMood,
            allow_follow_up: !turns
              .slice(-4)
              .some((turn) => turn.follow_up_question),
          },
          "POST",
          controller.signal,
        );
        if (controller.signal.aborted) return;
        setTurns(appendExchange(turns, text, reply));
        setTemporaryMood(reply.mood);
        setContext(reply.temporary_context);
      }
      setMessage("");
      setRemember(false);
      if (remember) setRefresh((value) => value + 1);
      if (session) await reloadSession(session.id);
    } catch (e) {
      if (controller.signal.aborted) return;
      if (!session && e instanceof ApiError && e.status === 412) {
        clearTemporary();
        setMessage(text);
      }
      if (e instanceof ApiError && (e.status === 409 || e.status === 503))
        preparation.refresh();
      const indexRequired =
        e instanceof ApiError && e.status === 409 && /index/i.test(e.message);
      const conflict =
        session && e instanceof ApiError && e.status === 409 && !indexRequired;
      if (conflict) {
        try {
          await reloadSession(session.id);
        } catch {
          /* Keep the original conflict visible. */
        }
      }
      setError(
        accepted
          ? "Your message was saved, but the view could not refresh. Reload this page before sending another message."
          : indexRequired
            ? "Finish preparing your history above, then send your message again."
            : `${errorText(e)}${conflict ? " Review the refreshed conversation before trying again." : ""}`,
      );
      if (accepted) setLoading(true);
    } finally {
      pending.current = null;
      setBusy(false);
    }
  }
  function backToChat() {
    setTab(null);
    setSetup(false);
    window.requestAnimationFrame(() => composer.current?.focus());
  }
  if (setup) {
    return (
      <ChatSetup
        base={base}
        preparation={preparation}
        busy={reviewBusy}
        onBusy={setReviewBusy}
        onClose={backToChat}
        onStart={() => {
          clearTemporary();
          setSession(null);
          preparation.refresh();
          backToChat();
        }}
      />
    );
  }
  const hasHistory = preparation.status && preparation.status.state !== "empty";
  return (
    <div className={tab ? "workspace with-tools" : "workspace"}>
      <header className="workspace-header">
        <div>
          <p className="eyebrow">AI SIMULATION · {profile.name}</p>
          <h1>
            {speaker ? (
              <>
                Chat with <bdi>{speaker}</bdi>
              </>
            ) : (
              "Chat with Echo"
            )}
          </h1>
        </div>
        <div className="chat-actions">
          <button
            className="secondary"
            disabled={locked}
            onClick={() => setSetup(true)}
          >
            ↥ Import transcript
          </button>
          <button
            className="secondary"
            disabled={reviewBusy || busy}
            aria-expanded={!!tab}
            onClick={() => (tab ? backToChat() : setTab("history"))}
          >
            {tab ? "Back to chat" : "Tools"}
          </button>
        </div>
      </header>
      <PreparationNotice preparation={preparation} />
      <ModelNotice preparation={preparation} />
      <div className="workspace-grid">
        <section className="chat-panel" aria-label="Chat">
          <div className="chat-toolbar">
            <label className="sr-only" htmlFor="session">
              Conversation
            </label>
            <select
              id="session"
              disabled={locked || !sessions.length}
              value={session?.id ?? ""}
              onChange={(e) => selectChat(e.target.value)}
            >
              <option value="">Temporary chat</option>
              {sessions.map((row) => (
                <option key={row.id} value={row.id}>
                  {row.title}
                </option>
              ))}
            </select>
            {!session && !turns.length ? (
              <button
                className="secondary"
                disabled={locked}
                onClick={saveChat}
              >
                Save chat
              </button>
            ) : (
              <button
                className="secondary"
                disabled={locked}
                onClick={() => selectChat("")}
              >
                {session ? "+ New chat" : "Close chat"}
              </button>
            )}
          </div>
          <details key={session?.id ?? "temporary"} className="chat-mood">
            <summary>
              Echo’s mood <MoodBadge mood={mood} />
            </summary>
            <p>
              Echo adjusts its pace and humor in this chat. The effect fades
              with time. Resetting keeps your messages and persona intact.
            </p>
            <div>
              <label className="remember">
                <input
                  type="checkbox"
                  checked={mood.enabled}
                  disabled={locked}
                  onChange={(event) =>
                    changeMood(event.target.checked ? "enable" : "disable")
                  }
                />
                Adapt mood in this chat
              </label>
              <button
                className="secondary"
                disabled={!mood.enabled || locked}
                onClick={() => changeMood("reset")}
              >
                Reset mood
              </button>
            </div>
          </details>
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
                <h2>
                  {speaker ? (
                    <>
                      Say hello to <bdi>{speaker}</bdi>.
                    </>
                  ) : (
                    "Who would you like to chat with?"
                  )}
                </h2>
                <p>
                  {speaker
                    ? "Echo uses the reviewed persona and looks up shared history in your imports."
                    : "Use a chat export to shape Echo’s replies, or just start typing."}
                </p>
                {!speaker && (
                  <button
                    className="primary"
                    disabled={locked}
                    onClick={() => setSetup(true)}
                  >
                    {hasHistory ? "Continue setup" : "Set up a chat"}
                  </button>
                )}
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
                      url={
                        session
                          ? `${base}/sessions/${session.id}/turns/${turn.id}/reply-examples`
                          : undefined
                      }
                      previews={turn.reply_examples}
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
              ref={composer}
              id="message"
              placeholder={
                speaker ? "Message " + speaker + "…" : "Message Echo…"
              }
              autoComplete="off"
              maxLength={220}
              value={message}
              disabled={locked}
              onChange={(e) => setMessage(e.target.value)}
            />
            <div className="composer-bottom">
              <label className="remember">
                <input
                  type="checkbox"
                  checked={remember}
                  disabled={locked}
                  onChange={(e) => setRemember(e.target.checked)}
                />{" "}
                Remember for future chats
              </label>
              <span className="count">{message.length}/220</span>
              <button className="primary" disabled={locked || !message.trim()}>
                {remember ? "Save memory" : "Send"} ↑
              </button>
            </div>
            <p className="composer-note">
              {remember ? (
                session ? (
                  "Save these words in this chat and in profile memory. No model request is made."
                ) : (
                  "Save only these words in profile memory. The chat stays temporary. No model request is made."
                )
              ) : (
                <>
                  {session
                    ? "Saved locally. Sending a message does not add it to profile memory."
                    : turns.length
                      ? "Temporary. Only the last 8 messages stay in this tab. Closing or switching chats clears them."
                      : "Temporary by default. Choose Save chat before sending to keep this conversation."}{" "}
                  When configured, OpenAI processes messages and selected
                  context. AI replies can be wrong.
                </>
              )}
            </p>
          </form>
        </section>
        {tab && (
          <aside
            className="inspector"
            tabIndex={-1}
            ref={tools}
            aria-label="Chat tools"
          >
            <nav className="tabs" aria-label="Workspace tools">
              {(
                [
                  "sources",
                  "history",
                  "memory",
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
            <div className="inspector-body" key={tab}>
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
                          Quoted at reply time. A live memory may since have
                          been retracted.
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
                <PersonaPanel
                  base={base}
                  onBusy={setReviewBusy}
                  onSaved={() => preparation.refresh()}
                />
              ) : tab === "style" ? (
                <StylePanel base={base} onBusy={setReviewBusy} />
              ) : tab === "timeline" ? (
                <TimelinePanel base={base} />
              ) : tab === "review" ? (
                <ArtifactPanel base={base} onBusy={setReviewBusy} />
              ) : (
                <Tools
                  key={`${tab}-${refresh}`}
                  tab={tab}
                  base={base}
                  onForget={forgetContext}
                  onBusy={setReviewBusy}
                  chatBusy={busy || loading}
                />
              )}
            </div>
          </aside>
        )}
      </div>
    </div>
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

function ReplyExamples({
  url,
  previews,
}: {
  url?: string;
  previews?: ExamplePreview[];
}) {
  const [items, setItems] = useState<ExamplePreview[]>(previews ?? []);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  return (
    <details
      className="reply-examples"
      onToggle={async (event) => {
        if (!url || !event.currentTarget.open || items.length || loading)
          return;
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

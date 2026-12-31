import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { api, allPages, allSessions, ApiError, errorText } from "./api";
import type { Profile, Reply, Session, Source, Turn } from "./api";
import ChatSetup from "./ChatSetup";
import History from "./History";
import { ModelNotice, PreparationNotice, usePreparation } from "./Preparation";

export default function Workspace({
  profile,
  onBusy,
}: {
  profile: Profile;
  onBusy: (busy: boolean) => void;
}) {
  const base = `/profiles/${profile.id}`;
  const preparation = usePreparation(base);
  const person = preparation.status?.target_speaker;
  const ready = !!person && preparation.status?.state === "ready";
  const [setup, setSetup] = useState(false);
  const [sessions, setSessions] = useState<Session[]>([]);
  const [session, setSession] = useState<Session | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [settingUp, setSettingUp] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState("");
  // Either the messages behind one reply, or the whole imported chat.
  const [panel, setPanel] = useState<Source[] | "history" | null>(null);
  const composer = useRef<HTMLTextAreaElement>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const busy = loading || sending;

  useEffect(() => {
    onBusy(busy || settingUp);
    return () => onBusy(false);
  }, [busy, settingUp, onBusy]);
  useEffect(() => {
    const controller = new AbortController();
    allSessions(`${base}/sessions`, controller.signal)
      .then(async (rows) => {
        setSessions(rows);
        // Continue where the last chat stopped.
        if (rows.length) await open(rows[0], controller.signal);
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(errorText(e));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [base]);
  useEffect(() => {
    if (turns.length) bottom.current?.scrollIntoView?.({ block: "end" });
  }, [turns, sending]);
  useEffect(() => {
    if (!sending) composer.current?.focus();
  }, [sending]);

  async function open(row: Session, signal?: AbortSignal) {
    const rows = await allPages<Turn>(
      `${base}/sessions/${row.id}/turns`,
      signal,
    );
    setSession(row);
    setTurns(rows);
  }
  function newChat() {
    setSession(null);
    setTurns([]);
    setPanel(null);
    setDeleting(false);
    setError("");
    composer.current?.focus();
  }
  async function selectChat(id: string) {
    newChat();
    const row = sessions.find((item) => item.id === id);
    if (!row) return;
    setLoading(true);
    try {
      await open(row);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setLoading(false);
    }
  }
  async function deleteChat() {
    if (!session) return;
    setLoading(true);
    try {
      await api(`${base}/sessions/${session.id}`, undefined, "DELETE");
      setSessions(sessions.filter((row) => row.id !== session.id));
      newChat();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setLoading(false);
    }
  }
  async function send(event?: FormEvent) {
    event?.preventDefault();
    const text = message.trim();
    if (!text || busy || !ready) return;
    const before = turns;
    const said: Turn = {
      id: crypto.randomUUID(),
      role: "user",
      content: text,
      sources: [],
    };
    setTurns([...before, said]);
    setMessage("");
    setSending(true);
    setError("");
    let current = session;
    try {
      if (!current) {
        current = await api<Session>(`${base}/sessions`, {
          title: Array.from(text).slice(0, 40).join(""),
        });
        setSession(current);
        setSessions([current, ...sessions]);
      }
      const reply = await api<Reply>("/chat", {
        profile_id: profile.id,
        session_id: current.id,
        session_revision: current.revision,
        message: text,
      });
      setTurns([
        ...before,
        said,
        {
          id: said.id + "-reply",
          role: "assistant",
          content: reply.answer,
          sources: reply.sources,
        },
      ]);
      const updated = { ...current, revision: reply.session_revision };
      setSession(updated);
      setSessions((rows) =>
        rows.map((row) => (row.id === updated.id ? updated : row)),
      );
    } catch (e) {
      setMessage(text);
      setTurns(before);
      setError(errorText(e));
      if (e instanceof ApiError && e.status === 409 && current) {
        preparation.refresh();
        try {
          // Another tab may have continued this chat, or a lost reply was saved.
          const latest = await api<Session>(`${base}/sessions/${current.id}`);
          await open(latest);
        } catch {
          // Keep the first error visible.
        }
      }
    } finally {
      setSending(false);
    }
  }

  if (setup)
    return (
      <ChatSetup
        base={base}
        preparation={preparation}
        busy={settingUp}
        onBusy={setSettingUp}
        onClose={() => setSetup(false)}
        onStart={() => {
          newChat();
          preparation.refresh();
          setSetup(false);
        }}
      />
    );
  return (
    <div className="workspace">
      <PreparationNotice preparation={preparation} />
      <ModelNotice preparation={preparation} />
      <div className={panel ? "workspace-grid with-panel" : "workspace-grid"}>
        <section className="chat-panel" aria-label="Chat">
          <header className="chat-toolbar">
            <div className="chat-person">
              <h1>
                <bdi>{person ?? "Echo"}</bdi>
              </h1>
              {person && <span className="badge">AI simulation</span>}
            </div>
            <div className="chat-actions">
              {!!sessions.length && (
                <select
                  aria-label="Saved chats"
                  disabled={busy}
                  value={session?.id ?? ""}
                  onChange={(e) => selectChat(e.target.value)}
                >
                  <option value="">New chat</option>
                  {sessions.map((row) => (
                    <option key={row.id} value={row.id}>
                      {row.title}
                    </option>
                  ))}
                </select>
              )}
              {session &&
                (deleting ? (
                  <>
                    <button
                      className="secondary"
                      disabled={busy}
                      onClick={deleteChat}
                    >
                      Confirm delete
                    </button>
                    <button
                      className="secondary"
                      onClick={() => setDeleting(false)}
                    >
                      Keep
                    </button>
                  </>
                ) : (
                  <button
                    className="secondary"
                    disabled={busy}
                    onClick={() => setDeleting(true)}
                  >
                    Delete chat
                  </button>
                ))}
              {person && (
                <button
                  className="secondary"
                  aria-expanded={panel === "history"}
                  onClick={() =>
                    setPanel(panel === "history" ? null : "history")
                  }
                >
                  History
                </button>
              )}
              <button
                className="secondary"
                disabled={busy}
                onClick={() => setSetup(true)}
              >
                Upload
              </button>
            </div>
          </header>
          <div className="turn-list" aria-live="polite" aria-busy={busy}>
            {loading ? (
              <p className="empty">Loading…</p>
            ) : turns.length ? (
              turns.map((turn) => (
                <article key={turn.id} className={`turn ${turn.role}`}>
                  {turn.content
                    .split(/\n+/)
                    .filter((line) => line.trim())
                    .map((line, index) => (
                      <p className="bubble" dir="auto" key={index}>
                        {line}
                      </p>
                    ))}
                  {!!turn.sources.length && (
                    <button
                      className="source-link"
                      onClick={() => setPanel(turn.sources)}
                    >
                      Related messages
                    </button>
                  )}
                </article>
              ))
            ) : (
              <div className="chat-welcome">
                <svg
                  className="echo-mark"
                  viewBox="-60 -60 312 392"
                  aria-hidden="true"
                >
                  <circle cx="24" cy="136" r="24" />
                  <path d="M54 82a72 72 0 0 1 0 111M84 46a126 126 0 0 1-3 183M117 6a190 190 0 0 1-5 258" />
                </svg>
                <h2>
                  {person ? (
                    <>
                      Say hello to <bdi>{person}</bdi>.
                    </>
                  ) : (
                    "Who would you like to talk to?"
                  )}
                </h2>
                {!person && (
                  <button
                    className="primary"
                    disabled={!preparation.status}
                    onClick={() => setSetup(true)}
                  >
                    Set up a chat
                  </button>
                )}
              </div>
            )}
            {sending && (
              <p className="working" role="status">
                <bdi>{person}</bdi> is typing…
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
            <textarea
              ref={composer}
              aria-label="Message"
              rows={1}
              dir="auto"
              placeholder={person ? `Message ${person}…` : "Message…"}
              autoComplete="off"
              maxLength={2000}
              value={message}
              disabled={busy || !ready}
              onChange={(e) => setMessage(e.target.value)}
              onKeyDown={(e) => {
                if (
                  e.key === "Enter" &&
                  !e.shiftKey &&
                  !e.nativeEvent.isComposing
                ) {
                  e.preventDefault();
                  void send();
                }
              }}
            />
            <button
              className="primary"
              disabled={busy || !ready || !message.trim()}
            >
              Send
            </button>
          </form>
        </section>
        {panel && (
          <aside className="inspector" aria-label="Past messages">
            <button className="secondary" onClick={() => setPanel(null)}>
              Close
            </button>
            {panel === "history" ? (
              <History base={base} />
            ) : (
              <>
                <h2>Related messages</h2>
                <p className="muted">
                  Echo looked at these past messages before replying.
                </p>
                {panel.map((source, index) => (
                  <article className="transcript-message" key={index}>
                    <div className="message-heading">
                      <strong>{source.speaker}</strong>
                      {source.timestamp && (
                        <time>
                          {new Date(source.timestamp).toLocaleDateString()}
                        </time>
                      )}
                    </div>
                    <p dir="auto">{source.quote}</p>
                  </article>
                ))}
              </>
            )}
          </aside>
        )}
      </div>
    </div>
  );
}

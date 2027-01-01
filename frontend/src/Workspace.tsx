import { useEffect, useRef, useState } from "react";
import type {
  CSSProperties,
  FormEvent,
  PointerEvent as ReactPointerEvent,
} from "react";
import { api, allPages, allSessions, ApiError, errorText } from "./api";
import type { InitiateReply, Profile, Reply, Session, Turn } from "./api";
import ChatSetup from "./ChatSetup";
import logo from "./logo.webp";
import { ModelNotice, PreparationNotice, usePreparation } from "./Preparation";
import ProfileFooter from "./ProfileFooter";
import SettingsPanel from "./SettingsPanel";
import type { ThemeMode } from "./theme";

const RAIL_DEFAULT = 272;
const RAIL_MIN = 210;
const RAIL_MAX = 440;
const RAIL_KEY = "echo.sidebarWidth";
const AUTO_OPENER_DELAY_MS = 1400;
const AUTO_FOLLOWUP_DELAY_MS = 75_000;

function clampRailWidth(value: number) {
  return Math.min(RAIL_MAX, Math.max(RAIL_MIN, Math.round(value)));
}

function loadRailWidth() {
  const saved = Number(localStorage.getItem(RAIL_KEY));
  return Number.isFinite(saved) && saved > 0
    ? clampRailWidth(saved)
    : RAIL_DEFAULT;
}

type ViewMode = "chat" | "setup" | "new-profile" | "settings";

function SidebarIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      width="16"
      height="16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.9"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <rect x="3" y="4" width="18" height="16" rx="2.5" />
      <path d="M9 4v16" />
    </svg>
  );
}

export function ThemeToggleButton({
  theme,
  onToggle,
}: {
  theme: ThemeMode;
  onToggle: () => void;
}) {
  return (
    <button
      type="button"
      className="icon-pill theme-toggle"
      aria-label={
        theme === "day" ? "Switch to dark mode" : "Switch to light mode"
      }
      title={
        theme === "day" ? "Dark mode (Quiet Pine)" : "Light mode (Soft Sage)"
      }
      onClick={onToggle}
    >
      {theme === "day" ? (
        <svg
          viewBox="0 0 24 24"
          width="16"
          height="16"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.9"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z" />
        </svg>
      ) : (
        <svg
          viewBox="0 0 24 24"
          width="16"
          height="16"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.9"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <circle cx="12" cy="12" r="4" />
          <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41" />
        </svg>
      )}
    </button>
  );
}

export default function Workspace({
  profile,
  profiles,
  startInSetup = false,
  globalError = "",
  busy: parentBusy,
  theme,
  onThemeChange,
  onSelectProfile,
  onCreateProfile,
  onProfileRenamed,
  onProfileDeleted,
}: {
  profile: Profile;
  profiles: Profile[];
  startInSetup?: boolean;
  globalError?: string;
  busy: boolean;
  theme: ThemeMode;
  onThemeChange: (theme: ThemeMode) => void;
  onSelectProfile: (id: string) => void;
  onCreateProfile: (name: string) => Promise<void>;
  onProfileRenamed: (profile: Profile) => void;
  onProfileDeleted: (id: string) => void;
}) {
  const base = `/profiles/${profile.id}`;
  const preparation = usePreparation(base);
  const hasPerson = !!preparation.status?.target_speaker;
  const ready = hasPerson && preparation.status?.state === "ready";
  const proactiveEnabled = preparation.status?.proactive_messages ?? true;
  // Always display the user's chosen profile name rather than raw contact names.
  const displayName = profile.name;
  const initial = Array.from(displayName.trim())[0]?.toUpperCase() ?? "E";

  const [view, setView] = useState<ViewMode>(startInSetup ? "setup" : "chat");
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [railWidth, setRailWidth] = useState(loadRailWidth);
  const [resizing, setResizing] = useState(false);
  const [sessions, setSessions] = useState<Session[]>([]);
  const [session, setSession] = useState<Session | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [initiating, setInitiating] = useState(false);
  const [autoOpenerCancelled, setAutoOpenerCancelled] = useState(false);
  const [settingUp, setSettingUp] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const composer = useRef<HTMLTextAreaElement>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const initiativeAbort = useRef<AbortController | null>(null);
  const sessionRef = useRef<Session | null>(null);
  const sendingRef = useRef(false);
  const pendingQueue = useRef<{ id: string; text: string }[]>([]);
  const activeChatToken = useRef(0);
  // Keep navigation and composer responsive even while the model is generating a reply.
  const navBusy = settingUp || parentBusy;

  useEffect(() => {
    sessionRef.current = session;
  }, [session]);

  function cancelInitiative() {
    if (initiativeAbort.current) {
      initiativeAbort.current.abort();
      initiativeAbort.current = null;
    }
    setInitiating(false);
  }

  useEffect(() => {
    const controller = new AbortController();
    allSessions(`${base}/sessions`, controller.signal)
      .then(async (rows) => {
        setSessions(rows);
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
    if (turns.length || initiating)
      bottom.current?.scrollIntoView?.({ block: "end" });
  }, [turns, sending, initiating]);

  useEffect(
    () => () => {
      activeChatToken.current += 1;
      pendingQueue.current = [];
      cancelInitiative();
    },
    [],
  );

  useEffect(() => {
    if (view === "chat") composer.current?.focus();
  }, [view]);

  async function open(row: Session, signal?: AbortSignal) {
    const rows = await allPages<Turn>(
      `${base}/sessions/${row.id}/turns`,
      signal,
    );
    sessionRef.current = row;
    setSession(row);
    setTurns(rows);
  }

  function newChat() {
    activeChatToken.current += 1;
    pendingQueue.current = [];
    sendingRef.current = false;
    setSending(false);
    cancelInitiative();
    setAutoOpenerCancelled(false);
    setView("chat");
    sessionRef.current = null;
    setSession(null);
    setTurns([]);
    setDeletingId(null);
    setError("");
    composer.current?.focus();
  }

  async function selectChat(id: string) {
    activeChatToken.current += 1;
    pendingQueue.current = [];
    sendingRef.current = false;
    setSending(false);
    cancelInitiative();
    setAutoOpenerCancelled(false);
    setView("chat");
    sessionRef.current = null;
    setSession(null);
    setTurns([]);
    setDeletingId(null);
    setError("");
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

  async function deleteChat(targetId: string) {
    setLoading(true);
    try {
      await api(`${base}/sessions/${targetId}`, undefined, "DELETE");
      setSessions((rows) => rows.filter((row) => row.id !== targetId));
      setDeletingId(null);
      if (session?.id === targetId) {
        newChat();
      }
    } catch (e) {
      setError(errorText(e));
    } finally {
      setLoading(false);
    }
  }

  function refreshTitleWithAi(sessionId: string) {
    void api<Session>(`${base}/sessions/${sessionId}/title`, {})
      .then((titled) => {
        setSessions((rows) =>
          rows.map((row) =>
            row.id === sessionId ? { ...row, title: titled.title } : row,
          ),
        );
        setSession((current) =>
          current && current.id === sessionId
            ? { ...current, title: titled.title }
            : current,
        );
      })
      .catch(() => {
        // Keep default title if background title generation is unavailable.
      });
  }

  async function initiateChat(kind: "opener" | "followup", manual: boolean) {
    if (!ready || loading || sendingRef.current || initiating) return;
    const token = activeChatToken.current;
    const controller = new AbortController();
    initiativeAbort.current = controller;
    setInitiating(true);
    if (manual) setError("");
    const current = sessionRef.current;
    try {
      const result = await api<InitiateReply>(
        "/chat/initiate",
        {
          profile_id: profile.id,
          ...(current
            ? {
                session_id: current.id,
                session_revision: current.revision,
              }
            : {}),
          kind,
          manual,
        },
        "POST",
        controller.signal,
      );
      if (controller.signal.aborted || activeChatToken.current !== token)
        return;
      const incoming: Turn = {
        id: crypto.randomUUID(),
        role: "assistant",
        content: result.answer,
        sources: result.sources,
      };
      setTurns((prev) => [...prev, incoming]);
      const updated: Session = {
        id: result.session_id,
        title: current?.title ?? result.session_title,
        revision: result.session_revision,
      };
      sessionRef.current = updated;
      setSession(updated);
      setSessions((rows) =>
        rows.some((row) => row.id === updated.id)
          ? rows.map((row) => (row.id === updated.id ? updated : row))
          : [updated, ...rows],
      );
      if (!current) {
        refreshTitleWithAi(updated.id);
      }
    } catch (e) {
      if (
        !controller.signal.aborted &&
        activeChatToken.current === token &&
        manual
      ) {
        setError(errorText(e));
      }
    } finally {
      if (initiativeAbort.current === controller) {
        initiativeAbort.current = null;
        setInitiating(false);
      }
    }
  }

  // Automatically let the person start a fresh chat if the user pauses on a blank chat.
  useEffect(() => {
    if (
      view !== "chat" ||
      !ready ||
      !proactiveEnabled ||
      autoOpenerCancelled ||
      loading ||
      sending ||
      initiating ||
      session ||
      turns.length > 0 ||
      message.trim()
    ) {
      return;
    }
    const timer = window.setTimeout(() => {
      void initiateChat("opener", false);
    }, AUTO_OPENER_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, [
    view,
    ready,
    proactiveEnabled,
    autoOpenerCancelled,
    loading,
    sending,
    initiating,
    session,
    turns.length,
    message,
  ]);

  // Send at most one natural follow-up after an idle pause in an active chat, then back off.
  useEffect(() => {
    if (
      view !== "chat" ||
      !ready ||
      !proactiveEnabled ||
      loading ||
      sending ||
      initiating ||
      !session ||
      turns.length === 0 ||
      message.trim()
    ) {
      return;
    }
    let trailingAssistant = 0;
    for (let i = turns.length - 1; i >= 0; i--) {
      if (turns[i].role === "assistant") trailingAssistant++;
      else break;
    }
    if (trailingAssistant >= 2) return;

    const timer = window.setTimeout(() => {
      if (document.visibilityState !== "hidden") {
        void initiateChat("followup", false);
      }
    }, AUTO_FOLLOWUP_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, [
    view,
    ready,
    proactiveEnabled,
    loading,
    sending,
    initiating,
    session,
    turns,
    message,
  ]);

  async function drainQueue(token: number) {
    if (sendingRef.current) return;
    sendingRef.current = true;
    setSending(true);
    setError("");

    try {
      while (
        pendingQueue.current.length > 0 &&
        activeChatToken.current === token
      ) {
        const batch = pendingQueue.current.splice(0);
        const combinedText = batch.map((item) => item.text).join("\n");
        const batchIds = new Set(batch.map((item) => item.id));
        let current = sessionRef.current;
        const isFirstTurn = !current;

        try {
          if (!current) {
            current = await api<Session>(`${base}/sessions`, {
              title: "New chat",
            });
            if (activeChatToken.current !== token) break;
            sessionRef.current = current;
            setSession(current);
            setSessions((rows) => [current!, ...rows]);
          }
          const reply = await api<Reply>("/chat", {
            profile_id: profile.id,
            session_id: current.id,
            session_revision: current.revision,
            message: combinedText,
          });
          if (activeChatToken.current !== token) break;

          const replyTurn: Turn = {
            id: batch[batch.length - 1].id + "-reply",
            role: "assistant",
            content: reply.answer,
            sources: reply.sources,
          };
          setTurns((prev) => {
            const queuedIds = new Set(pendingQueue.current.map((q) => q.id));
            const insertAt = prev.findIndex((t) => queuedIds.has(t.id));
            if (insertAt === -1) return [...prev, replyTurn];
            return [
              ...prev.slice(0, insertAt),
              replyTurn,
              ...prev.slice(insertAt),
            ];
          });
          const updated = { ...current, revision: reply.session_revision };
          sessionRef.current = updated;
          setSession(updated);
          setSessions((rows) =>
            rows.map((row) => (row.id === updated.id ? updated : row)),
          );
          if (isFirstTurn) {
            refreshTitleWithAi(updated.id);
          }
        } catch (e) {
          if (activeChatToken.current !== token) break;
          pendingQueue.current = [];
          setTurns((prev) => prev.filter((t) => !batchIds.has(t.id)));
          setMessage((prev) => (prev ? prev : combinedText));
          setError(errorText(e));
          if (e instanceof ApiError && e.status === 409 && current) {
            preparation.refresh();
            try {
              const latest = await api<Session>(
                `${base}/sessions/${current.id}`,
              );
              if (activeChatToken.current === token) {
                await open(latest);
              }
            } catch {
              // Keep the first error visible.
            }
          }
          break;
        }
      }
    } finally {
      if (activeChatToken.current === token) {
        sendingRef.current = false;
        setSending(false);
      }
    }
  }

  function send(event?: FormEvent) {
    event?.preventDefault();
    const text = message.trim();
    if (!text || loading || !ready) return;
    cancelInitiative();
    setAutoOpenerCancelled(true);
    const said: Turn = {
      id: crypto.randomUUID(),
      role: "user",
      content: text,
      sources: [],
    };
    setTurns((prev) => [...prev, said]);
    setMessage("");
    pendingQueue.current.push({ id: said.id, text });
    composer.current?.focus();
    void drainQueue(activeChatToken.current);
  }

  function startResize(event: ReactPointerEvent<HTMLDivElement>) {
    event.preventDefault();
    const startX = event.clientX;
    const startWidth = railWidth;
    setResizing(true);

    function onMove(moveEvent: PointerEvent) {
      const next = clampRailWidth(startWidth + (moveEvent.clientX - startX));
      setRailWidth(next);
    }

    function onUp(upEvent: PointerEvent) {
      const next = clampRailWidth(startWidth + (upEvent.clientX - startX));
      setRailWidth(next);
      localStorage.setItem(RAIL_KEY, String(next));
      setResizing(false);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    }

    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  }

  const toggleTheme = () => onThemeChange(theme === "day" ? "night" : "day");
  const appClasses = [
    "app",
    sidebarOpen ? "" : "rail-collapsed",
    resizing ? "rail-resizing" : "",
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <div
      className={appClasses}
      style={{ "--rail-width": `${railWidth}px` } as CSSProperties}
    >
      <aside className="rail" aria-hidden={!sidebarOpen}>
        <div className="rail-top">
          <div className="rail-brand-row">
            <a className="brand" href="/" aria-label="Echo home">
              <img src={logo} alt="" width="640" height="206" />
            </a>
            <button
              type="button"
              className="rail-icon-btn ghost"
              aria-label="Hide sidebar"
              title="Hide sidebar"
              onClick={() => setSidebarOpen(false)}
            >
              <SidebarIcon />
            </button>
          </div>
          <button
            type="button"
            className="new-chat-btn"
            disabled={navBusy}
            onClick={newChat}
          >
            <span className="plus-icon" aria-hidden="true">
              +
            </span>
            <span>New chat</span>
          </button>
        </div>

        <nav className="rail-chats" aria-label="Saved chats">
          <div className="rail-section-title">Chats</div>
          {sessions.length ? (
            <ul className="chat-list">
              {sessions.map((row) => {
                const active = view === "chat" && session?.id === row.id;
                const confirming = deletingId === row.id;
                return (
                  <li
                    key={row.id}
                    className={active ? "chat-row active" : "chat-row"}
                  >
                    {confirming ? (
                      <div className="chat-confirm-row">
                        <span className="chat-item-title">{row.title}</span>
                        <div className="chat-confirm-actions">
                          <button
                            type="button"
                            className="chat-confirm-btn danger"
                            disabled={navBusy}
                            onClick={() => void deleteChat(row.id)}
                          >
                            Confirm delete
                          </button>
                          <button
                            type="button"
                            className="chat-confirm-btn"
                            disabled={navBusy}
                            onClick={() => setDeletingId(null)}
                          >
                            Keep
                          </button>
                        </div>
                      </div>
                    ) : (
                      <>
                        <button
                          type="button"
                          className={active ? "chat-item active" : "chat-item"}
                          aria-current={active ? "page" : undefined}
                          disabled={navBusy}
                          onClick={() => void selectChat(row.id)}
                        >
                          <svg
                            viewBox="0 0 24 24"
                            width="15"
                            height="15"
                            fill="none"
                            stroke="currentColor"
                            strokeWidth="1.8"
                            strokeLinecap="round"
                            strokeLinejoin="round"
                            aria-hidden="true"
                          >
                            <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
                          </svg>
                          <span className="chat-item-title">{row.title}</span>
                        </button>
                        <button
                          type="button"
                          className="chat-delete-btn"
                          aria-label="Delete chat"
                          title="Delete chat"
                          disabled={navBusy}
                          onClick={() => setDeletingId(row.id)}
                        >
                          <svg
                            viewBox="0 0 24 24"
                            width="14"
                            height="14"
                            fill="none"
                            stroke="currentColor"
                            strokeWidth="1.9"
                            strokeLinecap="round"
                            strokeLinejoin="round"
                            aria-hidden="true"
                          >
                            <path d="M3 6h18M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2m2 0v13a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V6h12Z" />
                          </svg>
                        </button>
                      </>
                    )}
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="rail-empty">No chats yet</p>
          )}
        </nav>

        <ProfileFooter
          profiles={profiles}
          selected={profile.id}
          busy={navBusy}
          newProfileOpen={view === "new-profile"}
          settingsOpen={view === "settings"}
          onSelect={onSelectProfile}
          onNewProfile={() =>
            setView(view === "new-profile" ? "chat" : "new-profile")
          }
          onToggleSettings={() =>
            setView(view === "settings" ? "chat" : "settings")
          }
        />
        {sidebarOpen && (
          <div
            className="rail-resizer"
            role="separator"
            aria-label="Resize sidebar"
            aria-orientation="vertical"
            aria-valuemin={RAIL_MIN}
            aria-valuemax={RAIL_MAX}
            aria-valuenow={railWidth}
            tabIndex={0}
            onPointerDown={startResize}
            onDoubleClick={() => {
              setRailWidth(RAIL_DEFAULT);
              localStorage.setItem(RAIL_KEY, String(RAIL_DEFAULT));
            }}
            onKeyDown={(e) => {
              if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
                e.preventDefault();
                const delta = e.key === "ArrowRight" ? 16 : -16;
                const next = clampRailWidth(railWidth + delta);
                setRailWidth(next);
                localStorage.setItem(RAIL_KEY, String(next));
              }
            }}
          />
        )}
      </aside>

      <main>
        {view !== "chat" && (
          <header className="utility-bar">
            <div>
              {!sidebarOpen && (
                <button
                  type="button"
                  className="icon-pill"
                  aria-label="Show sidebar"
                  title="Show sidebar"
                  onClick={() => setSidebarOpen(true)}
                >
                  <SidebarIcon />
                </button>
              )}
            </div>
            <ThemeToggleButton theme={theme} onToggle={toggleTheme} />
          </header>
        )}

        {globalError && (
          <div className="notice error" role="alert">
            {globalError}{" "}
            <button onClick={() => window.location.reload()}>Reload</button>
          </div>
        )}

        {view === "new-profile" ? (
          <ChatSetup
            includeProfileStep={true}
            creatingProfile={true}
            canClose={true}
            busy={settingUp || parentBusy}
            onBusy={setSettingUp}
            onCreateProfile={onCreateProfile}
            onClose={() => setView("chat")}
            onStart={() => setView("chat")}
          />
        ) : view === "setup" ? (
          <ChatSetup
            base={base}
            preparation={preparation}
            includeProfileStep={startInSetup}
            canClose={true}
            busy={settingUp}
            onBusy={setSettingUp}
            onClose={() => setView("chat")}
            onStart={() => {
              newChat();
              preparation.refresh();
              setView("chat");
            }}
          />
        ) : view === "settings" ? (
          <SettingsPanel
            profile={profile}
            base={base}
            preparation={preparation}
            theme={theme}
            onThemeChange={onThemeChange}
            onClose={() => setView("chat")}
            onOpenUpload={() => setView("setup")}
            onPeopleChanged={() => {
              newChat();
              preparation.refresh();
            }}
            onProfileRenamed={onProfileRenamed}
            onProfileDeleted={onProfileDeleted}
          />
        ) : (
          <div className="workspace animate-fade">
            <header className="chat-toolbar">
              <div className="chat-person">
                {!sidebarOpen && (
                  <button
                    type="button"
                    className="icon-pill"
                    aria-label="Show sidebar"
                    title="Show sidebar"
                    onClick={() => setSidebarOpen(true)}
                  >
                    <SidebarIcon />
                  </button>
                )}
                <span className="person-avatar" aria-hidden="true">
                  {initial}
                </span>
                <h1>
                  <bdi>{displayName}</bdi>
                </h1>
                {hasPerson && <span className="badge">AI simulation</span>}
              </div>

              <div className="chat-actions">
                <ThemeToggleButton theme={theme} onToggle={toggleTheme} />
              </div>
            </header>

            <div className="status-banners">
              <PreparationNotice preparation={preparation} />
              <ModelNotice preparation={preparation} />
            </div>

            <div className="workspace-grid">
              <section className="chat-panel" aria-label="Chat">
                <div
                  className="turn-list"
                  aria-live="polite"
                  aria-busy={loading || sending}
                >
                  {loading ? (
                    <p className="empty">Loading…</p>
                  ) : turns.length ? (
                    <div className="turn-column">
                      {turns.map((turn) => {
                        const lines = turn.content
                          .split(/\n+/)
                          .filter((line) => line.trim());
                        return (
                          <article
                            key={turn.id}
                            className={`turn ${turn.role}`}
                          >
                            {lines.map((line, index) => (
                              <p
                                className="bubble"
                                dir="auto"
                                key={index}
                                style={
                                  {
                                    "--stagger": `${Math.min(index * 65, 260)}ms`,
                                  } as CSSProperties
                                }
                              >
                                {line}
                              </p>
                            ))}
                          </article>
                        );
                      })}
                      {(sending || initiating) && (
                        <div className="typing-turn" role="status">
                          <div className="typing-bubble" aria-hidden="true">
                            <span />
                            <span />
                            <span />
                          </div>
                          <span className="working">
                            <bdi>{displayName}</bdi> is typing…
                          </span>
                        </div>
                      )}
                      <div ref={bottom} />
                    </div>
                  ) : initiating ? (
                    <div className="turn-column">
                      <div className="typing-turn" role="status">
                        <div className="typing-bubble" aria-hidden="true">
                          <span />
                          <span />
                          <span />
                        </div>
                        <span className="working">
                          <bdi>{displayName}</bdi> is typing…
                        </span>
                      </div>
                      <div ref={bottom} />
                    </div>
                  ) : (
                    <div className="chat-welcome animate-rise">
                      <svg
                        className="echo-mark"
                        viewBox="-60 -60 312 392"
                        aria-hidden="true"
                      >
                        <circle cx="24" cy="136" r="24" />
                        <path
                          className="wave wave-1"
                          d="M54 82a72 72 0 0 1 0 111"
                        />
                        <path
                          className="wave wave-2"
                          d="M84 46a126 126 0 0 1-3 183"
                        />
                        <path
                          className="wave wave-3"
                          d="M117 6a190 190 0 0 1-5 258"
                        />
                      </svg>
                      <h2>
                        {hasPerson ? (
                          <>
                            Say hello to <bdi>{displayName}</bdi>.
                          </>
                        ) : (
                          "Who would you like to talk to?"
                        )}
                      </h2>
                      <p className="muted">
                        {hasPerson
                          ? "Start typing below, or let them break the ice first."
                          : "Upload a WhatsApp or text conversation to begin."}
                      </p>
                      {hasPerson ? (
                        <button
                          type="button"
                          className="secondary"
                          disabled={loading || !ready || initiating}
                          onClick={() => void initiateChat("opener", true)}
                        >
                          Let <bdi>{displayName}</bdi> start
                        </button>
                      ) : (
                        <button
                          type="button"
                          className="primary"
                          disabled={!preparation.status}
                          onClick={() => setView("setup")}
                        >
                          Set up a chat
                        </button>
                      )}
                    </div>
                  )}
                </div>

                {error && (
                  <div className="composer-error">
                    <div className="notice error" role="alert">
                      {error}
                    </div>
                  </div>
                )}

                <div className="composer-wrap">
                  <form className="composer" onSubmit={send}>
                    <textarea
                      ref={composer}
                      aria-label="Message"
                      rows={1}
                      dir="auto"
                      placeholder={
                        hasPerson ? `Message ${displayName}…` : "Message…"
                      }
                      autoComplete="off"
                      maxLength={2000}
                      value={message}
                      disabled={loading || !ready}
                      onChange={(e) => {
                        const val = e.target.value;
                        if (val && initiating) {
                          cancelInitiative();
                          setAutoOpenerCancelled(true);
                        }
                        setMessage(val);
                      }}
                      onKeyDown={(e) => {
                        if (
                          e.key === "Enter" &&
                          !e.shiftKey &&
                          !e.nativeEvent.isComposing
                        ) {
                          e.preventDefault();
                          send();
                        }
                      }}
                    />
                    {hasPerson && !message.trim() && (
                      <button
                        type="button"
                        className="nudge-btn"
                        aria-label={`Let ${displayName} text`}
                        title={`Let ${displayName} say something`}
                        disabled={loading || sending || !ready || initiating}
                        onClick={() =>
                          void initiateChat(
                            session && turns.length ? "followup" : "opener",
                            true,
                          )
                        }
                      >
                        <svg
                          viewBox="0 0 24 24"
                          width="16"
                          height="16"
                          fill="none"
                          stroke="currentColor"
                          strokeWidth="1.9"
                          strokeLinecap="round"
                          strokeLinejoin="round"
                          aria-hidden="true"
                        >
                          <path d="M12 3v3m0 12v3M3 12h3m12 0h3m-2.6-6.4-2.1 2.1M8.7 15.3l-2.1 2.1m0-10.8 2.1 2.1m6.6 6.6 2.1 2.1" />
                        </svg>
                      </button>
                    )}
                    <button
                      className={
                        message.trim()
                          ? "primary send-btn ready"
                          : "primary send-btn"
                      }
                      disabled={loading || !ready || !message.trim()}
                    >
                      <span>Send</span>
                      <svg
                        viewBox="0 0 24 24"
                        width="15"
                        height="15"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="2.2"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        aria-hidden="true"
                      >
                        <path d="M12 19V5m0 0-6 6m6-6 6 6" />
                      </svg>
                    </button>
                  </form>
                </div>
              </section>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}

import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { api, errorText } from "./api";
import type { AppSettings, Conversation, PeopleChoice, Profile } from "./api";
import History from "./History";
import type { Preparation } from "./Preparation";
import type { ThemeMode } from "./theme";

interface Speaker {
  name: string;
  message_count: number;
}

export default function SettingsPanel({
  profile,
  base,
  preparation,
  theme,
  onThemeChange,
  onClose,
  onOpenUpload,
  onPeopleChanged,
  onProfileRenamed,
  onProfileDeleted,
}: {
  profile: Profile;
  base: string;
  preparation: Preparation;
  theme?: ThemeMode;
  onThemeChange?: (theme: ThemeMode) => void;
  onClose: () => void;
  onOpenUpload: () => void;
  onPeopleChanged: () => void;
  onProfileRenamed: (profile: Profile) => void;
  onProfileDeleted: (id: string) => void;
}) {
  const [settings, setSettings] = useState<AppSettings>();
  const [apiKey, setApiKey] = useState("");
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [speakers, setSpeakers] = useState<Speaker[]>([]);
  const [conversationId, setConversationId] = useState("");
  const [targetSpeaker, setTargetSpeaker] = useState("");
  const [userSpeaker, setUserSpeaker] = useState("");
  const [profileName, setProfileName] = useState(profile.name);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [savedNotice, setSavedNotice] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      api<AppSettings>("/settings", undefined, "GET", controller.signal),
      api<Conversation[]>(
        `${base}/conversations`,
        undefined,
        "GET",
        controller.signal,
      ),
      api<PeopleChoice | null>(
        `${base}/people`,
        undefined,
        "GET",
        controller.signal,
      ),
    ])
      .then(([loadedSettings, convs, people]) => {
        if (controller.signal.aborted) return;
        setSettings(loadedSettings);
        setConversations(convs);
        const activeConv = people?.conversation_id ?? convs[0]?.id ?? "";
        setConversationId(activeConv);
        setTargetSpeaker(people?.target_speaker ?? "");
        setUserSpeaker(people?.user_speaker ?? "");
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
    if (!conversationId) {
      setSpeakers([]);
      return;
    }
    const controller = new AbortController();
    api<Speaker[]>(
      `${base}/conversations/${conversationId}/speakers`,
      undefined,
      "GET",
      controller.signal,
    )
      .then((rows) => {
        if (controller.signal.aborted) return;
        setSpeakers(rows);
        if (rows.length && !rows.some((r) => r.name === targetSpeaker)) {
          setTargetSpeaker(rows[0].name);
          setUserSpeaker(rows[1]?.name ?? "");
        }
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(errorText(e));
      });
    return () => controller.abort();
  }, [base, conversationId]);

  const otherSpeakers = speakers.filter((row) => row.name !== targetSpeaker);
  const resolvedUser =
    otherSpeakers.length === 1 ? otherSpeakers[0].name : userSpeaker;

  async function renameProfile(event: FormEvent) {
    event.preventDefault();
    if (!profileName.trim()) return;
    setBusy(true);
    setError("");
    setSavedNotice("");
    try {
      const updated = await api<Profile>(
        base,
        { name: profileName.trim() },
        "PATCH",
      );
      onProfileRenamed(updated);
      setSavedNotice("Profile renamed.");
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  async function removeProfile() {
    setBusy(true);
    setError("");
    try {
      await api(base, undefined, "DELETE");
      onProfileDeleted(profile.id);
    } catch (e) {
      setError(errorText(e));
      setBusy(false);
    }
  }

  async function saveChatChoice(event: FormEvent) {
    event.preventDefault();
    if (!conversationId || !targetSpeaker || !resolvedUser) return;
    setBusy(true);
    setError("");
    setSavedNotice("");
    try {
      await api(
        `${base}/people`,
        {
          conversation_id: conversationId,
          user_speaker: resolvedUser,
          target_speaker: targetSpeaker,
        },
        "PUT",
      );
      preparation.refresh(true);
      onPeopleChanged();
      setSavedNotice("Updated active chat and person.");
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  async function saveModelAndContext(event: FormEvent) {
    event.preventDefault();
    if (!settings) return;
    setBusy(true);
    setError("");
    setSavedNotice("");
    try {
      const updated = await api<AppSettings>(
        "/settings",
        {
          provider: settings.provider,
          base_url: settings.base_url,
          model: settings.model,
          ...(apiKey.trim() ? { api_key: apiKey.trim() } : {}),
          temperature: settings.temperature,
          max_output_tokens: settings.max_output_tokens,
          timeout_seconds: settings.timeout_seconds,
          memory_passages: settings.memory_passages,
          example_count: settings.example_count,
          echo_memory: settings.echo_memory,
          recent_turns: settings.recent_turns,
          proactive_messages: settings.proactive_messages,
        },
        "PUT",
      );
      setSettings(updated);
      setApiKey("");
      preparation.refresh();
      setSavedNotice("Model and memory settings saved.");
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="page-scroll">
      <section className="settings-page animate-rise" aria-label="Settings">
        <header className="setup-header">
          <div>
            <h1>Settings</h1>
            <p className="muted">
              Manage your profile name, active chat, Echo’s memory, and AI
              model.
            </p>
          </div>
          <button
            type="button"
            className="secondary"
            disabled={busy}
            onClick={onClose}
          >
            Back to chat
          </button>
        </header>

        {error && (
          <div className="notice error" role="alert">
            {error}
          </div>
        )}
        {savedNotice && (
          <div className="notice" role="status">
            {savedNotice}
          </div>
        )}

        {loading ? (
          <p className="empty">Loading settings…</p>
        ) : (
          <div className="settings-stack">
            <section className="settings-card">
              <h2>Profile</h2>
              <p className="muted">
                This is the display name shown at the top of your chat.
              </p>
              <form className="profile-rename" onSubmit={renameProfile}>
                <label className="field-label">
                  Profile name
                  <input
                    value={profileName}
                    maxLength={100}
                    disabled={busy}
                    onChange={(e) => setProfileName(e.target.value)}
                  />
                </label>
                <button
                  className="primary"
                  disabled={
                    busy ||
                    !profileName.trim() ||
                    profileName.trim() === profile.name
                  }
                >
                  Rename
                </button>
              </form>

              <div className="danger-zone">
                {confirmDelete ? (
                  <div className="inline-actions">
                    <button
                      type="button"
                      className="danger"
                      disabled={busy}
                      onClick={removeProfile}
                    >
                      Confirm delete profile
                    </button>
                    <button
                      type="button"
                      className="secondary"
                      disabled={busy}
                      onClick={() => setConfirmDelete(false)}
                    >
                      Keep profile
                    </button>
                  </div>
                ) : (
                  <button
                    type="button"
                    className="secondary danger-outline"
                    disabled={busy}
                    onClick={() => setConfirmDelete(true)}
                  >
                    Delete profile
                  </button>
                )}
              </div>
            </section>

            <section className="settings-card">
              <div className="settings-card-head">
                <div>
                  <h2>Chat &amp; Person</h2>
                  <p className="muted">
                    Change the uploaded transcript or switch which participant’s
                    writing style Echo uses.
                  </p>
                </div>
                <div className="inline-actions">
                  <button
                    type="button"
                    className="secondary"
                    disabled={busy}
                    onClick={onOpenUpload}
                  >
                    Upload new chat
                  </button>
                  {!!conversations.length && (
                    <button
                      type="button"
                      className="secondary"
                      aria-expanded={historyOpen}
                      disabled={busy}
                      onClick={() => setHistoryOpen(!historyOpen)}
                    >
                      {historyOpen ? "Hide history" : "Chat history"}
                    </button>
                  )}
                  {!!conversations.length && (
                    <button
                      type="button"
                      className="secondary"
                      disabled={busy}
                      onClick={() => {
                        preparation.refresh(true);
                        setSavedNotice("Rebuilding chat memory index…");
                      }}
                    >
                      Re-index chat
                    </button>
                  )}
                </div>
              </div>

              {historyOpen && (
                <div className="settings-history">
                  <History base={base} />
                </div>
              )}

              {conversations.length ? (
                <form className="settings-grid" onSubmit={saveChatChoice}>
                  <label className="field-label">
                    Active transcript
                    <select
                      value={conversationId}
                      disabled={busy}
                      onChange={(e) => setConversationId(e.target.value)}
                    >
                      {conversations.map((conv) => (
                        <option key={conv.id} value={conv.id}>
                          {conv.title} ({conv.message_count} messages)
                        </option>
                      ))}
                    </select>
                  </label>

                  <label className="field-label">
                    Voice in transcript (person to simulate)
                    <select
                      value={targetSpeaker}
                      disabled={busy || speakers.length < 2}
                      onChange={(e) => {
                        setTargetSpeaker(e.target.value);
                        setUserSpeaker("");
                      }}
                    >
                      {speakers.map((row) => (
                        <option key={row.name} value={row.name}>
                          {row.name} ({row.message_count} messages)
                        </option>
                      ))}
                    </select>
                  </label>

                  {otherSpeakers.length > 1 && (
                    <label className="field-label">
                      Your name in the transcript
                      <select
                        value={userSpeaker}
                        disabled={busy}
                        onChange={(e) => setUserSpeaker(e.target.value)}
                      >
                        <option value="">Choose your name</option>
                        {otherSpeakers.map((row) => (
                          <option key={row.name} value={row.name}>
                            {row.name}
                          </option>
                        ))}
                      </select>
                    </label>
                  )}

                  <div className="settings-actions">
                    <button
                      className="primary"
                      disabled={
                        busy ||
                        !conversationId ||
                        !targetSpeaker ||
                        !resolvedUser
                      }
                    >
                      Apply chat &amp; person
                    </button>
                  </div>
                </form>
              ) : (
                <p className="muted">
                  No chat uploaded for this profile yet. Click “Upload new chat”
                  to import one.
                </p>
              )}
            </section>

            {settings && (
              <form className="settings-stack" onSubmit={saveModelAndContext}>
                <section className="settings-card">
                  <h2>Context &amp; Memory</h2>
                  <p className="muted">
                    Control how Echo blends your uploaded chat transcript with
                    what you talk about in new chats.
                  </p>

                  <label className="toggle-row">
                    <div>
                      <strong>Initiate &amp; follow up on their own</strong>
                      <span className="muted">
                        Start new conversations first and send an occasional
                        natural follow-up when a chat goes quiet.
                      </span>
                    </div>
                    <span className="switch">
                      <input
                        type="checkbox"
                        role="switch"
                        checked={settings.proactive_messages}
                        disabled={busy}
                        onChange={(e) =>
                          setSettings({
                            ...settings,
                            proactive_messages: e.target.checked,
                          })
                        }
                      />
                      <span className="switch-track" aria-hidden="true" />
                    </span>
                  </label>

                  <label className="toggle-row">
                    <div>
                      <strong>Remember ongoing Echo chats</strong>
                      <span className="muted">
                        Carry recent and matching exchanges from earlier Echo
                        sessions into new chats.
                      </span>
                    </div>
                    <span className="switch">
                      <input
                        type="checkbox"
                        role="switch"
                        checked={settings.echo_memory}
                        disabled={busy}
                        onChange={(e) =>
                          setSettings({
                            ...settings,
                            echo_memory: e.target.checked,
                          })
                        }
                      />
                      <span className="switch-track" aria-hidden="true" />
                    </span>
                  </label>

                  <div className="settings-grid two-col">
                    <label className="field-label">
                      <span>
                        Transcript memory passages:{" "}
                        <strong>{settings.memory_passages}</strong>
                      </span>
                      <input
                        type="range"
                        min={1}
                        max={12}
                        value={settings.memory_passages}
                        disabled={busy}
                        onChange={(e) =>
                          setSettings({
                            ...settings,
                            memory_passages: Number(e.target.value),
                          })
                        }
                      />
                    </label>

                    <label className="field-label">
                      <span>
                        Voice &amp; style examples:{" "}
                        <strong>{settings.example_count}</strong>
                      </span>
                      <input
                        type="range"
                        min={3}
                        max={25}
                        value={settings.example_count}
                        disabled={busy}
                        onChange={(e) =>
                          setSettings({
                            ...settings,
                            example_count: Number(e.target.value),
                          })
                        }
                      />
                    </label>

                    <label className="field-label">
                      <span>
                        Recent Echo turns remembered:{" "}
                        <strong>{settings.recent_turns}</strong>
                      </span>
                      <input
                        type="range"
                        min={2}
                        max={40}
                        step={2}
                        value={settings.recent_turns}
                        disabled={busy || !settings.echo_memory}
                        onChange={(e) =>
                          setSettings({
                            ...settings,
                            recent_turns: Number(e.target.value),
                          })
                        }
                      />
                    </label>
                  </div>
                </section>

                <section className="settings-card">
                  <h2>AI Model</h2>
                  <p className="muted">
                    Paste your OpenAI API key to start right away, or connect
                    any OpenAI-compatible server (such as Ollama, LM Studio, or
                    MLX).
                  </p>

                  <div className="settings-grid two-col">
                    <label className="field-label">
                      Provider
                      <select
                        value={settings.provider}
                        disabled={busy}
                        onChange={(e) => {
                          const nextProvider = e.target
                            .value as AppSettings["provider"];
                          setSettings({
                            ...settings,
                            provider: nextProvider,
                            model:
                              nextProvider === "openai" &&
                              !settings.model.trim()
                                ? "gpt-4.1-mini"
                                : settings.model,
                          });
                        }}
                      >
                        <option value="openai">OpenAI API</option>
                        <option value="openai_compatible">
                          Local / OpenAI-compatible server
                        </option>
                      </select>
                    </label>

                    <label className="field-label">
                      Model name
                      <input
                        value={settings.model}
                        placeholder="e.g. gpt-4.1-mini"
                        disabled={busy}
                        onChange={(e) =>
                          setSettings({ ...settings, model: e.target.value })
                        }
                      />
                    </label>

                    {settings.provider === "openai_compatible" && (
                      <label className="field-label">
                        Server base URL
                        <input
                          value={settings.base_url}
                          placeholder="http://127.0.0.1:8080/v1"
                          disabled={busy}
                          onChange={(e) =>
                            setSettings({
                              ...settings,
                              base_url: e.target.value,
                            })
                          }
                        />
                      </label>
                    )}

                    <label className="field-label">
                      API key{" "}
                      {settings.api_key_set
                        ? "(saved)"
                        : settings.provider === "openai"
                          ? "(required)"
                          : "(optional)"}
                      <input
                        type="password"
                        autoComplete="off"
                        value={apiKey}
                        placeholder={
                          settings.api_key_set
                            ? "Leave blank to keep saved key"
                            : "sk-…"
                        }
                        disabled={busy}
                        onChange={(e) => setApiKey(e.target.value)}
                      />
                    </label>

                    <label className="field-label">
                      <span>
                        Temperature:{" "}
                        <strong>{settings.temperature.toFixed(2)}</strong>
                      </span>
                      <input
                        type="range"
                        min={0}
                        max={1.5}
                        step={0.05}
                        value={settings.temperature}
                        disabled={busy}
                        onChange={(e) =>
                          setSettings({
                            ...settings,
                            temperature: Number(e.target.value),
                          })
                        }
                      />
                    </label>

                    <label className="field-label">
                      Max reply tokens
                      <input
                        type="number"
                        min={256}
                        max={4096}
                        step={64}
                        value={settings.max_output_tokens}
                        disabled={busy}
                        onChange={(e) =>
                          setSettings({
                            ...settings,
                            max_output_tokens: Number(e.target.value),
                          })
                        }
                      />
                    </label>

                    <label className="field-label">
                      Timeout (seconds)
                      <input
                        type="number"
                        min={5}
                        max={180}
                        value={settings.timeout_seconds}
                        disabled={busy}
                        onChange={(e) =>
                          setSettings({
                            ...settings,
                            timeout_seconds: Number(e.target.value),
                          })
                        }
                      />
                    </label>
                  </div>

                  <div className="settings-actions">
                    <button className="primary" disabled={busy}>
                      Save settings
                    </button>
                  </div>
                </section>
              </form>
            )}

            {onThemeChange && (
              <section className="settings-card">
                <h2>Appearance</h2>
                <p className="muted">
                  Choose between warm archival parchment for daytime and ambient
                  dusk for late-night conversations.
                </p>
                <div
                  className="theme-choices"
                  role="radiogroup"
                  aria-label="Theme"
                >
                  <button
                    type="button"
                    className={
                      theme === "day" ? "theme-choice active" : "theme-choice"
                    }
                    onClick={() => onThemeChange("day")}
                  >
                    <span className="swatch swatch-day" aria-hidden="true" />
                    <div>
                      <strong>Soft Sage</strong>
                      <span>Neutral light green canvas</span>
                    </div>
                  </button>
                  <button
                    type="button"
                    className={
                      theme === "night" ? "theme-choice active" : "theme-choice"
                    }
                    onClick={() => onThemeChange("night")}
                  >
                    <span className="swatch swatch-night" aria-hidden="true" />
                    <div>
                      <strong>Quiet Pine</strong>
                      <span>Soothing dark sage night mode</span>
                    </div>
                  </button>
                </div>
              </section>
            )}
          </div>
        )}
      </section>
    </div>
  );
}

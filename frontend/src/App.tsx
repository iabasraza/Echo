import { useEffect, useState } from "react";
import { api, ApiError, errorText, setAccessToken } from "./api";
import type { Profile } from "./api";
import ChatSetup from "./ChatSetup";
import logo from "./logo.webp";
import ProfileFooter from "./ProfileFooter";
import { applyTheme, getInitialTheme } from "./theme";
import type { ThemeMode } from "./theme";
import Workspace, { ThemeToggleButton } from "./Workspace";

export default function App() {
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [selected, setSelected] = useState("");
  // A profile made just now goes straight to uploading its chat.
  const [fresh, setFresh] = useState("");
  const [creatingOnEmpty, setCreatingOnEmpty] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [locked, setLocked] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [theme, setTheme] = useState<ThemeMode>(getInitialTheme);

  function changeTheme(next: ThemeMode) {
    setTheme(next);
    applyTheme(next);
  }

  useEffect(() => {
    const controller = new AbortController();
    api<Profile[]>("/profiles", undefined, "GET", controller.signal)
      .then((rows) => {
        setLocked(false);
        setProfiles(rows);
        const previous = localStorage.getItem("echo.profile");
        setSelected(
          rows.find((row) => row.id === previous)?.id ?? rows[0]?.id ?? "",
        );
      })
      .catch((e) => {
        if (!controller.signal.aborted) {
          setLocked(e instanceof ApiError && e.status === 401);
          setError(errorText(e));
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [attempt]);

  async function createProfile(profileName: string) {
    setBusy(true);
    setError("");
    try {
      const profile = await api<Profile>("/profiles", { name: profileName });
      setProfiles((rows) => [...rows, profile]);
      setFresh(profile.id);
      setCreatingOnEmpty(false);
      choose(profile.id);
    } catch (e) {
      setError(errorText(e));
      throw e;
    } finally {
      setBusy(false);
    }
  }

  function choose(id: string) {
    setSelected(id);
    if (id) localStorage.setItem("echo.profile", id);
    else localStorage.removeItem("echo.profile");
  }

  function handleProfileRenamed(updated: Profile) {
    setProfiles((rows) =>
      rows.map((row) => (row.id === updated.id ? updated : row)),
    );
  }

  function handleProfileDeleted(deletedId: string) {
    const remaining = profiles.filter((row) => row.id !== deletedId);
    setProfiles(remaining);
    choose(remaining[0]?.id ?? "");
  }

  if (locked)
    return (
      <main className="unlock-screen">
        <form
          className="unlock-card"
          onSubmit={(event) => {
            event.preventDefault();
            setAccessToken(
              String(new FormData(event.currentTarget).get("token") ?? ""),
            );
            event.currentTarget.reset();
            setLoading(true);
            setAttempt((value) => value + 1);
          }}
        >
          <h1>Unlock Echo</h1>
          <label>
            API token <input name="token" type="password" required autoFocus />
          </label>
          <button className="primary" disabled={loading}>
            Unlock
          </button>
          <p role="alert">{error}</p>
        </form>
      </main>
    );

  const activeProfile = profiles.find((p) => p.id === selected);

  if (!loading && activeProfile) {
    return (
      <Workspace
        key={activeProfile.id}
        profile={activeProfile}
        profiles={profiles}
        startInSetup={activeProfile.id === fresh}
        globalError={error}
        busy={busy}
        theme={theme}
        onThemeChange={changeTheme}
        onSelectProfile={choose}
        onCreateProfile={createProfile}
        onProfileRenamed={handleProfileRenamed}
        onProfileDeleted={handleProfileDeleted}
      />
    );
  }

  return (
    <div className="app">
      <aside className="rail">
        <div className="rail-top">
          <a className="brand" href="/" aria-label="Echo home">
            <img src={logo} alt="" width="640" height="206" />
          </a>
        </div>
        <div className="rail-chats" />
        {!loading && (
          <ProfileFooter
            profiles={profiles}
            selected={selected}
            busy={busy}
            newProfileOpen={creatingOnEmpty}
            onSelect={choose}
            onNewProfile={() => setCreatingOnEmpty(true)}
          />
        )}
      </aside>
      <main>
        <header className="utility-bar">
          <div />
          <ThemeToggleButton
            theme={theme}
            onToggle={() => changeTheme(theme === "day" ? "night" : "day")}
          />
        </header>
        {error && (
          <div className="notice error" role="alert">
            {error}{" "}
            <button onClick={() => window.location.reload()}>Reload</button>
          </div>
        )}
        {loading ? (
          <p className="empty" role="status">
            Opening your workspace…
          </p>
        ) : creatingOnEmpty ? (
          <ChatSetup
            includeProfileStep={true}
            creatingProfile={true}
            canClose={true}
            busy={busy}
            onBusy={setBusy}
            onCreateProfile={createProfile}
            onClose={() => setCreatingOnEmpty(false)}
            onStart={() => setCreatingOnEmpty(false)}
          />
        ) : (
          <div className="page-scroll">
            <div className="welcome">
              <p className="eyebrow">A PLACE FOR YOUR CONVERSATIONS</p>
              <h1>
                Keep the context.
                <br />
                Continue the conversation.
              </h1>
              <p>
                Create a profile, upload a chat, and choose who you want to talk
                to. Echo replies the way they write and remembers what you say
                to each other.
              </p>
              <button
                type="button"
                className="primary"
                onClick={() => setCreatingOnEmpty(true)}
              >
                Create a profile
              </button>
              <div className="steps">
                <span>01 · Create a profile</span>
                <span>02 · Upload a chat</span>
                <span>03 · Start talking</span>
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}

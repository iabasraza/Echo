import type { Profile } from "./api";

export default function ProfileFooter({
  profiles,
  selected,
  busy,
  newProfileOpen,
  settingsOpen,
  onSelect,
  onNewProfile,
  onToggleSettings,
}: {
  profiles: Profile[];
  selected: string;
  busy: boolean;
  newProfileOpen?: boolean;
  settingsOpen?: boolean;
  onSelect: (id: string) => void;
  onNewProfile: () => void;
  onToggleSettings?: () => void;
}) {
  const current = profiles.find((p) => p.id === selected);
  const initial =
    Array.from(current?.name.trim() ?? "E")[0]?.toUpperCase() ?? "E";

  return (
    <div className="rail-footer">
      <div className="profile-row">
        <span className="profile-avatar" aria-hidden="true">
          {initial}
        </span>
        <div className="profile-picker">
          <label className="rail-label" htmlFor="profile">
            Your Profile
          </label>
          <select
            id="profile"
            value={selected}
            disabled={busy || !profiles.length}
            onChange={(e) => onSelect(e.target.value)}
          >
            {!profiles.length && <option value="">No profiles yet</option>}
            {profiles.map((profile) => (
              <option key={profile.id} value={profile.id}>
                {profile.name}
              </option>
            ))}
          </select>
        </div>
        <div className="rail-footer-actions">
          <button
            type="button"
            className={
              newProfileOpen ? "rail-icon-btn active" : "rail-icon-btn"
            }
            disabled={busy}
            aria-label="New profile"
            title="New profile"
            onClick={onNewProfile}
          >
            <svg
              viewBox="0 0 24 24"
              width="16"
              height="16"
              fill="none"
              stroke="currentColor"
              strokeWidth="2.2"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <path d="M12 5v14M5 12h14" />
            </svg>
          </button>
          {onToggleSettings && (
            <button
              type="button"
              className={
                settingsOpen ? "rail-icon-btn active" : "rail-icon-btn"
              }
              disabled={busy}
              aria-label="Settings"
              title="Settings"
              onClick={onToggleSettings}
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
                <circle cx="12" cy="12" r="3" />
                <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.77 1.02 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1Z" />
              </svg>
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

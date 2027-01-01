import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { api, errorText } from "./api";
import type { Conversation } from "./api";

interface Speaker {
  name: string;
  message_count: number;
}

export default function PeoplePanel({
  base,
  conversation,
  onBusy,
  onSaved,
}: {
  base: string;
  conversation: Conversation;
  onBusy: (busy: boolean) => void;
  onSaved: () => void;
}) {
  const [speakers, setSpeakers] = useState<Speaker[]>();
  const [target, setTarget] = useState("");
  const [user, setUser] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    api<Speaker[]>(
      `${base}/conversations/${conversation.id}/speakers`,
      undefined,
      "GET",
      controller.signal,
    )
      .then(setSpeakers)
      .catch((e) => {
        if (!controller.signal.aborted) setError(errorText(e));
      });
    return () => controller.abort();
  }, [base, conversation.id]);

  const others = speakers?.filter((row) => row.name !== target) ?? [];
  // With two people in the chat, choosing one settles both.
  const me = others.length === 1 ? others[0].name : user;

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    onBusy(true);
    setError("");
    try {
      await api(
        `${base}/people`,
        {
          conversation_id: conversation.id,
          user_speaker: me,
          target_speaker: target,
        },
        "PUT",
      );
      onSaved();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
      onBusy(false);
    }
  }

  return (
    <form className="setup-section" onSubmit={save}>
      <div className="setup-intro">
        <h2>Who do you want to talk to?</h2>
        <p className="muted">
          Echo replies the way they text and remembers your shared history in{" "}
          <strong>{conversation.title}</strong>.
        </p>
      </div>

      {error && (
        <div className="notice error" role="alert">
          {error}
        </div>
      )}
      {speakers && speakers.length < 2 && (
        <div className="notice error" role="alert">
          This chat needs messages from at least two people.
        </div>
      )}

      <div className="people" role="radiogroup" aria-label="Talk to">
        {speakers?.map((row) => (
          <label key={row.name}>
            <input
              type="radio"
              name="target"
              checked={target === row.name}
              disabled={busy}
              onChange={() => {
                setTarget(row.name);
                setUser("");
              }}
            />
            <span className="avatar-chip" aria-hidden="true">
              {Array.from(row.name.trim())[0]?.toUpperCase() ?? "?"}
            </span>
            <bdi>{row.name}</bdi>
            <span className="count-pill">{row.message_count} messages</span>
          </label>
        ))}
      </div>

      {target && others.length > 1 && (
        <label className="field-label">
          Which one is you?
          <select
            value={user}
            disabled={busy}
            onChange={(e) => setUser(e.target.value)}
          >
            <option value="">Choose your name</option>
            {others.map((row) => (
              <option key={row.name}>{row.name}</option>
            ))}
          </select>
        </label>
      )}

      <button className="primary full-btn" disabled={busy || !target || !me}>
        Start chatting
      </button>
    </form>
  );
}

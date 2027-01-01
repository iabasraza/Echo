import { useEffect, useState } from "react";
import type { DragEvent } from "react";
import { api, errorText } from "./api";
import type { Conversation } from "./api";

export default function ImportPanel({
  base,
  onSelect,
  onBusy,
}: {
  base: string;
  onSelect: (conversation: Conversation) => void;
  onBusy: (busy: boolean) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    api<Conversation[]>(
      base + "/conversations",
      undefined,
      "GET",
      controller.signal,
    )
      .then((rows) => {
        if (!controller.signal.aborted) setConversations(rows);
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(errorText(e));
      });
    return () => controller.abort();
  }, [base, attempt]);

  // Echo works out the format and dates itself, so choosing the file is enough.
  async function upload(file: File) {
    setBusy(true);
    onBusy(true);
    setError("");
    try {
      if (file.size > 8_000_000)
        throw new Error("Choose a chat file under 8 MB.");
      const transcript = await file.text();
      if (transcript.length > 2_000_000)
        throw new Error("This chat is too long. Split it into smaller files.");
      const imported = await api<Conversation>(`${base}/imports`, {
        title: file.name.replace(/\.txt$/i, "").slice(0, 200) || "Chat",
        transcript,
      });
      onSelect(imported);
    } catch (e) {
      setError(errorText(e));
      setAttempt((n) => n + 1);
    } finally {
      onBusy(false);
      setBusy(false);
    }
  }

  function handleDrop(event: DragEvent<HTMLLabelElement>) {
    event.preventDefault();
    setDragging(false);
    if (busy) return;
    const file = event.dataTransfer.files?.[0];
    if (file) void upload(file);
  }

  return (
    <div className="setup-section animate-rise">
      <div className="setup-intro">
        <h2>Upload a chat</h2>
        <p className="muted">
          Choose or drop a WhatsApp export (.txt) or a text file with lines like
          “Sara: hello”. Everything stays private on this computer.
        </p>
      </div>

      {error && (
        <div
          className="notice error"
          role="alert"
          ref={(element) => {
            element?.scrollIntoView?.({ block: "nearest" });
          }}
        >
          {error}
        </div>
      )}

      <label
        className={dragging ? "upload-drop dragging" : "upload-drop"}
        onDragOver={(e) => {
          e.preventDefault();
          if (!busy) setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
      >
        <input
          type="file"
          accept=".txt,text/plain"
          aria-label="Chat file"
          disabled={busy}
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = "";
            if (file) void upload(file);
          }}
        />
        <span
          className={busy ? "upload-icon pulsing" : "upload-icon"}
          aria-hidden="true"
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor">
            <path
              d="M12 16V4m0 0-4 4m4-4 4 4M4 17v2a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-2"
              strokeWidth="1.8"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        </span>
        <strong>{busy ? "Reading your chat…" : "Choose chat file"}</strong>
        <span className="upload-hint">
          Drop a .txt transcript here or click to browse · automatic date &amp;
          speaker detection
        </span>
      </label>

      {!!conversations.length && (
        <div className="saved-section">
          <h3>Or use a chat you uploaded before</h3>
          <div className="existing-imports">
            {conversations.map((row) => (
              <button
                type="button"
                key={row.id}
                disabled={busy}
                onClick={() => onSelect(row)}
              >
                <strong>{row.title}</strong>
                <span>{row.message_count} messages ›</span>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

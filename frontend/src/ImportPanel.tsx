import { useEffect, useState } from "react";
import type { FormEvent } from "react";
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
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [dateOrder, setDateOrder] = useState("day-first");
  const [format, setFormat] = useState("whatsapp");
  const [speakers, setSpeakers] = useState("");
  const [busy, setBusy] = useState(false);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [error, setError] = useState("");
  const [listError, setListError] = useState("");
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
        if (!controller.signal.aborted) {
          setListError("");
          setConversations(rows);
        }
      })
      .catch((e) => {
        if (!controller.signal.aborted) setListError(errorText(e));
      });
    return () => controller.abort();
  }, [base, attempt]);

  async function importFile(event: FormEvent) {
    event.preventDefault();
    if (!file || busy) return;
    setBusy(true);
    onBusy(true);
    setError("");
    try {
      // Avoid reading very large files into browser memory before server validation.
      if (file.size > 8_000_000)
        throw new Error(
          "Choose a text export under 8 MB (up to 2,000,000 characters).",
        );
      const transcript = await file.text();
      if (transcript.length > 2_000_000)
        throw new Error(
          "The export exceeds 2,000,000 characters. Split it into smaller exports.",
        );
      const imported = await api<Conversation>(`${base}/imports`, {
        title: title.trim(),
        ...(format === "whatsapp"
          ? { date_order: dateOrder }
          : {
              transcript_format: "speaker-labelled",
              speakers: speakers
                .split(/\r?\n/)
                .map((label) => label.trim())
                .filter(Boolean),
            }),
        transcript,
      });
      onSelect(imported);
    } catch (e) {
      setError(errorText(e));
      // A lost response can mean the import already committed.
      setAttempt((n) => n + 1);
    } finally {
      onBusy(false);
      setBusy(false);
    }
  }
  return (
    <>
      <h2>Choose a conversation</h2>
      {listError && (
        <div className="notice error">
          {listError}{" "}
          <button
            className="secondary"
            onClick={() => {
              setListError("");
              setAttempt((n) => n + 1);
            }}
          >
            Retry list
          </button>
        </div>
      )}
      {!!conversations.length && (
        <div className="existing-imports">
          <h3>Continue with a saved import</h3>
          {conversations.map((row) => (
            <button key={row.id} disabled={busy} onClick={() => onSelect(row)}>
              <strong>{row.title}</strong>
              <span>{row.message_count} messages ›</span>
            </button>
          ))}
        </div>
      )}
      {!!conversations.length && <h3>Or import a new transcript</h3>}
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
      <p className="muted">
        Choose a WhatsApp export or an undated transcript with standalone
        participant labels. Echo keeps your import locally. Preparing history
        may download a local model (about 79 MB) the first time.
      </p>
      <form className="stack" onSubmit={importFile}>
        <label>
          Transcript format
          <select
            value={format}
            disabled={busy}
            onChange={(e) => setFormat(e.target.value)}
          >
            <option value="whatsapp">WhatsApp export (dated)</option>
            <option value="speaker-labelled">
              Speaker-labelled text (undated)
            </option>
          </select>
        </label>
        <label>
          Transcript title
          <input
            required
            maxLength={200}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            disabled={busy}
          />
        </label>
        <label>
          Transcript text file
          <input
            required
            type="file"
            accept=".txt,text/plain"
            disabled={busy}
            onChange={(e) => {
              const selected = e.target.files?.[0] ?? null;
              setFile(selected);
              if (!title && selected)
                setTitle(selected.name.replace(/\.txt$/i, "").slice(0, 200));
            }}
          />
        </label>
        {format === "whatsapp" ? (
          <label>
            Date order
            <select
              value={dateOrder}
              onChange={(e) => setDateOrder(e.target.value)}
              disabled={busy}
            >
              <option value="day-first">Day first · 14/10/2026</option>
              <option value="month-first">Month first · 10/14/2026</option>
            </select>
          </label>
        ) : (
          <>
            <label>
              Participant labels (one per line, without colons)
              <textarea
                required
                value={speakers}
                disabled={busy}
                onChange={(e) => setSpeakers(e.target.value)}
              />
            </label>
            <p className="muted small">
              A line containing “Sara:” starts Sara’s message. Enter every exact
              participant label above. Only those standalone labels split
              messages. Other lines remain message text. A matching label inside
              a message is inherently ambiguous.
            </p>
          </>
        )}
        <button
          className="primary"
          disabled={
            busy ||
            !file ||
            !title.trim() ||
            (format !== "whatsapp" && !speakers.trim())
          }
        >
          {busy ? "Working…" : "Import transcript"}
        </button>
      </form>
    </>
  );
}

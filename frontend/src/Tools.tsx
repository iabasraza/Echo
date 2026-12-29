import { useEffect, useState } from "react";
import { api, allPages, errorText } from "./api";
import type { Memory, Message, Page } from "./api";

export default function Tools({
  tab,
  base,
  onForget,
  onBusy,
  chatBusy,
}: {
  tab: "history" | "memory";
  base: string;
  onForget: () => Promise<void>;
  onBusy: (busy: boolean) => void;
  chatBusy: boolean;
}) {
  const [deleting, setDeleting] = useState<string | null>(null);
  const [memories, setMemories] = useState<Memory[]>([]);
  const [messages, setMessages] = useState<Message[]>([]);
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [total, setTotal] = useState(0);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    const task =
      tab === "memory"
        ? allPages<Memory>(`${base}/live-memories`, controller.signal).then(
            setMemories,
          )
        : api<Page<Message>>(
            `${base}/messages?limit=30&offset=${offset}${search ? `&q=${encodeURIComponent(search)}` : ""}`,
            undefined,
            "GET",
            controller.signal,
          ).then((page) => {
            setMessages(page.items);
            setTotal(page.total);
          });
    task
      .catch((e) => {
        if (!controller.signal.aborted) setError(errorText(e));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [tab, base, search, offset]);
  async function mutate(task: () => Promise<void>) {
    setBusy(true);
    onBusy(true);
    setError("");
    try {
      await task();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
      onBusy(false);
    }
  }
  return (
    <>
      <p className="eyebrow">
        {tab === "memory" ? "EXPLICITLY REMEMBERED" : "ORIGINAL CONVERSATIONS"}
      </p>
      <h2>{tab === "memory" ? "Live memory" : "Browse the transcript"}</h2>
      {error && (
        <div className="notice error" role="alert">
          {error}
        </div>
      )}
      {loading && <p role="status">Loading…</p>}
      {tab === "memory" ? (
        <>
          <p className="muted">
            Echo can recall active statements in any chat in this profile.
            Retracting or deleting an active memory clears temporary chat and
            resets recent context. Saved messages and quotes remain visible. You
            can restore a retracted memory.
          </p>
          {!loading && !memories.length && (
            <div className="empty-card">
              No saved memories yet.
              <br />
              Use “Remember for future chats” in chat.
            </div>
          )}
          {memories.map((memory) => (
            <article
              className={`memory-card ${memory.active ? "" : "retracted"}`}
              key={memory.id}
            >
              <span className="badge">
                {memory.active ? "Active · live" : "Retracted"}
              </span>
              <p>{memory.content}</p>
              <button
                className="source-link"
                disabled={busy || chatBusy}
                onClick={() =>
                  mutate(async () => {
                    setDeleting(null);
                    const updated = await api<Memory>(
                      `${base}/live-memories/${memory.id}`,
                      { active: !memory.active },
                      "PATCH",
                    );
                    setMemories((rows) =>
                      rows.map((row) =>
                        row.id === updated.id ? updated : row,
                      ),
                    );
                    if (!updated.active) await onForget();
                  })
                }
              >
                {memory.active ? "Retract memory" : "Restore memory"}
              </button>
              {deleting === memory.id ? (
                <div>
                  <p>Permanently delete this memory?</p>
                  <button
                    className="secondary"
                    disabled={busy || chatBusy}
                    onClick={() =>
                      mutate(async () => {
                        await api(
                          `${base}/live-memories/${memory.id}`,
                          undefined,
                          "DELETE",
                        );
                        setMemories((rows) =>
                          rows.filter((row) => row.id !== memory.id),
                        );
                        setDeleting(null);
                        if (memory.active) await onForget();
                      })
                    }
                  >
                    Confirm deletion
                  </button>
                  <button
                    className="source-link"
                    disabled={busy}
                    onClick={() => setDeleting(null)}
                  >
                    Cancel
                  </button>
                </div>
              ) : (
                <button
                  className="source-link"
                  disabled={busy || chatBusy}
                  onClick={() => setDeleting(memory.id)}
                >
                  Delete memory
                </button>
              )}
            </article>
          ))}
        </>
      ) : (
        <>
          <form
            className="search-form"
            onSubmit={(event) => {
              event.preventDefault();
              setOffset(0);
              setSearch(query.trim());
            }}
          >
            <label className="sr-only" htmlFor="search">
              Search transcript
            </label>
            <input
              id="search"
              placeholder="Search original words…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            <button className="secondary" disabled={loading}>
              Search
            </button>
          </form>
          <p className="muted small">
            {total} matching messages · keyword search
          </p>
          {messages.map((row) => (
            <article className="transcript-message" key={row.id}>
              <div className="message-heading">
                <strong>{row.speaker ?? "System notice"}</strong>
                <time>
                  {row.timestamp
                    ? new Date(row.timestamp).toLocaleDateString()
                    : "Date unknown"}
                </time>
              </div>
              <p>{row.text}</p>
              <span className="muted small">
                Source lines {row.source_line_start}–{row.source_line_end}
              </span>
            </article>
          ))}
          {!loading && !messages.length && (
            <div className="empty-card">No messages found.</div>
          )}
          <div className="pagination">
            <button
              className="secondary"
              disabled={loading || offset === 0}
              onClick={() => setOffset(Math.max(0, offset - 30))}
            >
              Previous
            </button>
            <button
              className="secondary"
              disabled={loading || offset + 30 >= total}
              onClick={() => setOffset(offset + 30)}
            >
              Next
            </button>
          </div>
        </>
      )}
    </>
  );
}

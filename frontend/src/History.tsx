import { useEffect, useState } from "react";
import { api, errorText } from "./api";
import type { Message, Page } from "./api";

export default function History({ base }: { base: string }) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    api<Page<Message>>(
      `${base}/messages?limit=30&offset=${offset}${search ? `&q=${encodeURIComponent(search)}` : ""}`,
      undefined,
      "GET",
      controller.signal,
    )
      .then((page) => {
        setMessages(page.items);
        setTotal(page.total);
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(errorText(e));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [base, search, offset]);
  return (
    <>
      <h2>Chat history</h2>
      {error && (
        <div className="notice error" role="alert">
          {error}
        </div>
      )}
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
      <p className="muted small">{total} matching messages · keyword search</p>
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
          <p dir="auto">{row.text}</p>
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
  );
}

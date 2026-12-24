import { Fragment, useEffect, useState } from "react";
import { api, errorText } from "./api";
import type { Page } from "./api";
import type { TimelineEvent } from "./reviewTypes";

const SIZE = 20;

export default function TimelinePanel({ base }: { base: string }) {
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<Page<TimelineEvent> | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    setPage(null);
    setError("");
    api<Page<TimelineEvent>>(
      `${base}/artifacts/timeline?limit=${SIZE}&offset=${offset}`,
      undefined,
      "GET",
      controller.signal,
    )
      .then((next) => {
        if (!controller.signal.aborted) setPage(next);
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(errorText(e));
      });
    return () => controller.abort();
  }, [base, offset]);
  return (
    <>
      <p className="eyebrow">WHEN THINGS CAME UP</p>
      <h2>Event timeline</h2>
      <p className="muted">
        Possible events found by local word rules, ordered by when they were
        mentioned. That is not necessarily when they happen. Confirm, correct or
        reject them under Review.
      </p>
      {error && (
        <div role="alert" className="notice error">
          {error}
        </div>
      )}
      {!page && !error && <p role="status">Loading timeline…</p>}
      {page && (
        <>
          <p className="muted small">{page.total} events</p>
          {!page.items.length && (
            <div className="empty-card">
              No events yet. Import a transcript, then select “Generate
              summaries & references” under Review.
            </div>
          )}
          {page.items.map((item, index) => (
            <Fragment key={item.id}>
              {!item.mentioned_at &&
                (index === 0 || page.items[index - 1].mentioned_at) && (
                  <h3>Date unknown</h3>
                )}
              <article className="memory-card">
                <span className="badge">
                  {item.status === "pending" ? "Unreviewed" : item.status}
                </span>
                {item.mentioned_at && (
                  <p className="muted small">
                    Mentioned on {item.mentioned_at.slice(0, 10)}
                  </p>
                )}
                <p className="turn-content">{item.content}</p>
                <details>
                  <summary>Source message</summary>
                  <p className="muted small">{item.conversation_title}</p>
                  {item.sources.map((source) => (
                    <blockquote key={source.id}>
                      <strong>{source.speaker ?? "System"}</strong>
                      <p>{source.text}</p>
                    </blockquote>
                  ))}
                </details>
              </article>
            </Fragment>
          ))}
          <div className="pagination">
            <button
              className="secondary"
              disabled={!offset}
              onClick={() => setOffset(Math.max(0, offset - SIZE))}
            >
              Earlier events
            </button>
            <button
              className="secondary"
              disabled={offset + SIZE >= page.total}
              onClick={() => setOffset(offset + SIZE)}
            >
              Later events
            </button>
          </div>
        </>
      )}
    </>
  );
}

import { useEffect, useState } from "react";
import { api, errorText } from "./api";

type Status = {
  state: "empty" | "pending" | "running" | "ready" | "failed";
  completed: number;
  total: number;
  model_configured: boolean;
  target_speaker: string | null;
};

export function usePreparation(base: string) {
  const [status, setStatus] = useState<Status>();
  const [error, setError] = useState("");
  const [request, setRequest] = useState({ method: "GET" });

  useEffect(() => {
    const controller = new AbortController();
    let timer: number;
    async function check(method: string) {
      try {
        const result = await api<Status>(
          base + "/preparation",
          method === "POST" ? {} : undefined,
          method,
          controller.signal,
        );
        if (controller.signal.aborted) return;
        setStatus(result);
        if (result.state === "running") {
          timer = window.setTimeout(() => check("GET"), 1000);
        }
      } catch (e) {
        if (!controller.signal.aborted) setError(errorText(e));
      }
    }
    void check(request.method);
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [base, request]);

  function refresh(start = false) {
    setError("");
    if (start)
      setStatus(
        (previous) =>
          previous && { ...previous, state: "running", completed: 0, total: 0 },
      );
    setRequest({ method: start ? "POST" : "GET" });
  }
  return {
    status,
    error,
    refresh,
    cancelling: request.method === "DELETE",
    cancel: () => setRequest({ method: "DELETE" }),
  };
}

export type Preparation = ReturnType<typeof usePreparation>;

export function PreparationNotice({
  preparation,
  showReady = false,
}: {
  preparation: Preparation;
  showReady?: boolean;
}) {
  const { status, error, refresh } = preparation;
  if (error)
    return (
      <div className="prep-note warning">
        <span>Couldn’t check preparation. {error}</span>
        <button className="secondary" onClick={() => refresh()}>
          Check again
        </button>
      </div>
    );
  if (!status || status.state === "empty") return null;
  if (status.state === "ready")
    return showReady ? (
      <p className="prep-note">✓ History ready for chat</p>
    ) : null;
  if (status.state === "running") {
    const percent = status.total
      ? Math.floor((100 * status.completed) / status.total)
      : undefined;
    return (
      <div className="prep-note preparing" role="status">
        <span>
          {percent === 100
            ? "Finishing preparation…"
            : "Preparing your history…"}
        </span>
        <progress aria-label="History preparation" max="100" value={percent} />
        {percent !== undefined && <span>{percent}%</span>}
        {percent !== 100 && (
          <button
            type="button"
            className="secondary"
            onClick={preparation.cancel}
            disabled={preparation.cancelling}
          >
            {preparation.cancelling ? "Cancelling…" : "Cancel preparation"}
          </button>
        )}
      </div>
    );
  }
  const failed = status.state === "failed";
  return (
    <div className={failed ? "prep-note warning" : "prep-note"}>
      <span>
        {failed
          ? "Preparation stopped. Your imports are safe. Check your connection and free disk space, then retry."
          : "Finish preparing your imported history for chat. No need to upload it again."}
      </span>
      <button className="secondary" onClick={() => refresh(true)}>
        {failed ? "Retry preparation" : "Resume preparation"}
      </button>
    </div>
  );
}

export function ModelNotice({ preparation }: { preparation: Preparation }) {
  if (preparation.status?.model_configured !== false) return null;
  return (
    <details className="model-help">
      <summary>AI replies need a model key · How to connect</summary>
      <p>
        Set <code>OPENAI_API_KEY</code> and <code>LLM_MODEL</code> in{" "}
        <code>backend/.env</code> and restart the backend. Keep the key out of
        chat. You can still import, review and search locally.
      </p>
      <button className="secondary" onClick={() => preparation.refresh()}>
        Recheck settings
      </button>
    </details>
  );
}

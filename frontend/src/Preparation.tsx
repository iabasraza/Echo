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
        if (result.state === "pending") {
          // Imported history always needs preparing, so don't make anyone ask.
          void check("POST");
          return;
        }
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
  };
}

export type Preparation = ReturnType<typeof usePreparation>;

export function PreparationNotice({
  preparation,
}: {
  preparation: Preparation;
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
  if (!status || status.state === "empty" || status.state === "ready")
    return null;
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
      </div>
    );
  }
  return (
    <div className="prep-note warning">
      <span>
        Preparation stopped. Your chats are safe. Check your connection and free
        disk space, then retry.
      </span>
      <button className="secondary" onClick={() => refresh(true)}>
        Retry preparation
      </button>
    </div>
  );
}

export function ModelNotice({ preparation }: { preparation: Preparation }) {
  if (preparation.status?.model_configured !== false) return null;
  return (
    <details className="model-help">
      <summary>Replies need an AI model · How to connect</summary>
      <p>
        In <code>backend/.env</code>, set <code>LLM_MODEL</code> with either{" "}
        <code>OPENAI_API_KEY</code>, or <code>LLM_BASE_URL</code> and{" "}
        <code>LLM_PROVIDER=openai_compatible</code> for a model on this
        computer. Then restart the backend.
      </p>
      <button className="secondary" onClick={() => preparation.refresh()}>
        Recheck settings
      </button>
    </details>
  );
}

import { useEffect, useRef, useState } from "react";
import type { Conversation } from "./api";
import ImportPanel from "./ImportPanel";
import PersonaPanel from "./PersonaPanel";
import { ModelNotice, PreparationNotice } from "./Preparation";
import type { Preparation } from "./Preparation";

export default function ChatSetup({
  base,
  preparation,
  busy,
  onBusy,
  onClose,
  onStart,
}: {
  base: string;
  preparation: Preparation;
  busy: boolean;
  onBusy: (busy: boolean) => void;
  onClose: () => void;
  onStart: () => void;
}) {
  const [conversation, setConversation] = useState<Conversation>();
  const [review, setReview] = useState(false);
  const step = !conversation ? 0 : review ? 2 : 1;
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    heading.current?.focus();
  }, [step]);
  return (
    <section className="setup inspector" aria-label="Chat setup">
      <header className="workspace-header">
        <div>
          <p className="eyebrow">AI simulation</p>
          <h1 tabIndex={-1} ref={heading}>
            Set up your chat
          </h1>
        </div>
        <button className="secondary" disabled={busy} onClick={onClose}>
          Back to chat
        </button>
      </header>
      <ol className="setup-steps">
        {["Transcript", "Speakers", "Review", "Chat"].map((name, index) => (
          <li
            key={name}
            aria-current={step === index ? "step" : undefined}
            className={step >= index ? "active" : ""}
          >
            <span>{step > index ? "✓" : index + 1}</span>
            {name}
          </li>
        ))}
      </ol>
      <ModelNotice preparation={preparation} />
      {conversation && (
        <PreparationNotice preparation={preparation} showReady />
      )}
      <div className="setup-card">
        {conversation ? (
          <>
            <button
              className="source-link"
              disabled={busy}
              onClick={() => {
                setReview(false);
                setConversation(undefined);
              }}
            >
              ‹ Choose another transcript
            </button>
            <PersonaPanel
              base={base}
              onBusy={onBusy}
              guided={{
                conversation,
                ready:
                  preparation.status?.state === "ready" && !preparation.error,
                onReview: setReview,
              }}
              onSaved={onStart}
            />
          </>
        ) : (
          <ImportPanel
            base={base}
            onBusy={onBusy}
            onSelect={(row) => {
              setConversation(row);
              preparation.refresh(true);
            }}
          />
        )}
      </div>
    </section>
  );
}

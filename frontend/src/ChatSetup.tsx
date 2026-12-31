import { useEffect, useRef, useState } from "react";
import type { Conversation } from "./api";
import ImportPanel from "./ImportPanel";
import PeoplePanel from "./PeoplePanel";
import { PreparationNotice } from "./Preparation";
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
  const step = conversation ? 1 : 0;
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    heading.current?.focus();
  }, [step]);
  return (
    <section className="setup inspector" aria-label="Chat setup">
      <header className="workspace-header">
        <h1 tabIndex={-1} ref={heading}>
          Set up your chat
        </h1>
        <button className="secondary" disabled={busy} onClick={onClose}>
          Back to chat
        </button>
      </header>
      <ol className="setup-steps">
        {["Upload", "Person", "Chat"].map((name, index) => (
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
      {conversation && <PreparationNotice preparation={preparation} />}
      <div className="setup-card">
        {conversation ? (
          <>
            <button
              className="source-link"
              disabled={busy}
              onClick={() => setConversation(undefined)}
            >
              ‹ Choose another chat
            </button>
            <PeoplePanel
              base={base}
              conversation={conversation}
              onBusy={onBusy}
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

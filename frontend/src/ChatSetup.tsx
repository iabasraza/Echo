import { Fragment, useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { errorText } from "./api";
import type { Conversation } from "./api";
import ImportPanel from "./ImportPanel";
import PeoplePanel from "./PeoplePanel";
import { PreparationNotice } from "./Preparation";
import type { Preparation } from "./Preparation";

const UPLOAD_STEPS = ["Upload", "Person", "Chat"] as const;
const NEW_PROFILE_STEPS = ["Profile", "Upload", "Person", "Chat"] as const;

export default function ChatSetup({
  base,
  preparation,
  includeProfileStep = false,
  creatingProfile = false,
  canClose,
  busy,
  onBusy,
  onCreateProfile,
  onClose,
  onStart,
}: {
  base?: string;
  preparation?: Preparation;
  includeProfileStep?: boolean;
  creatingProfile?: boolean;
  canClose: boolean;
  busy: boolean;
  onBusy: (busy: boolean) => void;
  onCreateProfile?: (name: string) => Promise<void>;
  onClose: () => void;
  onStart: () => void;
}) {
  const [conversation, setConversation] = useState<Conversation>();
  const [profileName, setProfileName] = useState("");
  const [profileError, setProfileError] = useState("");
  const [submittingName, setSubmittingName] = useState(false);

  const steps = includeProfileStep ? NEW_PROFILE_STEPS : UPLOAD_STEPS;
  const step = creatingProfile
    ? 0
    : (includeProfileStep ? 1 : 0) + (conversation ? 1 : 0);

  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    heading.current?.focus();
  }, [step]);

  async function submitProfileName(event: FormEvent) {
    event.preventDefault();
    const trimmed = profileName.trim();
    if (!trimmed || submittingName || !onCreateProfile) return;
    setSubmittingName(true);
    onBusy(true);
    setProfileError("");
    try {
      await onCreateProfile(trimmed);
    } catch (e) {
      setProfileError(errorText(e));
    } finally {
      setSubmittingName(false);
      onBusy(false);
    }
  }

  return (
    <div className="page-scroll">
      <section className="setup inspector" aria-label="Chat setup">
        <header className="setup-header">
          <div>
            <h1 tabIndex={-1} ref={heading}>
              {creatingProfile ? "Create a new profile" : "Set up your chat"}
            </h1>
            <p className="muted">
              {creatingProfile
                ? "Name your profile, then upload a chat and choose who you want to talk to."
                : "Import a conversation and pick who you want to talk to."}
            </p>
          </div>
          {canClose && (
            <button
              type="button"
              className="secondary"
              disabled={busy || submittingName}
              onClick={onClose}
            >
              Back to chat
            </button>
          )}
        </header>

        <ol className="setup-steps" aria-label="Setup progress">
          {steps.map((name, index) => (
            <Fragment key={name}>
              {index > 0 && (
                <li
                  aria-hidden="true"
                  className={
                    step >= index ? "step-connector done" : "step-connector"
                  }
                />
              )}
              <li
                aria-current={step === index ? "step" : undefined}
                className={
                  step === index
                    ? "step-node current"
                    : step > index
                      ? "step-node done"
                      : "step-node"
                }
              >
                <span className="step-badge">
                  {step > index ? "✓" : index + 1}
                </span>
                <span className="step-label">{name}</span>
              </li>
            </Fragment>
          ))}
        </ol>

        {conversation && preparation && (
          <PreparationNotice preparation={preparation} />
        )}

        <div className="setup-card">
          {creatingProfile ? (
            <form className="setup-section" onSubmit={submitProfileName}>
              <div className="setup-intro">
                <h2>Name your profile</h2>
                <p className="muted">
                  Each profile keeps its own uploaded chats, memories, and
                  conversations separate.
                </p>
              </div>
              {profileError && (
                <div className="notice error" role="alert">
                  {profileError}
                </div>
              )}
              <label className="field-label" htmlFor="new-profile-name">
                Profile name
                <input
                  id="new-profile-name"
                  placeholder="e.g. Sara, Family, Best friend"
                  maxLength={100}
                  autoFocus
                  required
                  value={profileName}
                  disabled={busy || submittingName}
                  onChange={(e) => setProfileName(e.target.value)}
                />
              </label>
              <button
                className="primary full-btn"
                disabled={busy || submittingName || !profileName.trim()}
              >
                {submittingName ? "Creating…" : "Continue to upload"}
              </button>
            </form>
          ) : conversation && base ? (
            <>
              <button
                type="button"
                className="source-link back-link"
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
          ) : base && preparation ? (
            <ImportPanel
              base={base}
              onBusy={onBusy}
              onSelect={(row) => {
                setConversation(row);
                preparation.refresh(true);
              }}
            />
          ) : null}
        </div>
      </section>
    </div>
  );
}

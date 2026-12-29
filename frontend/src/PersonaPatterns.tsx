const patterns = {
  greeting: {
    label: "Greeting",
    choices: {
      casual: "Casual hello",
      salaam: "Salaam",
      time_of_day: "Time of day",
    },
  },
  comfort: {
    label: "Comfort",
    choices: {
      empathize: "Acknowledge feelings",
      reassure: "Reassure",
      offer_support: "Offer support",
    },
  },
  disagreement: {
    label: "Disagreement",
    choices: { direct: "Direct", softened: "Softened" },
  },
  language_switching: {
    label: "Language switching",
    choices: {
      mix_scripts: "Mix Urdu and Latin scripts",
      mix_english_roman_urdu: "Mix English and Roman Urdu",
      switch_to_urdu_script: "Answer Latin text in Urdu script",
      switch_to_latin_script: "Answer Urdu script in Latin letters",
    },
  },
  topic_initiation: {
    label: "Starting topics",
    choices: {
      change_subject: "Introduce another subject",
      suggest_activity: "Suggest an activity",
    },
  },
} as const;

type Habit = keyof typeof patterns;
type Cue = "nickname" | "familiarity";
export type Preferences = {
  [K in Habit]?: keyof (typeof patterns)[K]["choices"];
};
export type Approvals = {
  approved_nickname?: string;
  approved_familiarity?: "friendly" | "respectful" | "affectionate";
};
export type Exchange = {
  prompt_id: string;
  reply_id: string;
  prompt: string;
  reply: string;
};
type Finding = { value: string; count: number; example: Exchange };
export type Observations = {
  observations: (Finding & { habit: Habit })[];
  candidates: (Finding & { kind: Cue })[];
};
type Speakers = { user_speaker: string; target_speaker: string };

export function ExchangeExample({
  pair,
  item,
}: {
  pair: Speakers;
  item: Exchange;
}) {
  return (
    <div className="evidence">
      <p dir="auto">
        <strong>{pair.user_speaker}</strong> {item.prompt}
      </p>
      <p dir="auto">
        <strong>{pair.target_speaker}</strong> {item.reply}
      </p>
    </div>
  );
}

export function PatternReview({
  pair,
  preview,
  draft,
  locked,
  onChange,
  compact,
}: {
  compact?: boolean;
  pair: Speakers;
  preview: (Observations & { suggestions: Preferences }) | null;
  draft: Preferences & Approvals;
  locked: boolean;
  onChange: (changes: Preferences & Approvals) => void;
}) {
  const fields = (
    <>
      <h3>Conversation patterns</h3>
      <p className="muted small">
        These are estimates from wording and scripts. Expand a match to see the
        exchange. Echo suggests a pattern after at least two matches and no tie
        for first place.
      </p>
      {(Object.keys(patterns) as Habit[]).map((key) => {
        const { label, choices } = patterns[key];
        const matches = preview?.observations.filter(
          (row) => row.habit === key,
        );
        const names: Record<string, string> = choices;
        const suggested = preview?.suggestions[key];
        return (
          <div className="persona-pattern" key={key}>
            <label>
              {label}
              <select
                value={draft[key] ?? ""}
                disabled={locked}
                onChange={(e) =>
                  onChange({ [key]: e.target.value || undefined })
                }
              >
                <option value="">No preference</option>
                {Object.entries(choices).map(([value, title]) => (
                  <option key={value} value={value}>
                    {title}
                  </option>
                ))}
              </select>
            </label>
            {matches && (
              <p className="muted small">
                {suggested
                  ? "Suggested · " + names[suggested]
                  : matches.length
                    ? "No clear preference"
                    : "No matching replies"}
              </p>
            )}
            {matches?.map((row) => (
              <details key={row.value}>
                <summary>
                  {names[row.value]} · {row.count}{" "}
                  {row.count === 1 ? "match" : "matches"}
                </summary>
                <ExchangeExample pair={pair} item={row.example} />
              </details>
            ))}
          </div>
        );
      })}
      <h3>Personal forms of address</h3>
      <p className="muted small">
        These words can be ambiguous. They don’t establish a relationship. Only
        choices you approve here and save will be shared with the model as
        persona preferences.
      </p>
      {(["nickname", "familiarity"] as const).map((kind) => {
        const key =
          kind === "nickname" ? "approved_nickname" : "approved_familiarity";
        const candidates =
          preview?.candidates.filter((row) => row.kind === kind) ?? [];
        const values = new Set(candidates.map((row) => row.value));
        const current = draft[key];
        if (current) values.add(current);
        if (!values.size) return null;
        return (
          <div className="persona-pattern" key={key}>
            <label>
              {kind === "nickname" ? "Approve nickname" : "Approve tone cue"}
              <select
                disabled={locked}
                value={current ?? ""}
                onChange={(e) =>
                  onChange({ [key]: e.target.value || undefined })
                }
              >
                <option value="">Do not use</option>
                {[...values].map((v) => (
                  <option key={v} value={v}>
                    {v}
                  </option>
                ))}
              </select>
            </label>
            {candidates.map((row) => (
              <details key={row.value}>
                <summary>
                  Possible {kind === "nickname" ? "nickname" : "tone"} ·{" "}
                  {row.value} ({row.count})
                </summary>
                <ExchangeExample pair={pair} item={row.example} />
              </details>
            ))}
          </div>
        );
      })}
      {!preview && (
        <p className="muted small">
          Preview habits to see examples and other possible cues.
        </p>
      )}
      {preview?.candidates.length === 0 && (
        <p className="muted small">No personal cues detected.</p>
      )}
    </>
  );
  if (!compact) return fields;
  const choices = (Object.keys(patterns) as Habit[]).flatMap((key) => {
    const value = draft[key];
    const names: Record<string, string> = patterns[key].choices;
    return value ? [names[value]] : [];
  });
  if (draft.approved_nickname)
    choices.push("Nickname · " + draft.approved_nickname);
  if (draft.approved_familiarity)
    choices.push("Tone · " + draft.approved_familiarity);
  return (
    <details className="pattern-disclosure">
      <summary>
        More patterns and personal cues
        <small>
          {choices.length
            ? choices.join(" · ")
            : "No additional preferences selected"}
        </small>
      </summary>
      <div className="pattern-options">{fields}</div>
    </details>
  );
}

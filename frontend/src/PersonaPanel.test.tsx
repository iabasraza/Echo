import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import PersonaPanel from "./PersonaPanel";

const base = "/profiles/p";
const habits = {
  address: "tum",
  humor: "playful",
  questions: "occasional",
  reply_length: "brief",
};
const source = {
  conversation_id: "c",
  user_speaker: "Ali",
  target_speaker: "Sara",
};
const saved = { ...source, habits, enabled: true, revision: 2 };

afterEach(() => vi.unstubAllGlobals());

function setup(conflict = false, withPatterns = false) {
  const example = {
    prompt_id: "u",
    reply_id: "a",
    prompt: "hello",
    reply: "Hey Chotu, yaar!",
  };
  const writes: unknown[] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    const body = init.body && JSON.parse(String(init.body));
    switch (url.slice(base.length)) {
      case "/conversations":
        return Response.json([{ id: "c", title: "Imported chat" }]);
      case "/persona/speakers?conversation_id=c":
        return Response.json(["Ali", "Sara", "Amna"]);
      case "/persona/preview":
        expect(body).toEqual(source);
        return Response.json({
          reply_count: 3,
          median_words: 4,
          question_count: 1,
          laughter_count: 2,
          informal_count: 1,
          formal_count: 0,
          examples: [
            {
              prompt_id: "p1",
              reply_id: "r1",
              prompt: "hey",
              reply: "tum bhi?",
            },
          ],
          observations: withPatterns
            ? [{ habit: "greeting", value: "casual", count: 2, example }]
            : [],
          candidates: withPatterns
            ? [
                { kind: "nickname", value: "Chotu", count: 1, example },
                { kind: "familiarity", value: "friendly", count: 1, example },
              ]
            : [],
          suggestions: withPatterns
            ? { ...habits, greeting: "casual" }
            : habits,
        });
      case "/persona":
        if (init.method === "GET")
          return Response.json(conflict ? saved : null);
        writes.push(body);
        if (conflict)
          return Response.json({ detail: "Persona changed." }, { status: 409 });
        return Response.json({ ...body, revision: 1 });
      default:
        throw new Error("Unexpected request");
    }
  });
  render(<PersonaPanel base={base} onBusy={vi.fn()} />);
  return { user: userEvent.setup(), writes };
}

test("speaker preview is local to the draft and only reviewed habits are saved", async () => {
  const { user, writes } = setup();
  const me = await screen.findByLabelText("I am");
  await within(me).findByRole("option", { name: "Ali" });
  const target = screen.getByLabelText("Model replies from");
  const preview = screen.getByRole("button", { name: "Preview habits" });
  await user.selectOptions(me, "Ali");
  await user.selectOptions(target, "Ali");
  expect(preview).toBeDisabled();
  await user.selectOptions(target, "Sara");
  await user.click(preview);
  expect(await screen.findByText(/Small sample/)).toBeVisible();
  await user.click(screen.getByText(/Example exchanges/));
  expect(screen.getByText(/tum bhi/)).toBeVisible();
  const enable = screen.getByLabelText("Enable persona for future replies");
  expect(enable).not.toBeChecked();
  await user.selectOptions(screen.getByLabelText("Humor"), "subtle");
  await user.click(enable);
  expect(writes).toHaveLength(0);
  await user.click(
    screen.getByRole("button", { name: "Save reviewed persona" }),
  );
  expect(
    await screen.findByText("Persona enabled for future replies."),
  ).toBeVisible();
  expect(writes).toEqual([
    {
      ...source,
      revision: 0,
      habits: { ...habits, humor: "subtle" },
      enabled: true,
    },
  ]);
  await user.selectOptions(target, "Amna");
  expect(screen.queryByLabelText("Humor")).toBeNull();
  expect(screen.queryByText(/tum bhi/)).toBeNull();
});

test("a stale revision blocks writes until reload", async () => {
  const { user, writes } = setup(true);
  const toggle = await screen.findByLabelText(
    "Enable persona for future replies",
  );
  expect(toggle).toBeChecked();
  await user.click(toggle);
  const save = screen.getByRole("button", { name: "Save reviewed persona" });
  await user.click(save);
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Persona changed.",
  );
  expect(writes).toEqual([{ ...saved, enabled: false }]);
  expect(save).toBeDisabled();
  expect(toggle).not.toBeChecked();
  await user.click(screen.getByRole("button", { name: /Reload persona/ }));
  expect(await screen.findByText(/Enabled · Sara/)).toBeVisible();
  expect(
    screen.getByLabelText("Enable persona for future replies"),
  ).toBeChecked();
});

test("personal cues need independent approval and can be cleared", async () => {
  const { user, writes } = setup(false, true);
  const me = await screen.findByLabelText("I am");
  await within(me).findByRole("option", { name: "Ali" });
  await user.selectOptions(me, "Ali");
  await user.selectOptions(screen.getByLabelText("Model replies from"), "Sara");
  await user.click(screen.getByRole("button", { name: "Preview habits" }));
  expect(await screen.findByLabelText("Greeting")).toHaveValue("casual");
  expect(screen.getByLabelText("Language switching")).toHaveValue("");
  await user.click(screen.getByText("Casual hello · 2 matches"));
  expect(
    screen
      .getAllByText(/Hey Chotu/)
      .some((node) => node.closest("details")?.open),
  ).toBe(true);
  const copy = screen.getByRole("button", { name: "Use suggested habits" });
  await user.click(copy);
  const nickname = screen.getByLabelText("Approve nickname");
  const familiarity = screen.getByLabelText("Approve tone cue");
  expect(nickname).toHaveValue("");
  expect(familiarity).toHaveValue("");
  await user.click(screen.getByLabelText("Enable persona for future replies"));
  const save = screen.getByRole("button", { name: "Save reviewed persona" });
  await user.click(save);
  expect(writes[0]).toEqual({
    ...source,
    enabled: true,
    revision: 0,
    habits: { ...habits, greeting: "casual" },
  });
  await user.selectOptions(nickname, "Chotu");
  await user.selectOptions(familiarity, "friendly");
  await user.click(copy);
  await user.selectOptions(screen.getByLabelText("Comfort"), "reassure");
  await user.selectOptions(screen.getByLabelText("Disagreement"), "softened");
  await user.selectOptions(
    screen.getByLabelText("Starting topics"),
    "suggest_activity",
  );
  await user.selectOptions(
    screen.getByLabelText("Language switching"),
    "mix_scripts",
  );
  await user.selectOptions(screen.getByLabelText("Greeting"), "");
  await user.click(save);
  expect(writes[1]).toEqual({
    ...source,
    enabled: true,
    revision: 1,
    habits: {
      ...habits,
      approved_nickname: "Chotu",
      approved_familiarity: "friendly",
      comfort: "reassure",
      disagreement: "softened",
      topic_initiation: "suggest_activity",
      language_switching: "mix_scripts",
    },
  });
  await user.selectOptions(nickname, "");
  await user.selectOptions(familiarity, "");
  await user.click(save);
  expect(JSON.stringify(writes[2])).not.toContain("approved_");
  await user.selectOptions(screen.getByLabelText("Model replies from"), "Amna");
  expect(screen.queryByLabelText("Approve nickname")).toBeNull();
  expect(screen.queryByLabelText("Comfort")).toBeNull();
});

test("example sharing requires separate approval for the selected pair", async () => {
  const { user, writes } = setup();
  const me = await screen.findByLabelText("I am");
  await within(me).findByRole("option", { name: "Ali" });
  await user.selectOptions(me, "Ali");
  const target = screen.getByLabelText("Model replies from");
  await user.selectOptions(target, "Sara");
  await user.click(screen.getByRole("button", { name: "Preview habits" }));
  const grant = await screen.findByLabelText(/Share matching reply examples/);
  const enable = screen.getByLabelText("Enable persona for future replies");
  expect(grant).toBeDisabled();
  await user.click(enable);
  await user.click(screen.getByText("Use suggested habits"));
  expect(grant).not.toBeChecked();
  await user.click(grant);
  expect(writes).toHaveLength(0);
  const save = screen.getByRole("button", { name: "Save reviewed persona" });
  await user.click(save);
  expect(writes[0]).toMatchObject({ ...source, share_reply_examples: true });
  await user.click(enable);
  expect(grant).not.toBeChecked();
  await user.click(enable);
  await user.click(save);
  expect(writes[1]).not.toHaveProperty("share_reply_examples");
  await user.click(grant);
  await user.selectOptions(target, "Amna");
  expect(screen.queryByLabelText(/Share matching reply examples/)).toBeNull();
  await user.selectOptions(target, "Sara");
  await user.click(screen.getByRole("button", { name: "Preview habits" }));
  expect(
    await screen.findByLabelText(/Share matching reply examples/),
  ).not.toBeChecked();
});

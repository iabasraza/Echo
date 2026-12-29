import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import Workspace from "./Workspace";

const base = "/profiles/demo";
const existing = { id: "one", title: "Autumn", message_count: 12 };
const habits = {
  reply_length: "brief",
  questions: "rare",
  address: "neutral",
  humor: "subtle",
  greeting: "casual",
};
const button = (name: string) => screen.getByRole("button", { name });

afterEach(() => vi.unstubAllGlobals());

function setup(initial = "pending", speakers = ["Ali", "Sara"]) {
  const user = userEvent.setup();
  let stage = initial;
  let configured = false;
  let target: string | null = null;
  const writes: { path: string; body: unknown }[] = [];
  const fetchMock = vi.fn(async (path: string, options: RequestInit) => {
    const body = options.body ? JSON.parse(String(options.body)) : undefined;
    if (options.method !== "GET") writes.push({ path, body });
    const json = Response.json;
    if (path === base + "/preparation") {
      if (options.method === "DELETE") stage = "pending";
      if (options.method === "POST" && stage !== "ready") stage = "running";
      return json({
        state: stage,
        total: 8,
        completed: 2,
        model_configured: configured,
        target_speaker: target,
      });
    }
    if (path.includes("/sessions?")) return json([]);
    if (path === base + "/conversations") return json([existing]);
    if (path === base + "/persona/speakers?conversation_id=one")
      return json(speakers);
    if (path === base + "/persona/preview")
      return json({
        reply_count: 6,
        median_words: 3,
        question_count: 0,
        laughter_count: 0,
        informal_count: 0,
        formal_count: 0,
        examples: [],
        candidates: [],
        observations: [],
        suggestions: habits,
      });
    if (path === base + "/persona") {
      if (!body) return json(null);
      target = body.target_speaker;
      return json({ ...body, revision: 1 });
    }
    if (path === "/chat")
      return json({
        answer: "Hi there!",
        status: "casual",
        persona: { revision: 1 },
        citations: [],
        live_citations: [],
        follow_up_question: null,
        temporary_context: {},
        mood: { energy: 0, playfulness: 0, enabled: true, updated_at: null },
      });
    throw new Error("Unexpected path " + path);
  });
  vi.stubGlobal("fetch", fetchMock);
  const view = render(
    <Workspace profile={{ id: "demo", name: "Sample" }} onBusy={() => {}} />,
  );
  const select = async () => {
    await user.click(
      await screen.findByRole("button", { name: "Continue setup" }),
    );
    await user.click(await screen.findByRole("button", { name: /Autumn/ }));
    const me = await screen.findByLabelText("I am");
    await within(me).findByRole("option", { name: "Ali" });
    await user.selectOptions(me, "Ali");
  };
  return {
    user,
    select,
    writes,
    view,
    setState: (value: string) => (stage = value),
    connect: () => (configured = true),
  };
}

test("review while preparation runs, retry in place and start a fresh temporary chat", async () => {
  const flow = setup();
  const { user, writes } = flow;
  expect(
    screen.queryByRole("navigation", { name: "Workspace tools" }),
  ).toBeNull();
  await flow.select();
  expect(screen.getByRole("progressbar")).toHaveValue(25);
  await user.selectOptions(screen.getByLabelText("Model replies from"), "Ali");
  expect(button("Confirm speakers")).toBeDisabled();
  await user.selectOptions(screen.getByLabelText("Model replies from"), "Sara");
  await user.click(button("Confirm speakers"));
  expect(await screen.findByText(/Small sample/)).toBeVisible();
  expect(screen.getByText("Casual hello", { selector: "small" })).toBeVisible();
  expect(screen.getByLabelText(/Share matching/)).not.toBeChecked();
  expect(button("Enable persona and start chat")).toBeDisabled();
  await user.selectOptions(screen.getByLabelText("Humor"), "playful");
  flow.setState("failed");
  await screen.findByRole(
    "button",
    { name: "Retry preparation" },
    { timeout: 2500 },
  );
  flow.setState("ready");
  await user.click(button("Retry preparation"));
  expect(screen.getByLabelText("Humor")).toHaveValue("playful");
  expect(writes.filter((row) => row.path.endsWith("/persona"))).toHaveLength(0);
  await user.click(button("Enable persona and start chat"));
  expect(
    await screen.findByRole("heading", { name: "Chat with Sara" }),
  ).toBeVisible();
  expect(writes.at(-1)).toEqual({
    path: base + "/persona",
    body: {
      conversation_id: "one",
      user_speaker: "Ali",
      target_speaker: "Sara",
      enabled: true,
      revision: 0,
      habits: { ...habits, humor: "playful" },
    },
  });
  expect(screen.getByLabelText("Conversation")).toHaveValue("");
  expect(screen.getByLabelText("Remember for future chats")).not.toBeChecked();
  await user.click(screen.getByText(/AI replies need a model key/));
  expect(screen.getByText("OPENAI_API_KEY")).toBeVisible();
  expect(screen.getByText("LLM_MODEL")).toBeVisible();
  flow.connect();
  await user.click(button("Recheck settings"));
  await waitFor(() => expect(screen.queryByText(/AI replies need/)).toBeNull());
  await user.type(screen.getByLabelText("Message"), "Hey");
  await user.click(button("Send ↑"));
  expect(await screen.findByText("Hi there!")).toBeVisible();
  expect(
    writes.some(
      (row) => row.path.endsWith("/imports") || row.path.endsWith("/sessions"),
    ),
  ).toBe(false);
});

test("one speaker gives a recovery path without enabling a persona", async () => {
  const { select, user, writes } = setup("ready", ["Ali"]);
  await select();
  expect(screen.getByText(/needs two people/)).toBeVisible();
  expect(button("Confirm speakers")).toBeDisabled();
  await user.click(button("‹ Choose another transcript"));
  expect(await screen.findByLabelText("Transcript text file")).toBeVisible();
  expect(writes.every((w) => w.path === base + "/preparation")).toBe(true);
});

test("a reopened tab joins an active preparation without submitting another build", async () => {
  const flow = setup("running");
  expect(await screen.findByRole("progressbar")).toHaveValue(25);
  flow.setState("ready");
  await waitFor(() => expect(screen.queryByRole("progressbar")).toBeNull(), {
    timeout: 2500,
  });
  expect(button("Continue setup")).toBeVisible();
  expect(flow.writes).toEqual([]);
});

test("a stopped server leaves a resume action and never reuploads the transcript", async () => {
  const flow = setup("pending");
  await flow.user.click(
    await screen.findByRole("button", { name: "Resume preparation" }),
  );
  expect(await screen.findByRole("progressbar")).toHaveValue(25);
  expect(flow.writes).toEqual([{ path: base + "/preparation", body: {} }]);
});

test("cancelling preparation keeps the import available to resume", async () => {
  const flow = setup("running");
  await flow.user.click(
    await screen.findByRole("button", { name: "Cancel preparation" }),
  );
  await flow.user.click(
    await screen.findByRole("button", { name: "Resume preparation" }),
  );
  expect(await screen.findByRole("progressbar")).toBeVisible();
  expect(flow.writes.map((entry) => entry.path)).toEqual([
    base + "/preparation",
    base + "/preparation",
  ]);
});

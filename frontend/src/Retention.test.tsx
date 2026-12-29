import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, afterEach, expect, test, vi } from "vitest";
import App from "./App";
import type { Session, Memory, Turn } from "./api";
import { recentTurns } from "./temporaryChat";

let sessions: Session[];
let memories: Memory[];
let turns: Turn[];
const mood = { enabled: true, energy: -1, playfulness: 0, updated_at: null };
const temporary_context = {
  previous_kind: "present",
  memory_version: "initial",
};
const fetchMock = vi.fn(async (path: string, options: RequestInit) => {
  const data = options.body ? JSON.parse(String(options.body)) : {};
  const json = Response.json;
  if (path === "/profiles") return json([{ id: "profile1", name: "Demo" }]);
  if (path.endsWith("/preparation"))
    return json({ state: "empty", model_configured: true });
  if (path.includes("/sessions?")) return json(sessions);
  if (path.endsWith("/sessions")) {
    const session = {
      id: "saved",
      revision: 0,
      title: data.title,
      turn_count: 0,
      topic: null,
    };
    sessions.push(session);
    return json(session);
  }
  if (path.endsWith("/sessions/saved")) return json(sessions.at(-1));
  if (path.includes("/turns?"))
    return json({ items: turns, total: turns.length });
  if (path.includes("/live-memories?"))
    return json({ items: memories, total: memories.length });
  if (path.endsWith("/live-memories")) {
    memories.push({
      id: "m1",
      content: data.content,
      active: true,
      session_id: null,
    });
    return json(memories[0]);
  }
  if (path.endsWith("/live-memories/m1")) {
    if (options.method === "DELETE") {
      memories = [];
      return new Response(null, { status: 204 });
    }
    memories[0].active = data.active;
    return json(memories[0]);
  }
  if (path === "/chat") {
    if (data.session_id) {
      sessions[0].revision++;
      turns = [
        {
          id: "saved-turn",
          role: "user",
          content: data.message,
          citations: [],
          live_citations: [],
          follow_up_question: null,
          status: null,
        },
      ];
      return json({ session_revision: 1 });
    }
    if (data.message === "stale")
      return json({ detail: "Memory changed." }, { status: 412 });
    return json({
      answer: "A walk by the river",
      status: "casual",
      mood,
      temporary_context,
      citations: [],
      live_citations: [],
      follow_up_question: data.allow_follow_up ? "How about you?" : null,
      context: [{ text: "private source" }],
      reply_example_sources: [{ reply_id: "r" }],
      reply_examples: [
        { reply_id: "r", prompt: "How was it?", reply: "Not bad." },
      ],
    });
  }
  throw new Error("Unexpected request " + path);
});
const draft = () => screen.getByLabelText("Message");
const conversation = () => screen.getByLabelText("Conversation");
const button = (name: string) => screen.getByRole("button", { name });
const remember = () => screen.getByLabelText("Remember for future chats");
const requests = () =>
  fetchMock.mock.calls
    .filter(([path]) => path === "/chat")
    .map(([, options]) => JSON.parse(String(options.body)));
async function start() {
  const user = userEvent.setup();
  render(<App />);
  await waitFor(() => expect(draft()).toBeEnabled());
  return user;
}
async function send(text: string) {
  fireEvent.change(draft(), { target: { value: text } });
  fireEvent.click(button("Send ↑"));
  await waitFor(() => expect(draft()).toBeEnabled());
}
beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  sessions = [];
  memories = [];
  turns = [];
  fetchMock.mockClear();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => vi.unstubAllGlobals());

test("temporary by default even with a previous chat, bounded follow-ups, mood and private storage", async () => {
  sessions.push({
    id: "saved",
    revision: 0,
    title: "Old chat",
    turn_count: 0,
    topic: null,
  });
  localStorage.setItem("echo.session.profile1", "saved");
  const user = await start();
  const before = JSON.stringify([localStorage, sessionStorage]);
  expect(conversation()).toHaveValue("");
  expect(remember()).not.toBeChecked();
  expect(screen.getByText(/OpenAI processes/)).toBeVisible();
  await send("Private hello");
  expect(screen.getByText("A walk by the river")).toBeVisible();
  await user.click(screen.getByText("View tone examples"));
  expect(screen.getByText("Not bad.")).toBeVisible();
  await send("Where?");
  expect(requests()[1]).toMatchObject({
    mood,
    temporary_context,
    allow_follow_up: false,
    recent_turns: [
      { role: "user", content: "Private hello" },
      { role: "assistant", content: "A walk by the river\nHow about you?" },
    ],
  });
  for (let i = 0; i < 5; i++) await send("Step " + i);
  expect(requests().at(-1).recent_turns).toHaveLength(8);
  expect(screen.queryByText("Private hello")).toBeNull();
  expect(
    requests().every(
      (request) => !Object.hasOwn(request, "session_id") && !request.remember,
    ),
  ).toBe(true);
  expect(
    fetchMock.mock.calls
      .filter(([, init]) => init.method !== "GET")
      .every(([path]) => path === "/chat"),
  ).toBe(true);
  expect(JSON.stringify([localStorage, sessionStorage])).toBe(before);
  await user.type(draft(), "draft");
  await user.click(remember());
  await user.click(button("Close chat"));
  expect(draft()).toHaveValue("");
  expect(remember()).not.toBeChecked();
  expect(screen.queryByText("A walk by the river")).toBeNull();
  await send("Again");
  expect(requests().at(-1)).toMatchObject({
    recent_turns: [],
    mood: { energy: 0 },
    allow_follow_up: true,
  });
  expect(requests().at(-1).temporary_context).toEqual({});
});

test("temporary mood controls stay local and pagehide clears the conversation", async () => {
  const user = await start();
  await send("First");
  await user.click(screen.getByLabelText("Adapt mood in this chat"));
  await send("Second");
  expect(requests()[1].mood.enabled).toBe(false);
  expect(fetchMock.mock.calls.some(([path]) => path.includes("/mood"))).toBe(
    false,
  );
  fireEvent(window, new Event("pagehide"));
  expect(screen.queryByText("First")).toBeNull();
  await send("Third");
  expect(requests()[2].recent_turns).toEqual([]);
  await send("stale");
  expect(screen.getByRole("alert")).toHaveTextContent("Memory changed");
  expect(draft()).toHaveValue("stale");
  expect(screen.queryByText("Third")).toBeNull();
});

test("Save chat retains the draft, persists the exchange and reopens without learning", async () => {
  const user = await start();
  await user.type(draft(), "Save this exchange");
  await user.click(button("Save chat"));
  expect(draft()).toHaveValue("Save this exchange");
  await user.click(button("Send ↑"));
  expect(requests()[0]).toEqual({
    profile_id: "profile1",
    session_id: "saved",
    session_revision: 0,
    message: "Save this exchange",
    remember: [],
    allow_follow_up: true,
  });
  expect(memories).toEqual([]);
  await user.click(button("+ New chat"));
  expect(screen.queryByText("Save this exchange")).toBeNull();
  await send("Temporary only");
  await user.selectOptions(conversation(), "saved");
  expect(await screen.findByText("Save this exchange")).toBeVisible();
  expect(screen.queryByText("Temporary only")).toBeNull();
  await user.click(button("+ New chat"));
  await send("Fresh");
  expect(requests().at(-1).recent_turns).toEqual([]);
  expect(sessions).toHaveLength(1);
});

test("remembering just my words, reviewing, retracting, restoring and permanently deleting", async () => {
  const user = await start();
  await send("How was your day?");
  await user.type(draft(), "I like tea");
  await user.click(remember());
  await user.click(button("Save memory ↑"));
  expect(await screen.findByText("I like tea")).toBeVisible();
  expect(remember()).not.toBeChecked();
  expect(sessions).toHaveLength(0);
  expect(requests()).toHaveLength(1);
  const post = fetchMock.mock.calls.find(([path]) =>
    path.endsWith("/live-memories"),
  )!;
  expect(JSON.parse(String(post[1].body))).toEqual({ content: "I like tea" });
  await user.click(button("Retract memory"));
  expect(screen.queryByText("How was your day?")).toBeNull();
  await user.click(button("Restore memory"));
  await user.click(button("Delete memory"));
  await user.click(button("Cancel"));
  expect(memories).toHaveLength(1);
  await user.click(button("Delete memory"));
  await user.click(button("Confirm deletion"));
  expect(screen.queryByText("I like tea")).toBeNull();
  expect(memories).toEqual([]);
});

test("the request budget respects Unicode characters and strips hidden metadata", () => {
  const long = {
    role: "assistant",
    content: "🌱".repeat(1020),
    citations: [{ quote: "hidden" }],
  } as Turn;
  const history = recentTurns(Array(8).fill(long));
  expect(history).toHaveLength(4);
  expect(history[0]).toEqual({ role: "assistant", content: "🌱".repeat(1000) });
});

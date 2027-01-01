import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import App from "./App";

type Handler = (body: any) => unknown;
let routes: Record<string, Handler>;
let calls: { key: string; body: any }[];
const fail = (status: number, detail: string) =>
  new Response(JSON.stringify({ detail }), { status });
const status = (extra = {}) => ({
  state: "ready",
  completed: 0,
  total: 0,
  model_configured: true,
  target_speaker: "Sara",
  ...extra,
});
const called = (key: string) => calls.filter((call) => call.key === key);

beforeEach(() => {
  calls = [];
  routes = {
    "GET /profiles": () => [{ id: "p", name: "Aymen" }],
    "GET /profiles/p/preparation": () =>
      status({ target_speaker: "Aymen Ali Seemab" }),
    "GET /profiles/p/sessions": () => [],
    "POST /profiles/p/sessions": (body) => ({
      id: "s",
      title: body.title,
      revision: 0,
    }),
    "POST /profiles/p/sessions/s/title": () => ({
      id: "s",
      title: "Catching Up Today",
      revision: 1,
    }),
    "POST /chat": () => ({
      answer: "arre yaar\nkya hua 😂",
      session_revision: 1,
      sources: [
        {
          message_id: "m",
          speaker: "Sara",
          timestamp: "2025-04-20T18:02:00",
          quote: "Monal",
        },
      ],
    }),
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string, init?: RequestInit) => {
      const key = `${init?.method ?? "GET"} ${String(input).split("?")[0]}`;
      const body = init?.body ? JSON.parse(String(init.body)) : undefined;
      calls.push({ key, body });
      if (!routes[key]) throw new Error("Unexpected request " + key);
      const result = await routes[key](body);
      return result instanceof Response
        ? result
        : new Response(JSON.stringify(result));
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

const composer = () => screen.findByPlaceholderText("Message Aymen…");

test("the first message saves a chat, uses profile name, and titles chat with AI", async () => {
  render(<App />);
  await waitFor(async () => expect(await composer()).toBeEnabled());
  expect(screen.queryByText("Aymen Ali Seemab")).not.toBeInTheDocument();
  await userEvent.type(await composer(), "hey, kya haal?{Enter}");
  expect(await screen.findByText("arre yaar")).toHaveClass("bubble");
  expect(screen.getByText("kya hua 😂")).toHaveClass("bubble");
  expect(screen.queryByText("Related messages")).not.toBeInTheDocument();
  expect(called("POST /profiles/p/sessions")[0].body.title).toBe("New chat");
  expect(await screen.findByText("Catching Up Today")).toBeInTheDocument();
  expect(called("POST /chat")[0].body).toEqual({
    profile_id: "p",
    session_id: "s",
    session_revision: 0,
    message: "hey, kya haal?",
  });
  await userEvent.type(await composer(), "and then?{Enter}");
  await waitFor(() => expect(called("POST /chat")).toHaveLength(2));
  expect(called("POST /chat")[1].body.session_revision).toBe(1);
  expect(called("POST /profiles/p/sessions")).toHaveLength(1);
});

test("a failed reply keeps the draft", async () => {
  routes["POST /chat"] = () => fail(503, "Model unavailable");
  render(<App />);
  await waitFor(async () => expect(await composer()).toBeEnabled());
  await userEvent.type(await composer(), "hey{Enter}");
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Model unavailable",
  );
  expect(await composer()).toHaveValue("hey");
  expect(document.querySelectorAll(".bubble")).toHaveLength(0);
});

test("the latest saved chat reopens and can be deleted", async () => {
  routes["GET /profiles/p/sessions"] = () => [
    { id: "new", title: "Latest", revision: 3 },
    { id: "old", title: "Older", revision: 1 },
  ];
  routes["GET /profiles/p/sessions/new/turns"] = () => ({
    items: [{ id: "t", role: "assistant", content: "salam", sources: [] }],
    total: 1,
  });
  routes["DELETE /profiles/p/sessions/new"] = () =>
    new Response(null, { status: 204 });
  render(<App />);
  expect(await screen.findByText("salam")).toBeInTheDocument();
  await userEvent.click(
    screen.getAllByRole("button", { name: "Delete chat" })[0],
  );
  expect(called("DELETE /profiles/p/sessions/new")).toHaveLength(0);
  await userEvent.click(screen.getByText("Confirm delete"));
  await waitFor(() =>
    expect(screen.queryByText("salam")).not.toBeInTheDocument(),
  );
  expect(screen.queryByText("Latest")).not.toBeInTheDocument();
  expect(screen.getByText("Older")).toBeInTheDocument();
});

test("setup goes from an upload to the chat, preparing history by itself", async () => {
  let target: string | null = null;
  let state = "empty";
  routes["GET /profiles/p/preparation"] = () =>
    status({ state, target_speaker: target });
  routes["POST /profiles/p/preparation"] = () => {
    state = "ready";
    return status({ state, target_speaker: target });
  };
  routes["GET /profiles/p/conversations"] = () => [];
  routes["POST /profiles/p/imports"] = () => {
    state = "pending";
    return { id: "c", title: "Sara", message_count: 9 };
  };
  routes["GET /profiles/p/conversations/c/speakers"] = () => [
    { name: "Sara", message_count: 5 },
    { name: "Ali", message_count: 4 },
  ];
  routes["PUT /profiles/p/people"] = (body) => {
    target = body.target_speaker;
    return body;
  };
  render(<App />);
  await waitFor(() => expect(screen.getByText("Set up a chat")).toBeEnabled());
  await userEvent.click(screen.getByText("Set up a chat"));
  const text = "14/10/2026, 09:01 - Ali: hi";
  const file = new File([text], "Sara.txt", { type: "text/plain" });
  file.text = async () => text; // jsdom doesn't read files.
  // Choosing the file uploads it: no title, format or date order to fill in.
  await userEvent.upload(screen.getByLabelText("Chat file"), file);
  await userEvent.click(await screen.findByRole("radio", { name: /Sara/ }));
  expect(called("POST /profiles/p/imports")[0].body).toEqual({
    title: "Sara",
    transcript: text,
  });
  await userEvent.click(screen.getByText("Start chatting"));
  await waitFor(async () => expect(await composer()).toBeEnabled());
  expect(called("PUT /profiles/p/people")[0].body).toEqual({
    conversation_id: "c",
    user_speaker: "Ali",
    target_speaker: "Sara",
  });
});

test("a group chat asks which person is you", async () => {
  routes["GET /profiles/p/preparation"] = () =>
    status({ target_speaker: null });
  routes["GET /profiles/p/conversations"] = () => [
    { id: "c", title: "Group", message_count: 9 },
  ];
  routes["POST /profiles/p/preparation"] = () =>
    status({ target_speaker: null });
  routes["GET /profiles/p/conversations/c/speakers"] = () =>
    ["Sara", "Ali", "Omar"].map((name) => ({ name, message_count: 3 }));
  routes["PUT /profiles/p/people"] = (body) => body;
  render(<App />);
  await waitFor(() => expect(screen.getByText("Set up a chat")).toBeEnabled());
  await userEvent.click(screen.getByText("Set up a chat"));
  await userEvent.click(await screen.findByText("Group"));
  await userEvent.click(await screen.findByLabelText(/Omar/));
  expect(screen.getByText("Start chatting")).toBeDisabled();
  await userEvent.selectOptions(
    screen.getByLabelText("Which one is you?"),
    "Ali",
  );
  await userEvent.click(screen.getByText("Start chatting"));
  await waitFor(() =>
    expect(called("PUT /profiles/p/people")[0].body.user_speaker).toBe("Ali"),
  );
});

test("clicking + next to Your Profile names the profile then opens chat upload", async () => {
  routes["POST /profiles"] = (body) => ({ id: "n", name: body.name });
  routes["GET /profiles/n/preparation"] = () =>
    status({ state: "empty", target_speaker: null });
  routes["GET /profiles/n/sessions"] = () => [];
  routes["GET /profiles/n/conversations"] = () => [];
  render(<App />);
  expect(await screen.findByLabelText("Your Profile")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "New profile" }));
  expect(
    await screen.findByRole("heading", { name: "Name your profile" }),
  ).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("Profile name"), "Hina");
  await userEvent.click(
    screen.getByRole("button", { name: "Continue to upload" }),
  );
  expect(await screen.findByText("Upload a chat")).toBeInTheDocument();
  expect(screen.getByLabelText("Chat file")).toBeInTheDocument();
});

test("sidebar shows saved chats, New chat button, and Settings panel", async () => {
  routes["GET /profiles/p/sessions"] = () => [
    { id: "s1", title: "Friday driving test", revision: 1 },
    { id: "s2", title: "Weekend plans", revision: 1 },
  ];
  routes["GET /profiles/p/sessions/s1/turns"] = () => ({
    items: [
      { id: "t1", role: "assistant", content: "good luck!", sources: [] },
    ],
    total: 1,
  });
  routes["GET /profiles/p/sessions/s2/turns"] = () => ({
    items: [{ id: "t2", role: "assistant", content: "monal?", sources: [] }],
    total: 1,
  });
  routes["GET /settings"] = () => ({
    provider: "openai_compatible",
    base_url: "http://127.0.0.1:8080/v1",
    model: "test-model-v1",
    api_key_set: false,
    model_configured: true,
    temperature: 0.8,
    max_output_tokens: 1600,
    timeout_seconds: 120,
    memory_passages: 6,
    example_count: 15,
    echo_memory: true,
    recent_turns: 16,
    proactive_messages: true,
  });
  routes["PUT /settings"] = (body) => ({
    ...body,
    api_key_set: false,
    model_configured: true,
  });
  routes["GET /profiles/p/conversations"] = () => [
    { id: "c", title: "Sara chat", message_count: 73 },
  ];
  routes["GET /profiles/p/people"] = () => ({
    conversation_id: "c",
    user_speaker: "Ali",
    target_speaker: "Sara",
  });
  routes["GET /profiles/p/conversations/c/speakers"] = () => [
    { name: "Sara", message_count: 40 },
    { name: "Ali", message_count: 33 },
  ];

  render(<App />);
  expect(await screen.findByText("good luck!")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /Weekend plans/ }));
  expect(await screen.findByText("monal?")).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: /New chat/ }));
  expect(screen.getByText(/Say hello to/)).toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "Upload" }),
  ).not.toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "History" }),
  ).not.toBeInTheDocument();

  const resizer = screen.getByRole("separator", { name: "Resize sidebar" });
  expect(resizer).toHaveAttribute("aria-valuenow", "272");
  resizer.focus();
  await userEvent.keyboard("{ArrowRight}");
  expect(resizer).toHaveAttribute("aria-valuenow", "288");

  await userEvent.click(screen.getByRole("button", { name: /Settings/ }));
  expect(
    await screen.findByRole("heading", { name: "Profile" }),
  ).toBeInTheDocument();
  expect(
    screen.getByRole("button", { name: "Upload new chat" }),
  ).toBeInTheDocument();
  expect(
    screen.getByRole("button", { name: "Chat history" }),
  ).toBeInTheDocument();
  expect(
    await screen.findByRole("heading", { name: "AI Model" }),
  ).toBeInTheDocument();
  expect(screen.getByDisplayValue("test-model-v1")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Save settings" }));
  expect(
    await screen.findByText("Model and memory settings saved."),
  ).toBeInTheDocument();

  // Collapsing the sidebar while inside Settings still shows the expand button!
  await userEvent.click(screen.getByRole("button", { name: "Hide sidebar" }));
  expect(
    screen.getByRole("button", { name: "Show sidebar" }),
  ).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Show sidebar" }));

  // Dark / light mode toggle sits in the upper-right corner across views.
  await userEvent.click(
    screen.getByRole("button", { name: "Switch to dark mode" }),
  );
  expect(document.documentElement.dataset.theme).toBe("night");
});

test("model can initiate a conversation first and user can reply to it", async () => {
  routes["POST /chat/initiate"] = () => ({
    session_id: "s-init",
    session_title: "New chat",
    session_revision: 1,
    answer: "oye kidhar ho?\nhow was your day?",
    sources: [],
  });
  routes["POST /profiles/p/sessions/s-init/title"] = () => ({
    id: "s-init",
    title: "Evening Check In",
    revision: 1,
  });
  render(<App />);
  const startBtn = await screen.findByRole("button", {
    name: /Let Aymen start/,
  });
  await userEvent.click(startBtn);
  expect(await screen.findByText("oye kidhar ho?")).toHaveClass("bubble");
  expect(screen.getByText("how was your day?")).toHaveClass("bubble");
  expect(await screen.findByText("Evening Check In")).toBeInTheDocument();

  await userEvent.type(await composer(), "busy day yaar!{Enter}");
  await waitFor(() => expect(called("POST /chat")).toHaveLength(1));
  expect(called("POST /chat")[0].body).toEqual({
    profile_id: "p",
    session_id: "s-init",
    session_revision: 1,
    message: "busy day yaar!",
  });
});

test("UI stays responsive and accepts new messages while AI is still writing", async () => {
  let resolveFirst!: (value: unknown) => void;
  let chatCount = 0;
  routes["POST /chat"] = (body) => {
    chatCount += 1;
    if (chatCount === 1) {
      return new Promise((resolve) => {
        resolveFirst = resolve;
      });
    }
    return {
      answer: `got your follow-up: ${body.message}`,
      session_revision: 2,
      sources: [],
    };
  };

  render(<App />);
  await waitFor(async () => expect(await composer()).toBeEnabled());

  await userEvent.type(await composer(), "first message{Enter}");
  expect(await screen.findByText("first message")).toBeInTheDocument();

  // While AI is still writing, sidebar controls AND composer stay completely responsive!
  expect(screen.getAllByRole("button", { name: /New chat/ })[0]).toBeEnabled();
  expect(screen.getByRole("button", { name: /Settings/ })).toBeEnabled();
  expect(await composer()).toBeEnabled();

  await userEvent.type(await composer(), "second while typing{Enter}");
  expect(await screen.findByText("second while typing")).toBeInTheDocument();

  resolveFirst({
    answer: "first reply",
    session_revision: 1,
    sources: [],
  });

  expect(await screen.findByText("first reply")).toBeInTheDocument();
  expect(
    await screen.findByText("got your follow-up: second while typing"),
  ).toBeInTheDocument();
  expect(called("POST /chat")[1].body).toEqual({
    profile_id: "p",
    session_id: "s",
    session_revision: 1,
    message: "second while typing",
  });
});

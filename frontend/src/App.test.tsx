import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, afterEach, expect, test, vi } from "vitest";
import App from "./App";

let revision = 0;
let mood = { enabled: true, energy: -1, playfulness: -1, updated_at: null };
let turns: unknown[] = [];
let failChat = false;
let conflict = false;
let memories = [
  {
    id: "memory1",
    content: "I study at night",
    active: true,
    session_id: "session1",
  },
];
const session = () => ({
  id: "session1",
  title: "Learning chat",
  revision,
  turn_count: turns.length,
  topic: null,
  mood,
});
const fetchMock = vi.fn(
  async (input: RequestInfo | URL, init?: RequestInit) => {
    const path = String(input);
    let data: unknown;
    let status = 200;
    if (path === "/profiles")
      data = [{ id: "profile1", name: "Learning profile" }];
    else if (path.endsWith("/preparation"))
      data = {
        state: init?.method === "POST" ? "ready" : "empty",
        model_configured: true,
      };
    else if (path.includes("/persona/speakers?")) data = ["Ali", "Sara"];
    else if (path.includes("/sessions?")) data = [session()];
    else if (path.endsWith("/sessions/session1")) data = session();
    else if (path.endsWith("/sessions/session1/mood")) {
      const change = JSON.parse(init!.body as string);
      if (conflict || change.revision !== revision) {
        status = 409;
        revision = 4;
        data = { detail: "Session changed." };
      } else {
        revision++;
        mood = {
          ...mood,
          energy: 0,
          playfulness: 0,
          enabled: change.action !== "disable",
        };
        data = session();
      }
    } else if (path.endsWith("/turns/a3/reply-examples")) {
      data = [
        {
          prompt: "Feeling nervous",
          reply: "Take it easy.",
          conversation_id: "source1",
          prompt_id: "p1",
          reply_id: "r1",
          prompt_timestamp: null,
          reply_timestamp: "2025-02-09T00:00:00",
        },
      ];
    } else if (path.includes("/turns?"))
      data = { items: turns, total: turns.length };
    else if (path === "/chat") {
      if (failChat) {
        status = 503;
        data = { detail: "No model key configured" };
      } else if (conflict) {
        status = 409;
        revision = 3;
        data = { detail: "Session changed" };
      } else {
        const body = JSON.parse(init!.body as string);
        revision++;
        turns = [
          {
            id: "user1",
            role: "user",
            content: body.message,
            citations: [],
            live_citations: [],
          },
          {
            id: "assistant1",
            role: "assistant",
            content: "Saved locally.",
            status: "memory_saved",
            citations: [],
            live_citations: [{ memory_id: "memory1", quote: body.message }],
          },
        ];
        data = { session_revision: revision };
      }
    } else if (path.includes("/live-memories?"))
      data = { items: memories, total: memories.length };
    else if (path.endsWith("/live-memories/memory1")) {
      memories = [{ ...memories[0], active: false }];
      data = memories[0];
    } else if (path.includes("/messages?")) data = { items: [], total: 0 };
    else if (path.endsWith("/persona")) data = null;
    else if (path.endsWith("/conversations")) data = [];
    else if (path.endsWith("/imports")) {
      data = { id: "import1", title: "Uploaded", message_count: 2 };
      status = 201;
    } else if (path.endsWith("/memories/index")) data = { chunks: 2 };
    else {
      throw new Error(`Unexpected request: ${path}`);
    }
    return new Response(JSON.stringify(data), {
      status,
      headers: { "Content-Type": "application/json" },
    });
  },
);
beforeEach(() => {
  localStorage.clear();
  revision = 0;
  mood = { enabled: true, energy: -1, playfulness: -1, updated_at: null };
  turns = [];
  failChat = false;
  conflict = false;
  memories = [
    {
      id: "memory1",
      content: "I study at night",
      active: true,
      session_id: "session1",
    },
  ];
  fetchMock.mockClear();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => vi.unstubAllGlobals());
async function openChat(saved = true) {
  const user = userEvent.setup();
  render(<App />);
  await waitFor(() => expect(screen.getByLabelText("Message")).toBeEnabled());
  if (saved) {
    await user.selectOptions(screen.getByLabelText("Conversation"), "session1");
    await waitFor(() => expect(screen.getByLabelText("Message")).toBeEnabled());
  }
  return user;
}
test("saves explicit memory with session revision, renders persisted sources, and allows retraction", async () => {
  const user = await openChat();
  await user.type(screen.getByLabelText("Message"), "I study at night");
  await user.click(screen.getByLabelText("Remember for future chats"));
  await user.click(screen.getByRole("button", { name: "Save memory ↑" }));
  expect(await screen.findByText("Saved locally.")).toBeVisible();
  const request = fetchMock.mock.calls.find(([path]) => path === "/chat")!;
  expect(JSON.parse(request[1]!.body as string)).toMatchObject({
    session_revision: 0,
    remember: ["I study at night"],
  });
  await user.click(screen.getByRole("button", { name: /Inspect 1 source/ }));
  expect(screen.getByText("memory1")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Memory" }));
  await user.click(
    await screen.findByRole("button", { name: "Retract memory" }),
  );
  expect(await screen.findByText("Retracted")).toBeVisible();
  expect(screen.getByLabelText("Conversation")).toHaveValue("session1");
  expect(JSON.stringify(localStorage)).not.toContain("I study at night");
});
test("provider failure keeps the draft and creates no optimistic turns", async () => {
  failChat = true;
  const user = await openChat();
  await user.type(screen.getByLabelText("Message"), "When do I study?");
  await user.click(screen.getByRole("button", { name: "Send ↑" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "No model key configured",
  );
  expect(screen.getByLabelText("Message")).toHaveValue("When do I study?");
  expect(turns).toHaveLength(0);
  expect(screen.getByRole("button", { name: "Send ↑" })).toBeEnabled();
});
test("revision conflicts refresh the stored revision before a deliberate retry", async () => {
  conflict = true;
  const user = await openChat();
  await user.type(screen.getByLabelText("Message"), "When do I study?");
  await user.click(screen.getByRole("button", { name: "Send ↑" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Review the refreshed conversation",
  );
  conflict = false;
  await user.click(screen.getByRole("button", { name: "Send ↑" }));
  await screen.findByText("Saved locally.");
  const requests = fetchMock.mock.calls.filter(([path]) => path === "/chat");
  expect(requests).toHaveLength(2);
  expect(JSON.parse(requests[1][1]!.body as string).session_revision).toBe(3);
});

test("imports selected text with explicit date order and starts preparing history", async () => {
  const user = await openChat();
  await user.click(screen.getByRole("button", { name: "↥ Import transcript" }));
  const file = new File(
    ["14/10/2026, 09:01 - Ali: Study Python"],
    "learning.txt",
    { type: "text/plain" },
  );
  // jsdom has no Blob.text implementation; browsers supply this native method.
  Object.defineProperty(file, "text", {
    value: async () => "14/10/2026, 09:01 - Ali: Study Python",
  });
  await user.upload(screen.getByLabelText("Transcript text file"), file);
  await user.selectOptions(screen.getByLabelText("Date order"), "month-first");
  // jsdom reports required file inputs invalid even after userEvent.upload.
  // Dispatch the form submission to exercise Echo's actual File.text/JSON flow.
  fireEvent.submit(
    screen.getByRole("button", { name: "Import transcript" }).closest("form")!,
  );
  await waitFor(() =>
    expect(
      fetchMock.mock.calls.some(([path]) => String(path).endsWith("/imports")),
    ).toBe(true),
  );
  expect(await screen.findByText(/History ready for chat/)).toBeVisible();
  expect(await screen.findByLabelText("I am")).toBeEnabled();
  const request = fetchMock.mock.calls.find(([path]) =>
    String(path).endsWith("/imports"),
  )!;
  expect(JSON.parse(request[1]!.body as string)).toEqual({
    title: "learning",
    date_order: "month-first",
    transcript: "14/10/2026, 09:01 - Ali: Study Python",
  });
});

test("browse omits an empty keyword so FastAPI returns all original messages", async () => {
  const user = await openChat();
  await user.click(screen.getByRole("button", { name: "Tools" }));
  await user.click(screen.getByRole("button", { name: "Transcript" }));
  await screen.findByText("No messages found.");
  const request = fetchMock.mock.calls.find(([path]) =>
    String(path).includes("/messages?"),
  )!;
  expect(
    new URL(String(request[0]), "http://localhost").searchParams.has("q"),
  ).toBe(false);
});

test("undated import sends explicit labels without an invented date order", async () => {
  const user = await openChat();
  await user.click(screen.getByRole("button", { name: "↥ Import transcript" }));
  await user.selectOptions(
    screen.getByLabelText("Transcript format"),
    "speaker-labelled",
  );
  expect(screen.queryByLabelText("Date order")).not.toBeInTheDocument();
  const text = "Sara:\nStudy Python\nAli:\nA checklist:\nPractice functions";
  const file = new File([text], "undated.txt", { type: "text/plain" });
  Object.defineProperty(file, "text", { value: async () => text });
  await user.upload(screen.getByLabelText("Transcript text file"), file);
  expect(
    screen.getByRole("button", { name: "Import transcript" }),
  ).toBeDisabled();
  await user.type(
    screen.getByLabelText("Participant labels (one per line, without colons)"),
    "Sara\nAli",
  );
  fireEvent.submit(
    screen.getByRole("button", { name: "Import transcript" }).closest("form")!,
  );
  await screen.findByText(/History ready for chat/);
  const request = fetchMock.mock.calls.find(([path]) =>
    String(path).endsWith("/imports"),
  )!;
  expect(JSON.parse(request[1]!.body as string)).toEqual({
    title: "undated",
    transcript: text,
    transcript_format: "speaker-labelled",
    speakers: ["Sara", "Ali"],
  });
});

test("unlocks a protected workspace with an in-memory bearer token", async () => {
  const { setAccessToken } = await import("./api");
  const fetcher = vi.fn(async (_path: string, init: RequestInit) =>
    new Headers(init.headers).get("Authorization") === "Bearer test-key"
      ? new Response("[]")
      : new Response('{"detail":"Authentication required."}', { status: 401 }),
  );
  vi.stubGlobal("fetch", fetcher);
  try {
    render(<App />);
    await userEvent.type(await screen.findByLabelText("API token"), "test-key");
    await userEvent.click(screen.getByRole("button", { name: "Unlock" }));
    expect(
      await screen.findByLabelText("Create a profile"),
    ).toBeInTheDocument();
    expect(JSON.stringify(localStorage)).not.toContain("test-key");
  } finally {
    setAccessToken("");
  }
});

test("chat identifies simulated replies and links to persona setup", async () => {
  turns = [
    {
      id: "a1",
      role: "assistant",
      content: "hey",
      status: "casual",
      persona: { revision: 1 },
      citations: [],
      live_citations: [],
    },
  ];
  const user = await openChat();
  expect(await screen.findByText("ECHO · AI SIMULATION")).toBeVisible();
  expect(screen.getByText(/Saved locally/)).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Tools" }));
  await user.click(screen.getByRole("button", { name: "Persona" }));
  expect(
    await screen.findByText(/Import a transcript with two participants/),
  ).toBeVisible();
});

test("separates an invented scene from the source-backed part of a mixed turn", async () => {
  const scene = "I picked up a book 📚";
  turns = [
    {
      id: "a2",
      role: "assistant",
      content: scene + "\n\nAt the library.",
      conversational_length: Array.from(scene).length,
      status: "answered",
      citations: [
        { message_id: "msg1", quote: "We first met at the library." },
      ],
      live_citations: [],
    },
  ];
  const user = await openChat();
  expect(await screen.findByText(scene)).toBeVisible();
  expect(screen.getByText("FROM SOURCES")).toBeVisible();
  expect(screen.getByText("At the library.")).toBeVisible();
  await user.click(screen.getByRole("button", { name: /Inspect 1 source/ }));
  expect(screen.getByText(/We first met at the library/)).toBeVisible();
});

test("tone examples are loaded only on request and stay separate from citations", async () => {
  turns = [
    {
      id: "a3",
      role: "assistant",
      content: "Breathe for a minute.",
      status: "casual",
      reply_example_sources: [{ prompt_id: "p1", reply_id: "r1" }],
      citations: [],
      live_citations: [],
    },
  ];
  const user = await openChat();
  const link = await screen.findByText("View tone examples");
  expect(screen.queryByRole("button", { name: /Inspect/ })).toBeNull();
  expect(
    fetchMock.mock.calls.some(([path]) =>
      String(path).includes("/reply-examples"),
    ),
  ).toBe(false);
  await user.click(link);
  expect(await screen.findByText("Take it easy.")).toBeVisible();
  expect(screen.getByText("Message · Undated")).toBeVisible();
  expect(screen.getByText("Reply · 2025-02-09")).toBeVisible();
  expect(screen.getByText(/Import source1/)).toBeVisible();
});

test("reset and disable affect only the current mood and preserve the draft", async () => {
  const user = await openChat();
  await user.type(screen.getByLabelText("Message"), "Still here");
  await user.click(screen.getByText("Quiet"));
  const reset = screen.getByRole("button", { name: "Reset mood" });
  await user.click(reset);
  expect(await screen.findByText("Steady")).toBeVisible();
  const toggle = screen.getByLabelText("Adapt mood in this chat");
  await user.click(toggle);
  expect(await screen.findByText("Off")).toBeVisible();
  expect(reset).toBeDisabled();
  expect(toggle).not.toBeChecked();
  await user.click(toggle);
  expect(await screen.findByText("Steady")).toBeVisible();
  expect(screen.getByLabelText("Message")).toHaveValue("Still here");
  const changes = fetchMock.mock.calls.filter(([url]) =>
    String(url).endsWith("/mood"),
  );
  expect(
    changes.map(([, init]) => [init?.method, JSON.parse(init?.body as string)]),
  ).toEqual([
    ["PATCH", { action: "reset", revision: 0 }],
    ["PATCH", { action: "disable", revision: 1 }],
    ["PATCH", { action: "enable", revision: 2 }],
  ]);
  expect(fetchMock.mock.calls.some(([url]) => url === "/chat")).toBe(false);
  await user.click(screen.getByRole("button", { name: "Send ↑" }));
  const request = fetchMock.mock.calls.find(([url]) => url === "/chat")!;
  expect(JSON.parse(request[1]?.body as string).session_revision).toBe(3);
});

test("a stale mood edit reloads the session and keeps the draft", async () => {
  const user = await openChat();
  await user.type(screen.getByLabelText("Message"), "Draft");
  await user.click(screen.getByText("Quiet"));
  conflict = true;
  await user.click(screen.getByLabelText("Adapt mood in this chat"));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Session changed.",
  );
  expect(screen.getByLabelText("Adapt mood in this chat")).toBeChecked();
  expect(screen.getByLabelText("Message")).toHaveValue("Draft");
});

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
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
    "GET /profiles": () => [{ id: "p", name: "Friends" }],
    "GET /profiles/p/preparation": () => status(),
    "GET /profiles/p/sessions": () => [],
    "POST /profiles/p/sessions": (body) => ({
      id: "s",
      title: body.title,
      revision: 0,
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

const composer = () => screen.findByPlaceholderText("Message Sara…");

test("the first message saves a chat and shows each text separately", async () => {
  render(<App />);
  await waitFor(async () => expect(await composer()).toBeEnabled());
  await userEvent.type(await composer(), "hey, kya haal?{Enter}");
  expect(await screen.findByText("arre yaar")).toHaveClass("bubble");
  expect(screen.getByText("kya hua 😂")).toHaveClass("bubble");
  expect(called("POST /profiles/p/sessions")[0].body.title).toBe(
    "hey, kya haal?",
  );
  expect(called("POST /chat")[0].body).toEqual({
    profile_id: "p",
    session_id: "s",
    session_revision: 0,
    message: "hey, kya haal?",
  });
  await userEvent.click(screen.getByText("Related messages"));
  expect(screen.getByText("Monal")).toBeInTheDocument();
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
  await userEvent.click(await screen.findByText("Delete chat"));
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
  await userEvent.upload(screen.getByLabelText("Transcript text file"), file);
  // jsdom treats a required file input as empty, so submit the form directly.
  fireEvent.submit(screen.getByText("Import transcript").closest("form")!);
  await userEvent.click(await screen.findByRole("radio", { name: /Sara/ }));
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

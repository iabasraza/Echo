import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import TimelinePanel from "./TimelinePanel";

const event = (id: string, mentioned_at: string | null, text: string) => ({
  id,
  status: "pending",
  uncertain: true,
  content: `Sara: ${text}`,
  conversation_title: "Learning export",
  mentioned_at,
  sources: [{ id: `m-${id}`, speaker: "Sara", text }],
});

const respond = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status });

afterEach(() => vi.unstubAllGlobals());

test("shows mention dates, separates undated events and links sources", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      respond({
        items: [
          event("a", "2026-02-03T18:00:00", "My exam was hard."),
          event("b", null, "Book the flight."),
        ],
        total: 2,
        undated_total: 1,
      }),
    ),
  );
  render(<TimelinePanel base="/profiles/p1" />);
  expect(await screen.findByText("Mentioned on 2026-02-03")).toBeTruthy();
  expect(screen.getByRole("heading", { name: "Date unknown" })).toBeTruthy();
  expect(screen.getAllByText("Source message")).toHaveLength(2);
  expect(screen.getByText("Book the flight.")).toBeTruthy();
  expect(screen.getAllByText("Sara")).toHaveLength(2);
});

test("pages through events", async () => {
  const fetcher = vi.fn(async (input: RequestInfo | URL) =>
    respond({
      items: [
        event(
          "a",
          "2026-02-03T18:00:00",
          String(input).includes("offset=20") ? "Second page." : "First page.",
        ),
      ],
      total: 21,
      undated_total: 0,
    }),
  );
  vi.stubGlobal("fetch", fetcher);
  render(<TimelinePanel base="/profiles/p1" />);
  await userEvent.click(
    await screen.findByRole("button", { name: "Later events" }),
  );
  expect(await screen.findByText("Second page.")).toBeTruthy();
});

test("explains an empty timeline and reports errors", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => respond({ items: [], total: 0, undated_total: 0 })),
  );
  const view = render(<TimelinePanel base="/profiles/p1" />);
  expect(await screen.findByText(/No events yet/)).toBeTruthy();
  view.unmount();
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => respond({ detail: "Profile not found" }, 404)),
  );
  render(<TimelinePanel base="/profiles/p2" />);
  expect((await screen.findByRole("alert")).textContent).toContain(
    "Profile not found",
  );
});

export interface Profile {
  id: string;
  name: string;
}
export interface Session {
  id: string;
  title: string;
  revision: number;
}
export interface Source {
  message_id: string | null;
  speaker: string | null;
  timestamp: string | null;
  quote: string;
}
export interface Turn {
  id: string;
  role: string;
  content: string;
  sources: Source[];
}
export interface Reply {
  answer: string;
  sources: Source[];
  session_revision: number;
}
export interface InitiateReply {
  session_id: string;
  session_title: string;
  session_revision: number;
  answer: string;
  sources: Source[];
}
export interface Message {
  id: string;
  speaker: string | null;
  text: string;
  timestamp: string | null;
  source_line_start: number;
  source_line_end: number;
  conversation_id: string;
}
export interface Conversation {
  id: string;
  title: string;
  message_count: number;
  transcript_format?: "whatsapp" | "speaker-labelled";
}
export interface PeopleChoice {
  conversation_id: string;
  user_speaker: string;
  target_speaker: string;
}
export interface AppSettings {
  provider: "openai" | "openai_compatible";
  base_url: string;
  model: string;
  api_key_set: boolean;
  model_configured: boolean;
  temperature: number;
  max_output_tokens: number;
  timeout_seconds: number;
  memory_passages: number;
  example_count: number;
  echo_memory: boolean;
  recent_turns: number;
  proactive_messages: boolean;
}
export interface Page<T> {
  items: T[];
  total: number;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public requestId?: string,
  ) {
    super(message);
  }
}
let accessToken = "";
export function setAccessToken(token: string) {
  accessToken = token.trim();
}

export async function api<T>(
  path: string,
  body?: unknown,
  method = body === undefined ? "GET" : "POST",
  signal?: AbortSignal,
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      cache: "no-store",
      signal,
      mode: "same-origin",
      redirect: "error",
      headers: {
        ...(body === undefined ? {} : { "Content-Type": "application/json" }),
        ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError")
      throw error;
    throw new ApiError(
      0,
      "Cannot reach Echo. Check that the backend is running on port 8001.",
    );
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    const message =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((item: { msg: string }) => item.msg).join("; ")
          : `Request failed (${response.status}).`;
    const reference = response.headers.get("X-Request-ID");
    throw new ApiError(
      response.status,
      message,
      reference && /^[a-f0-9]{32}$/.test(reference) ? reference : undefined,
    );
  }
  return data as T;
}

// Read every page so older messages and chats never silently disappear.
export async function allPages<T>(
  path: string,
  signal?: AbortSignal,
): Promise<T[]> {
  const result: T[] = [];
  for (let offset = 0; ; offset += 200) {
    const page = await api<Page<T>>(
      `${path}${path.includes("?") ? "&" : "?"}limit=200&offset=${offset}`,
      undefined,
      "GET",
      signal,
    );
    result.push(...page.items);
    if (result.length >= page.total || !page.items.length) return result;
  }
}
export async function allSessions(
  path: string,
  signal?: AbortSignal,
): Promise<Session[]> {
  const result: Session[] = [];
  for (let offset = 0; ; offset += 200) {
    const page = await api<Session[]>(
      `${path}?limit=200&offset=${offset}`,
      undefined,
      "GET",
      signal,
    );
    result.push(...page);
    if (page.length < 200) return result;
  }
}

export const errorText = (error: unknown) =>
  error instanceof ApiError && error.requestId
    ? `${error.message} Request reference: ${error.requestId}`
    : error instanceof Error
      ? error.message
      : "Something went wrong. Try again.";

import type { Mood, Turn } from "./api";

export const neutralMood: Mood = {
  enabled: true,
  energy: 0,
  playfulness: 0,
  updated_at: null,
};

export interface TemporaryContext {
  memory_version?: string;
  previous_kind?: string | null;
}

export interface TemporaryReply extends Omit<Turn, "role" | "id" | "content"> {
  answer: string;
  mood: Mood;
  temporary_context: TemporaryContext;
}

// Keep only visible turns. The API also returns retrieval results and profile
// settings, which must never become conversation history.
export function appendExchange(
  turns: Turn[],
  message: string,
  reply: TemporaryReply,
): Turn[] {
  const id = crypto.randomUUID();
  return [
    ...turns.slice(-6),
    {
      id: id + "-user",
      role: "user",
      content: message,
      citations: [],
      live_citations: [],
      follow_up_question: null,
      status: null,
    },
    {
      id,
      role: "assistant",
      content: reply.answer,
      status: reply.status,
      citations: reply.citations,
      live_citations: reply.live_citations,
      follow_up_question: reply.follow_up_question,
      persona: reply.persona,
      conversational_length: reply.conversational_length,
      reply_example_sources: reply.reply_example_sources,
      reply_examples: reply.reply_examples,
    },
  ];
}

export function recentTurns(turns: Turn[]) {
  const history = [];
  let remaining = 4000;
  for (const turn of turns.slice(-8).reverse()) {
    const text = [turn.content, turn.follow_up_question]
      .filter(Boolean)
      .join("\n");
    const chars = Array.from(text).slice(0, 1000);
    if (chars.length > remaining) break;
    history.unshift({ role: turn.role, content: chars.join("") });
    remaining -= chars.length;
  }
  return history;
}

import { API_BASE_URL, apiClient } from "./api";

/**
 * Agent transport.
 *
 * Streaming uses fetch + ReadableStream rather than EventSource, because the
 * backend needs a POST body and an Authorization header. If streaming is
 * unavailable for any reason (503, network, unparseable stream), we fall back
 * to the classic POST /agent/chat/ and deliver the whole answer at once, so
 * the panel keeps working against older backends.
 */

export interface ChatRequest {
  message: string;
  conversation_id?: string | null;
  current_page?: string;
  current_media_hash?: string | null;
}

export interface ChatDone {
  conversation_id: string;
  message: string;
  navigate_to?: string;
}

export interface StreamHandlers {
  onToolCall?: (name: string) => void;
  onNavigate?: (path: string) => void;
  onToken?: (text: string) => void;
  onDone: (payload: ChatDone) => void;
  onError: (error: AgentError) => void;
}

export interface AgentError {
  kind: "unconfigured" | "auth" | "notfound" | "network" | "server";
  message: string;
}

export interface ConversationSummary {
  conversation_id: string;
  title: string | null;
  created_date: string;
  message_count: number;
}

export interface HistoryMessage {
  role: "user" | "assistant" | "system";
  content: string;
  created_date: string;
}

const errorFor = (status: number, fallback: string): AgentError => {
  if (status === 503) {
    return { kind: "unconfigured", message: "agent.errors.unconfigured" };
  }
  if (status === 401 || status === 403) {
    return { kind: "auth", message: "agent.errors.auth" };
  }
  if (status === 404) {
    return { kind: "notfound", message: "agent.errors.notfound" };
  }
  if (status === 0) {
    return { kind: "network", message: "agent.errors.network" };
  }
  return { kind: "server", message: fallback };
};

export async function fetchConversations(): Promise<ConversationSummary[]> {
  const data = await apiClient.get<{ conversations: ConversationSummary[] }>(
    "/agent/history/",
    { _skipHiddenParam: true },
  );
  return data.conversations ?? [];
}

export async function fetchConversation(
  conversationId: string,
): Promise<HistoryMessage[]> {
  const data = await apiClient.get<{ messages: HistoryMessage[] }>(
    `/agent/history/${conversationId}/`,
    { _skipHiddenParam: true },
  );
  return data.messages ?? [];
}

/** Non-streaming path, also used as the streaming fallback. */
async function sendBlocking(
  body: ChatRequest,
  handlers: StreamHandlers,
): Promise<void> {
  try {
    const data = await apiClient.post<ChatDone>("/agent/chat/", body);
    if (data.navigate_to) {
      handlers.onNavigate?.(data.navigate_to);
    }
    handlers.onDone(data);
  } catch (error) {
    const message = error instanceof Error ? error.message : "Request failed";
    // apiClient normalises errors to messages; map the ones we can detect.
    const kind: AgentError["kind"] = /not configured/i.test(message)
      ? "unconfigured"
      : /network/i.test(message)
        ? "network"
        : /authentication/i.test(message)
          ? "auth"
          : "server";
    handlers.onError({ kind, message });
  }
}

/**
 * Stream a chat turn. Returns an abort function.
 *
 * Event order from the backend: tool_call* -> navigate? -> token* -> done.
 */
export function streamChat(
  body: ChatRequest,
  handlers: StreamHandlers,
): () => void {
  const controller = new AbortController();

  const run = async () => {
    let response: Response;
    try {
      response = await fetch(`${API_BASE_URL}/agent/chat/stream/`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${apiClient.getAccessToken() ?? ""}`,
        },
        body: JSON.stringify(body),
        signal: controller.signal,
      });
    } catch {
      if (controller.signal.aborted) return;
      await sendBlocking(body, handlers);
      return;
    }

    if (response.status === 503) {
      handlers.onError(errorFor(503, "agent.errors.unconfigured"));
      return;
    }
    if (!response.ok || !response.body) {
      // 404 means this backend has no streaming endpoint: fall back silently.
      if (response.status === 404) {
        await sendBlocking(body, handlers);
        return;
      }
      handlers.onError(errorFor(response.status, "agent.errors.server"));
      return;
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let sawDone = false;

    const dispatch = (eventName: string, raw: string) => {
      let payload: Record<string, unknown> = {};
      if (raw) {
        try {
          payload = JSON.parse(raw) as Record<string, unknown>;
        } catch {
          return;
        }
      }
      switch (eventName) {
        case "tool_call":
          handlers.onToolCall?.(String(payload.name ?? ""));
          break;
        case "navigate":
          if (payload.path) handlers.onNavigate?.(String(payload.path));
          break;
        case "token":
          if (typeof payload.text === "string") handlers.onToken?.(payload.text);
          break;
        case "done":
          sawDone = true;
          handlers.onDone({
            conversation_id: String(payload.conversation_id ?? ""),
            message: String(payload.message ?? ""),
            navigate_to: payload.navigate_to
              ? String(payload.navigate_to)
              : undefined,
          });
          break;
        case "error":
          handlers.onError({
            kind: "server",
            message: String(payload.error ?? "agent.errors.server"),
          });
          break;
      }
    };

    const flush = (chunk: string) => {
      // One SSE frame: `event: <name>` plus one or more `data:` lines.
      let eventName = "message";
      const dataLines: string[] = [];
      for (const line of chunk.split("\n")) {
        if (line.startsWith("event:")) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trim());
        }
      }
      if (dataLines.length || eventName !== "message") {
        dispatch(eventName, dataLines.join("\n"));
      }
    };

    try {
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let boundary = buffer.indexOf("\n\n");
        while (boundary !== -1) {
          flush(buffer.slice(0, boundary));
          buffer = buffer.slice(boundary + 2);
          boundary = buffer.indexOf("\n\n");
        }
      }
      if (buffer.trim()) flush(buffer);
      if (!sawDone) {
        handlers.onError(errorFor(0, "agent.errors.network"));
      }
    } catch {
      if (controller.signal.aborted) return;
      handlers.onError(errorFor(0, "agent.errors.network"));
    }
  };

  void run();
  return () => controller.abort();
}

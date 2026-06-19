import type {
  IdentifiedItem,
  ProductMatch,
  IdentifyRequest,
  ProgressStage,
} from "../types";

// ---------------------------------------------------------------------------
// Public handler interface
// ---------------------------------------------------------------------------

export interface IdentifyStreamHandlers {
  onProgress?: (stage: ProgressStage) => void;
  onIdentified?: (item: IdentifiedItem) => void;
  onProduct?: (product: ProductMatch, index: number) => void;
  onDone?: (count: number) => void;
  onNoItem?: () => void;
  onError?: (error: string, message: string, retryable: boolean) => void;
}

export interface IdentifyStreamHandle {
  /** Abort the in-flight request and close the stream. */
  abort: () => void;
}

// ---------------------------------------------------------------------------
// Module-level state: tracks the current in-flight stream so a new call
// automatically cancels a previous one.
// ---------------------------------------------------------------------------

let activeController: AbortController | null = null;

// ---------------------------------------------------------------------------
// SSE line parser
// ---------------------------------------------------------------------------

/**
 * Parses a raw text/event-stream chunk buffer into discrete events.
 *
 * SSE frames are delimited by a blank line (`\n\n`). Within a frame the
 * relevant fields are `event:` and `data:`. We accumulate partial frames
 * across chunks so that a frame split across two `reader.read()` calls is
 * handled correctly.
 */
function createSSEParser(onEvent: (eventType: string, data: string) => void) {
  let buffer = "";

  return {
    feed(chunk: string) {
      buffer += chunk;

      // Split on double-newline (the SSE frame boundary).  We keep
      // splitting until no complete frame remains in the buffer.
      let boundary: number;
      while ((boundary = buffer.indexOf("\n\n")) !== -1) {
        const rawFrame = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);

        let eventType = "message"; // SSE default
        let data = "";

        for (const line of rawFrame.split("\n")) {
          if (line.startsWith("event:")) {
            eventType = line.slice("event:".length).trim();
          } else if (line.startsWith("data:")) {
            // Per the SSE spec, if there are multiple `data:` lines they
            // are joined with newlines.  In practice the server sends one
            // `data:` line per frame, but we handle both cases.
            const value = line.slice("data:".length).trim();
            data = data ? `${data}\n${value}` : value;
          }
          // Ignore `id:`, `retry:`, comments (`:…`), and unknown fields.
        }

        if (data) {
          onEvent(eventType, data);
        }
      }
    },

    /** Flush any remaining partial frame (server closed without trailing blank line). */
    flush() {
      if (!buffer.trim()) return;

      let eventType = "message";
      let data = "";

      for (const line of buffer.split("\n")) {
        if (line.startsWith("event:")) {
          eventType = line.slice("event:".length).trim();
        } else if (line.startsWith("data:")) {
          data = data
            ? `${data}\n${line.slice("data:".length).trim()}`
            : line.slice("data:".length).trim();
        }
      }

      buffer = "";

      if (data) {
        onEvent(eventType, data);
      }
    },
  };
}

// ---------------------------------------------------------------------------
// Core stream opener
// ---------------------------------------------------------------------------

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "";

export function openIdentifyStream(
  req: IdentifyRequest,
  handlers: IdentifyStreamHandlers = {},
): IdentifyStreamHandle {
  // Abort any previous in-flight stream.
  if (activeController) {
    activeController.abort();
    activeController = null;
  }

  const controller = new AbortController();
  activeController = controller;

  // Provide no-op fallbacks so the dispatch logic stays clean.
  const onProgress = handlers.onProgress ?? ((s) => console.debug("[sse] progress:", s));
  const onIdentified = handlers.onIdentified ?? ((i) => console.debug("[sse] identified:", i));
  const onProduct = handlers.onProduct ?? ((p, idx) => console.debug("[sse] product:", idx, p));
  const onDone = handlers.onDone ?? ((c) => console.debug("[sse] done, count:", c));
  const onNoItem = handlers.onNoItem ?? (() => console.debug("[sse] no_item"));
  const onError = handlers.onError ?? ((e, m, r) => console.debug("[sse] error:", e, m, r));

  let receivedDone = false;

  // Dispatch a parsed SSE event to the appropriate handler.
  function dispatch(eventType: string, rawData: string) {
    try {
      const data = JSON.parse(rawData);

      switch (eventType) {
        case "progress":
          onProgress(data.stage as ProgressStage);
          break;
        case "identified":
          onIdentified(data as IdentifiedItem);
          break;
        case "product": {
          const { index, ...rest } = data;
          onProduct(rest as ProductMatch, index as number);
          break;
        }
        case "done":
          receivedDone = true;
          onDone(data.count as number);
          break;
        case "no_item":
          receivedDone = true; // treat as terminal
          onNoItem();
          break;
        case "error":
          receivedDone = true; // treat as terminal
          onError(
            data.error as string,
            data.message as string,
            Boolean(data.retryable),
          );
          break;
        default:
          console.debug("[sse] unknown event type:", eventType, data);
      }
    } catch (err) {
      console.error("[sse] failed to parse event data:", eventType, rawData, err);
      onError("parse_error", "Failed to parse SSE event data", false);
    }
  }

  // Fire-and-forget async IIFE – errors are caught internally.
  (async () => {
    let response: Response;
    try {
      response = await fetch(`${API_BASE}/api/identify`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(req),
        signal: controller.signal,
      });
    } catch (err: unknown) {
      // AbortError is expected when the user cancels.
      if (controller.signal.aborted) return;
      onError(
        "network_error",
        err instanceof Error ? err.message : "Network request failed",
        true,
      );
      return;
    }

    if (!response.ok) {
      // Try to parse an error body; fall back to status text.
      let errMsg = response.statusText;
      try {
        const body = await response.json();
        errMsg = body.message ?? body.error ?? errMsg;
      } catch {
        /* ignore parse failure */
      }
      onError(
        "http_error",
        `HTTP ${response.status}: ${errMsg}`,
        response.status >= 500,
      );
      return;
    }

    const body = response.body;
    if (!body) {
      onError("stream_error", "Response body is null", true);
      return;
    }

    const parser = createSSEParser(dispatch);
    const reader = body.pipeThrough(new TextDecoderStream()).getReader();

    try {
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        parser.feed(value);
      }

      // Flush any remaining partial frame.
      parser.flush();

      // If the server closed the stream without sending a terminal event
      // (done / no_item / error), surface that to the caller.
      if (!receivedDone && !controller.signal.aborted) {
        onError(
          "stream_closed",
          "Server closed the stream before sending a terminal event",
          true,
        );
      }
    } catch (err: unknown) {
      if (controller.signal.aborted) return;
      onError(
        "stream_error",
        err instanceof Error ? err.message : "Stream reading failed",
        true,
      );
    } finally {
      // Clean up module-level reference if this is still the active stream.
      if (activeController === controller) {
        activeController = null;
      }
    }
  })();

  return {
    abort() {
      controller.abort();
      if (activeController === controller) {
        activeController = null;
      }
    },
  };
}

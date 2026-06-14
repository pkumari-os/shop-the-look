import type { ApiError, IdentifyRequest, UploadResponse } from "../types";

const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "";
const DEFAULT_TIMEOUT_MS = 30_000;

export class NetworkError extends Error {
  constructor(
    public readonly status: number,
    public readonly apiError: ApiError | null,
    message: string
  ) {
    super(message);
    this.name = "NetworkError";
  }
}

async function parseApiError(res: Response): Promise<ApiError | null> {
  try {
    const body = await res.json();
    if (body && typeof body.error === "string" && typeof body.message === "string") {
      return {
        error: body.error,
        message: body.message,
        retryable: Boolean(body.retryable),
        requestId: String(body.requestId ?? ""),
      };
    }
  } catch {
    /* not JSON */
  }
  return null;
}

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const apiError = await parseApiError(res);
    const message = apiError?.message ?? `HTTP ${res.status}`;
    throw new NetworkError(res.status, apiError, message);
  }
  return res.json() as Promise<T>;
}

function fetchWithTimeout(
  url: string,
  init: RequestInit,
  timeoutMs = DEFAULT_TIMEOUT_MS
): Promise<Response> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  const signal = init.signal
    ? AbortSignal.any([init.signal, controller.signal])
    : controller.signal;

  return fetch(url, { ...init, signal }).finally(() => clearTimeout(timer));
}

export async function postUpload(file: File, signal?: AbortSignal): Promise<UploadResponse> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetchWithTimeout(`${BASE_URL}/api/upload`, {
    method: "POST",
    body: form,
    signal,
  });
  return handleResponse<UploadResponse>(res);
}

export function postIdentify(
  req: IdentifyRequest,
  signal: AbortSignal
): Promise<Response> {
  return fetchWithTimeout(
    `${BASE_URL}/api/identify`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(req),
      signal,
    },
    120_000
  );
}

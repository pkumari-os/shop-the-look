import type { IdentifyRequest, UploadResponse } from "../types";

const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "";

export class NetworkError extends Error {
  constructor(
    public readonly status: number,
    public readonly body: unknown,
    message: string
  ) {
    super(message);
    this.name = "NetworkError";
  }
}

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let body: unknown;
    try {
      body = await res.json();
    } catch {
      body = null;
    }
    throw new NetworkError(res.status, body, `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export async function postUpload(file: File): Promise<UploadResponse> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${BASE_URL}/api/upload`, {
    method: "POST",
    body: form,
  });
  return handleResponse<UploadResponse>(res);
}

export function postIdentify(
  req: IdentifyRequest,
  signal: AbortSignal
): Promise<Response> {
  return fetch(`${BASE_URL}/api/identify`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req),
    signal,
  });
}

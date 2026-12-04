import { ApiError, Unauthenticated } from "./errors";

const BASE = "/api/v1";
const CSRF_HEADER = "X-Requested-With";
const CSRF_VALUE = "velkgram";

export type Query = Record<string, string | number | boolean | readonly string[] | null | undefined>;

/** A query string: arrays repeat the key (`store=a&store=b`); null, undefined and "" are left out. */
export function queryString(query: Query): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value === null || value === undefined || value === "") continue;
    if (typeof value === "object") {
      for (const item of value) params.append(key, item);
    } else {
      params.append(key, String(value));
    }
  }
  const text = params.toString();
  return text ? `?${text}` : "";
}

interface Options {
  query?: Query;
  body?: unknown;
  signal?: AbortSignal;
}

async function request<T>(method: string, path: string, options: Options = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  const init: RequestInit = { method, headers, credentials: "same-origin", signal: options.signal };
  if (method !== "GET") headers[CSRF_HEADER] = CSRF_VALUE;
  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(options.body);
  }
  const response = await fetch(`${BASE}${path}${queryString(options.query ?? {})}`, init);
  if (response.ok) {
    return (response.status === 204 ? undefined : await response.json()) as T;
  }
  throw await toError(response);
}

async function toError(response: Response): Promise<ApiError> {
  let payload: unknown;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }
  const error = (payload as { error?: { code?: string; message?: string; fields?: object } } | null)
    ?.error;
  const message = error?.message ?? "Algo deu errado";
  if (response.status === 401) return new Unauthenticated(message);
  return new ApiError(
    response.status,
    error?.code ?? "error",
    message,
    (error?.fields as Record<string, string> | undefined) ?? {},
  );
}

export const api = {
  get: <T>(path: string, options?: Omit<Options, "body">) => request<T>("GET", path, options),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, { body }),
  put: <T>(path: string, body?: unknown) => request<T>("PUT", path, { body }),
  delete: <T>(path: string) => request<T>("DELETE", path),
};

/**
 * Typed fetch client for the Basira backend.
 *
 * In dev the app is served same-origin and Next rewrites proxy /api/* to the
 * backend; NEXT_PUBLIC_API_URL overrides the base for split deployments.
 */

import type { SessionUser } from "./types";

const TOKEN_KEY = "basira_token";
const USER_KEY = "basira_user";

export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;

  constructor(status: number, detail: string) {
    super(detail || `Request failed (${status})`);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export function apiBase(): string {
  const base = process.env.NEXT_PUBLIC_API_URL;
  return base ? base.replace(/\/+$/, "") : "";
}

// ---------------------------------------------------------------------------
// Session storage (guarded — safe during SSR/prerender)
// ---------------------------------------------------------------------------

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function getUser(): SessionUser | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(USER_KEY);
    return raw ? (JSON.parse(raw) as SessionUser) : null;
  } catch {
    return null;
  }
}

export function setSession(token: string, user: SessionUser): void {
  try {
    window.localStorage.setItem(TOKEN_KEY, token);
    window.localStorage.setItem(USER_KEY, JSON.stringify(user));
  } catch {
    // storage unavailable (private mode etc.) — session lives for the page only
  }
}

export function clearSession(): void {
  try {
    window.localStorage.removeItem(TOKEN_KEY);
    window.localStorage.removeItem(USER_KEY);
  } catch {
    // ignore
  }
}

// ---------------------------------------------------------------------------
// Request core
// ---------------------------------------------------------------------------

export type Query = Record<string, string | number | boolean | null | undefined>;

interface RequestOptions {
  method?: string;
  body?: unknown;
  formData?: FormData;
  query?: Query;
}

function buildUrl(path: string, query?: Query): string {
  let url = `${apiBase()}/api/v1${path}`;
  if (query) {
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(query)) {
      if (value !== undefined && value !== null && value !== "") {
        params.set(key, String(value));
      }
    }
    const qs = params.toString();
    if (qs) url += `?${qs}`;
  }
  return url;
}

async function request<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = {};
  const token = getToken();
  if (token) headers["Authorization"] = `Bearer ${token}`;

  let body: BodyInit | undefined;
  if (opts.formData) {
    body = opts.formData;
  } else if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.body);
  }

  let res: Response;
  try {
    res = await fetch(buildUrl(path, opts.query), {
      method: opts.method ?? "GET",
      headers,
      body,
    });
  } catch {
    throw new ApiError(0, "Cannot reach the server. Is the backend running?");
  }

  if (res.status === 401) {
    clearSession();
    if (
      typeof window !== "undefined" &&
      !window.location.pathname.startsWith("/login")
    ) {
      window.location.href = "/login";
    }
    throw new ApiError(401, "Your session has expired. Please sign in again.");
  }

  if (!res.ok) {
    let detail = res.statusText || `HTTP ${res.status}`;
    try {
      const data: unknown = await res.json();
      if (data && typeof data === "object") {
        const d = (data as { detail?: unknown; message?: unknown }).detail ??
          (data as { message?: unknown }).message;
        if (typeof d === "string") detail = d;
        else if (d !== undefined) detail = JSON.stringify(d);
      }
    } catch {
      // non-JSON error body — keep statusText
    }
    throw new ApiError(res.status, detail);
  }

  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const api = {
  get<T>(path: string, query?: Query): Promise<T> {
    return request<T>(path, { query });
  },
  post<T>(path: string, body?: unknown): Promise<T> {
    return request<T>(path, { method: "POST", body });
  },
  put<T>(path: string, body?: unknown): Promise<T> {
    return request<T>(path, { method: "PUT", body });
  },
  patch<T>(path: string, body?: unknown): Promise<T> {
    return request<T>(path, { method: "PATCH", body });
  },
  del<T>(path: string, query?: Query): Promise<T> {
    return request<T>(path, { method: "DELETE", query });
  },
  /** Multipart upload — the backend expects the field name "file". */
  upload<T>(path: string, file: File, field = "file"): Promise<T> {
    const formData = new FormData();
    formData.append(field, file);
    return request<T>(path, { method: "POST", formData });
  },
};

/**
 * Append ?token= to a backend URL so plain <img>/<a> elements (which cannot
 * set an Authorization header) can fetch protected assets and PDFs.
 */
export function withToken(url: string | null | undefined): string {
  if (!url) return "";
  const full = url.startsWith("/") ? `${apiBase()}${url}` : url;
  const token = getToken();
  if (!token) return full;
  const sep = full.includes("?") ? "&" : "?";
  return `${full}${sep}token=${encodeURIComponent(token)}`;
}

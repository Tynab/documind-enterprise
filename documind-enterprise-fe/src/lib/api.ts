const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1"
).replace(/\/+$/, "");

const TOKEN_KEY = "documind_access_token";

/** Fired when the API rejects the stored token, so the app can sign out. */
export const UNAUTHORIZED_EVENT = "documind:unauthorized";

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

const FALLBACK_MESSAGE = "Không thể hoàn thành yêu cầu.";

const STATUS_MESSAGES: Record<number, string> = {
  413: "Tệp hoặc dữ liệu gửi lên quá lớn.",
  429: "Bạn thao tác quá nhanh. Vui lòng thử lại sau ít phút.",
  502: "Máy chủ đang gặp sự cố. Vui lòng thử lại sau.",
  503: "Dịch vụ tạm thời không khả dụng. Vui lòng thử lại sau.",
};

/**
 * FastAPI returns `detail` as a string for HTTPException but as a list of
 * `{loc, msg}` objects for validation errors. Rendering the list directly
 * crashes React, so always reduce it to one readable string.
 */
export function errorMessageFromPayload(payload: unknown, status = 0): string {
  const detail =
    payload && typeof payload === "object" && "detail" in payload
      ? (payload as { detail: unknown }).detail
      : undefined;

  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => {
        if (typeof item === "string") return item;
        if (item && typeof item === "object" && "msg" in item) {
          const message = String((item as { msg: unknown }).msg).replace(/^Value error, /, "");
          const location = (item as { loc?: unknown }).loc;
          const field = Array.isArray(location) ? location.at(-1) : undefined;
          return typeof field === "string" && field !== "body"
            ? `${field}: ${message}`
            : message;
        }
        return "";
      })
      .filter(Boolean);
    if (messages.length) return messages.join("; ");
  }
  return STATUS_MESSAGES[status] ?? FALLBACK_MESSAGE;
}

export function getToken() {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string | null) {
  if (typeof window === "undefined") return;
  if (token) {
    window.localStorage.setItem(TOKEN_KEY, token);
  } else {
    window.localStorage.removeItem(TOKEN_KEY);
  }
}

export async function apiFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers = new Headers(options.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (options.body && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...options,
      headers,
      cache: "no-store",
    });
  } catch {
    throw new ApiError("Không thể kết nối máy chủ. Hãy kiểm tra mạng và thử lại.", 0);
  }

  if (!response.ok) {
    let payload: unknown = null;
    try {
      payload = await response.json();
    } catch {
      // Keep the status-based fallback message.
    }
    // An expired or revoked session: sign out everywhere, except for the login
    // request itself, whose 401 just means a wrong password.
    if (response.status === 401 && token && !path.startsWith("/auth/login")) {
      setToken(null);
      if (typeof window !== "undefined") {
        window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
      }
    }
    throw new ApiError(errorMessageFromPayload(payload, response.status), response.status);
  }

  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export function getErrorMessage(error: unknown, fallback = FALLBACK_MESSAGE) {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

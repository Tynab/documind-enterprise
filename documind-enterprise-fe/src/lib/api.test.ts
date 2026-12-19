import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, apiFetch, errorMessageFromPayload, getErrorMessage, UNAUTHORIZED_EVENT } from "./api";

describe("errorMessageFromPayload", () => {
  it("keeps a plain string detail", () => {
    expect(errorMessageFromPayload({ detail: "Email đã được sử dụng." }, 409)).toBe(
      "Email đã được sử dụng.",
    );
  });

  it("turns FastAPI validation lists into one string", () => {
    const payload = {
      detail: [
        { loc: ["body", "password"], msg: "Mật khẩu phải có ít nhất 8 ký tự" },
        { loc: ["body"], msg: "Value error, Dữ liệu không hợp lệ" },
      ],
    };
    expect(errorMessageFromPayload(payload, 422)).toBe(
      "Mật khẩu phải có ít nhất 8 ký tự; Dữ liệu không hợp lệ",
    );
  });

  it("falls back to a message for the status", () => {
    expect(errorMessageFromPayload(null, 429)).toMatch(/quá nhanh/);
    expect(errorMessageFromPayload({ detail: { odd: true } }, 500)).toBe(
      "Không thể hoàn thành yêu cầu.",
    );
  });
});

describe("apiFetch", () => {
  const storage = new Map<string, string>();
  const events: string[] = [];

  function installWindow() {
    vi.stubGlobal("window", {
      localStorage: {
        getItem: (key: string) => storage.get(key) ?? null,
        setItem: (key: string, value: string) => storage.set(key, value),
        removeItem: (key: string) => storage.delete(key),
      },
      dispatchEvent: (event: Event) => {
        events.push(event.type);
        return true;
      },
    });
  }

  afterEach(() => {
    vi.unstubAllGlobals();
    storage.clear();
    events.length = 0;
  });

  it("clears the session and signals sign-out on 401", async () => {
    installWindow();
    storage.set("documind_access_token", "expired");
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify({ detail: "Hết hạn" }), { status: 401 })),
    );

    await expect(apiFetch("/auth/me")).rejects.toMatchObject({ status: 401, message: "Hết hạn" });
    expect(storage.has("documind_access_token")).toBe(false);
    expect(events).toEqual([UNAUTHORIZED_EVENT]);
  });

  it("signs out on 401 even when this tab sent no token (signed out elsewhere)", async () => {
    installWindow();
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 401 })));
    await expect(apiFetch("/documents")).rejects.toMatchObject({ status: 401 });
    expect(events).toEqual([UNAUTHORIZED_EVENT]);
  });

  it("keeps the session on temporary server errors", async () => {
    installWindow();
    storage.set("documind_access_token", "valid");
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 503 })));
    await expect(apiFetch("/auth/me")).rejects.toMatchObject({ status: 503 });
    expect(storage.get("documind_access_token")).toBe("valid");
    expect(events).toEqual([]);
  });

  it("does not sign out on a failed login", async () => {
    installWindow();
    storage.set("documind_access_token", "still-valid");
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 401 })));

    await expect(apiFetch("/auth/login", { method: "POST", body: "{}" })).rejects.toBeInstanceOf(
      ApiError,
    );
    expect(storage.get("documind_access_token")).toBe("still-valid");
    expect(events).toEqual([]);
  });

  it("reports network failures as ApiError", async () => {
    installWindow();
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("Failed to fetch"))));
    const error = await apiFetch("/documents").catch((caught) => caught);
    expect(error).toBeInstanceOf(ApiError);
    expect(getErrorMessage(error)).toMatch(/kết nối máy chủ/);
  });

  it("sends the bearer token and JSON content type", async () => {
    installWindow();
    storage.set("documind_access_token", "abc");
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ ok: 1 }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(apiFetch("/x", { method: "POST", body: "{}" })).resolves.toEqual({ ok: 1 });
    const headers = (fetchMock.mock.calls[0] as unknown as [string, RequestInit])[1]
      .headers as Headers;
    expect(headers.get("Authorization")).toBe("Bearer abc");
    expect(headers.get("Content-Type")).toBe("application/json");
  });
});

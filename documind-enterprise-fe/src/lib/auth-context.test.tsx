// @vitest-environment jsdom
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AuthProvider, useAuth } from "./auth-context";

const replace = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace, push: vi.fn() }) }));

const profile = {
  id: "u1",
  email: "finance@documind.vn",
  full_name: "Nguyễn Minh Tài",
  role: "manager",
  department: null,
};

function Probe() {
  const { user, loading, connectionError } = useAuth();
  if (loading) return <p>loading</p>;
  if (connectionError) return <p>error: {connectionError}</p>;
  return <p>user: {user?.email ?? "none"}</p>;
}

function respond(status: number, body: unknown = {}) {
  return vi.fn(async () => new Response(JSON.stringify(body), { status }));
}

describe("AuthProvider", () => {
  beforeEach(() => {
    window.localStorage.clear();
    replace.mockClear();
  });
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("restores the session from the stored token", async () => {
    window.localStorage.setItem("documind_access_token", "t1");
    vi.stubGlobal("fetch", respond(200, profile));
    render(<AuthProvider><Probe /></AuthProvider>);
    expect(await screen.findByText("user: finance@documind.vn")).toBeTruthy();
  });

  it("keeps the token when the server is temporarily down", async () => {
    window.localStorage.setItem("documind_access_token", "t1");
    vi.stubGlobal("fetch", respond(503));
    render(<AuthProvider><Probe /></AuthProvider>);
    expect(await screen.findByText(/^error:/)).toBeTruthy();
    expect(window.localStorage.getItem("documind_access_token")).toBe("t1");
  });

  it("drops a rejected token", async () => {
    window.localStorage.setItem("documind_access_token", "expired");
    vi.stubGlobal("fetch", respond(401, { detail: "Hết hạn" }));
    render(<AuthProvider><Probe /></AuthProvider>);
    expect(await screen.findByText("user: none")).toBeTruthy();
    expect(window.localStorage.getItem("documind_access_token")).toBeNull();
  });

  it("signs this tab out when another tab signs out", async () => {
    window.localStorage.setItem("documind_access_token", "t1");
    vi.stubGlobal("fetch", respond(200, profile));
    render(<AuthProvider><Probe /></AuthProvider>);
    await screen.findByText("user: finance@documind.vn");

    window.localStorage.removeItem("documind_access_token");
    act(() => {
      window.dispatchEvent(new StorageEvent("storage", { key: "documind_access_token" }));
    });
    await waitFor(() => expect(screen.getByText("user: none")).toBeTruthy());
    expect(replace).toHaveBeenCalledWith("/login");
  });
});

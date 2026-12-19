import { describe, expect, it } from "vitest";

import { loginPathFor, safeNextPath } from "./navigation";

describe("safeNextPath", () => {
  it("allows same-site paths with their query", () => {
    expect(safeNextPath("?next=%2Fdocuments%3Fsearch%3Dabc")).toBe("/documents?search=abc");
  });

  it.each([
    "?next=https://evil.example",
    "?next=//evil.example",
    "?next=/%5Cevil.example",
    "?next=/%09/evil.example",
    "?next=/.//evil.example/x",
    "?next=/a/..//evil.example",
    "?next=/%2e//evil.example",
    "?next=/login",
    "?next=documents",
    "",
  ])("falls back for %s", (search) => {
    expect(safeNextPath(search)).toBe("/dashboard");
  });
});

describe("loginPathFor", () => {
  it("remembers the current page", () => {
    expect(loginPathFor("/documents", "?search=a b")).toBe(
      "/login?next=%2Fdocuments%3Fsearch%3Da%20b",
    );
    expect(loginPathFor("/")).toBe("/login");
    expect(loginPathFor("/login", "?next=/x")).toBe("/login");
  });
});

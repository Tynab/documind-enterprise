import { describe, expect, it } from "vitest";

import { formatBytes, formatDate, formatToday } from "./format";
import { canManageDocument } from "./permissions";
import type { DocumentRecord, User } from "./types";

describe("format", () => {
  it("keeps plain dates on their calendar day", () => {
    expect(formatDate("2026-05-01")).toBe("01/05/2026");
    expect(formatDate(null)).toBe("—");
    expect(formatDate("not a date")).toBe("—");
  });

  it("formats sizes", () => {
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(1536)).toBe("1.5 KB");
    expect(formatBytes(Number.NaN)).toBe("—");
  });

  it("names the real weekday", () => {
    expect(formatToday(new Date(2026, 11, 19))).toMatch(/^Thứ Bảy, 19 tháng 12$/);
  });
});

describe("canManageDocument", () => {
  const finance = { id: "d1", code: "FIN", name: "Tài chính", color: "#000" };
  const hr = { id: "d2", code: "HR", name: "Nhân sự", color: "#000" };
  const owner: User = { id: "u1", email: "a@x.vn", full_name: "A", role: "employee", department: finance };
  const doc = { owner, department: finance } as unknown as DocumentRecord;

  it("matches the backend rules the client can see", () => {
    expect(canManageDocument(owner, doc)).toBe(true);
    expect(canManageDocument({ ...owner, id: "u2" }, doc)).toBe(false);
    expect(canManageDocument({ ...owner, id: "u3", role: "manager" }, doc)).toBe(true);
    expect(
      canManageDocument({ ...owner, id: "u4", role: "manager", department: hr }, doc),
    ).toBe(false);
    expect(canManageDocument({ ...owner, id: "u5", role: "admin", department: null }, doc)).toBe(
      true,
    );
  });
});

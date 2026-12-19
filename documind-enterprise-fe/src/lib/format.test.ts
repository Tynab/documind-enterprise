import { describe, expect, it } from "vitest";

import { formatBytes, formatDate, formatToday } from "./format";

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

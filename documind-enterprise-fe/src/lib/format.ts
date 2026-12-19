const DATE_ONLY = /^\d{4}-\d{2}-\d{2}$/;

export const formatDate = (value?: string | null) => {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat("vi-VN", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    // A plain date ("2026-05-01") is midnight UTC; keep it on the same day
    // whatever the reader's time zone.
    ...(DATE_ONLY.test(value) ? { timeZone: "UTC" } : {}),
  }).format(date);
};

/** "Thứ Sáu, 19 tháng 12" for the greeting, from the reader's own clock. */
export const formatToday = (now: Date = new Date()) => {
  const text = new Intl.DateTimeFormat("vi-VN", {
    weekday: "long",
    day: "numeric",
    month: "long",
  }).format(now);
  return text.charAt(0).toUpperCase() + text.slice(1);
};

export const formatDateTime = (value?: string | null) => {
  if (!value) return "—";
  if (Number.isNaN(new Date(value).getTime())) return "—";
  return new Intl.DateTimeFormat("vi-VN", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
};

export const formatBytes = (bytes: number) => {
  if (!Number.isFinite(bytes) || bytes < 0) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
};

export const roleLabel: Record<string, string> = {
  admin: "Quản trị hệ thống",
  manager: "Quản lý phòng ban",
  employee: "Nhân viên",
};

export const documentTypeLabel: Record<string, string> = {
  incoming: "Công văn đến",
  outgoing: "Công văn đi",
  policy: "Quy định / chính sách",
  contract: "Hợp đồng",
  report: "Báo cáo",
  other: "Tài liệu khác",
};

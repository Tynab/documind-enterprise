/**
 * Where to go after login. Only same-site absolute paths are allowed, so a
 * crafted `?next=//evil.example` or `/\evil.example` cannot redirect away.
 */
export function safeNextPath(search: string, fallback = "/dashboard") {
  const next = new URLSearchParams(search).get("next");
  if (!next || !next.startsWith("/") || next.startsWith("//") || /[\\\s]/.test(next)) {
    return fallback;
  }
  try {
    const url = new URL(next, "https://documind.invalid");
    // Check the normalised path too: "/.//evil.example" becomes "//evil.example",
    // which the browser would treat as another site.
    if (
      url.origin !== "https://documind.invalid" ||
      url.pathname.startsWith("//") ||
      url.pathname.startsWith("/login")
    ) {
      return fallback;
    }
    return `${url.pathname}${url.search}`;
  } catch {
    return fallback;
  }
}

/** `/login?next=…` for the page the user is on, so they come back after signing in. */
export function loginPathFor(pathname: string, search = "") {
  const current = `${pathname}${search}`;
  if (!pathname || pathname === "/" || pathname.startsWith("/login")) return "/login";
  return `/login?next=${encodeURIComponent(current)}`;
}

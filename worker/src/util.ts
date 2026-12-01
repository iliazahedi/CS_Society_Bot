/**
 * Shared utilities (ported from bot.py / news_collector.py / quality_control.py).
 */

export const PERSIAN_PATTERN = /[\u0600-\u06FF\uFB50-\uFDFF\uFE70-\uFEFF]/g;

/** At least 5 Persian characters ⇒ Persian content (early-exit char scan). */
export function isPersian(text: string): boolean {
  if (!text) return false;
  let count = 0;
  for (let i = 0; i < text.length; i++) {
    const c = text.charCodeAt(i);
    if (
      (c >= 0x0600 && c <= 0x06ff) ||
      (c >= 0xfb50 && c <= 0xfdff) ||
      (c >= 0xfe70 && c <= 0xfeff)
    ) {
      count += 1;
      if (count >= 5) return true;
    }
  }
  return false;
}

/** ISO-8601 UTC with seconds, matching Python datetime.isoformat(timespec="seconds"). */
export function nowUtc(): string {
  return new Date().toISOString().slice(0, 19) + "+00:00";
}

const NAMED_ENTITIES: Record<string, string> = {
  amp: "&",
  lt: "<",
  gt: ">",
  quot: '"',
  apos: "'",
  nbsp: " ",
  mdash: "—",
  ndash: "–",
  hellip: "…",
  laquo: "«",
  raquo: "»",
  middot: "·",
};

/** Single-pass HTML entity decode (parity with html.unescape for common entities). */
export function decodeEntities(text: string): string {
  if (!text || text.indexOf("&") === -1) return text;
  return text.replace(
    /&(#x[0-9a-fA-F]+|#\d+|[a-zA-Z]+);/g,
    (whole, body: string) => {
      if (body[0] === "#") {
        const code =
          body[1] === "x" || body[1] === "X"
            ? parseInt(body.slice(2), 16)
            : parseInt(body.slice(1), 10);
        if (!Number.isFinite(code) || code <= 0 || code > 0x10ffff) return whole;
        try {
          return String.fromCodePoint(code);
        } catch {
          return whole;
        }
      }
      const named = NAMED_ENTITIES[body.toLowerCase()];
      return named !== undefined ? named : whole;
    },
  );
}

/**
 * HTML → plain text.
 * keepNewlines=true preserves block breaks (used for Telegram posts);
 * false collapses all whitespace (parity with news_collector.clean_html).
 */
export function cleanHtml(value: string, keepNewlines = false): string {
  if (!value) return "";
  let text = value;
  if (text.indexOf("<") !== -1) {
    if (/<(script|style)[\s>]/i.test(text)) {
      text = text.replace(/<(script|style)[\s\S]*?<\/\1>/gi, " ");
    }
    if (keepNewlines) {
      text = text.replace(/<br\s*\/?>/gi, "\n");
      text = text.replace(/<\/(p|div|li|h[1-6]|tr|blockquote)>/gi, "\n");
    }
    text = text.replace(/<[^>]*>/g, " ");
  }
  text = decodeEntities(text);
  if (keepNewlines) {
    return text
      .split("\n")
      .map((line) => line.replace(/[ \t\f\v]+/g, " ").trim())
      .filter((line) => line.length > 0)
      .join("\n")
      .trim();
  }
  return text.replace(/\s+/g, " ").trim();
}

/** Strip utm_*, fbclid, gclid, ref params and fragment (parity with normalize_url). */
export function normalizeUrl(url: string): string {
  if (!url) return "";
  try {
    const parsed = new URL(url.trim());
    const ignored = new Set(["fbclid", "gclid", "ref"]);
    const pairs: string[] = [];
    parsed.searchParams.forEach((value, key) => {
      const lower = key.toLowerCase();
      if (lower.startsWith("utm_") || ignored.has(lower)) return;
      pairs.push(`${encodeURIComponent(key)}=${encodeURIComponent(value)}`);
    });
    const query = pairs.length ? `?${pairs.join("&")}` : "";
    return `${parsed.protocol.toLowerCase()}//${parsed.hostname.toLowerCase()}${parsed.pathname}${query}`;
  } catch {
    return "";
  }
}

/** SHA-256 hex of whitespace-normalized, lowercased text (content fingerprint). */
export async function contentFingerprint(rawText: string): Promise<string> {
  const normalized = rawText.replace(/\s+/g, " ").toLowerCase().trim();
  const digest = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(normalized),
  );
  return Array.from(new Uint8Array(digest))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

/** Parse ISO-ish datetime → epoch ms (0 when unparseable). */
export function parseTimestamp(value: string): number {
  if (!value) return 0;
  const ms = Date.parse(value.replace(" ", "T"));
  return Number.isFinite(ms) ? ms : 0;
}

export function toIsoSeconds(value: Date): string {
  return value.toISOString().slice(0, 19) + "+00:00";
}

/**
 * Truncate text to a maximum length in UTF-16 units (Telegram message limits
 * count UTF-16 units; Persian text is BMP so this equals code points).
 * Fast path avoids Array.from for the common in-limit case.
 */
export function truncate(text: string, max: number): string {
  if (text.length <= max) return text;
  let end = max;
  const last = text.charCodeAt(end - 1);
  if (last >= 0xd800 && last <= 0xdbff) end -= 1; // don't split a surrogate pair
  return text.slice(0, end);
}

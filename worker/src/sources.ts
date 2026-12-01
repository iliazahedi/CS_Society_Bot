/**
 * Source registry (port of source_manager.py v0.8.0).
 */

import { CATEGORIES } from "./templates.ts";
import { nowUtc } from "./util.ts";
import { SCHEMA_SQL } from "./schema.ts";
import type { SourceRecord } from "./collector.ts";

/**
 * Apply the schema statement-by-statement (D1's multi-statement exec() is
 * unreliable in local dev, and sequential prepares work everywhere).
 * Seeds the built-in sources via INSERT OR IGNORE.
 */
export async function ensureSchema(db: D1Database): Promise<void> {
  const statements = SCHEMA_SQL.split(";")
    .map((statement) => statement.trim())
    .filter(Boolean);
  for (const sql of statements) {
    await db.prepare(sql).run();
  }
}

export interface SourceRow {
  id: number;
  source_key: string;
  name: string;
  url: string;
  source_type: string;
  category: string;
  language: string;
  enabled: number;
  is_builtin: number;
  created_at: string;
}

function isPrivateOrLocalHost(hostname: string): boolean {
  const host = hostname.toLowerCase();
  if (host === "localhost" || host.endsWith(".local") || !host.includes(".")) {
    return true;
  }
  // IPv4 / IPv6 literal — only global addresses allowed.
  const v4 = host.match(/^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/);
  if (v4) {
    const parts = v4.slice(1).map(Number);
    if (parts.some((p) => p > 255)) return true;
    const [a, b] = parts;
    if (a === 10 || a === 127 || a === 0) return true;
    if (a === 172 && b >= 16 && b <= 31) return true;
    if (a === 192 && b === 168) return true;
    if (a === 169 && b === 254) return true;
    return false;
  }
  if (host.includes(":")) {
    // IPv6 — require a global unicast-looking address (not fc/fd/fe80/::1).
    if (host === "::1" || host.startsWith("fe80") || host.startsWith("fc") || host.startsWith("fd")) {
      return true;
    }
    return false;
  }
  return false;
}

export function validatePublicHttpsUrl(url: string): string {
  const trimmed = url.trim();
  if (trimmed.length > 1000) {
    throw new Error("آدرس بیش از حد طولانی است.");
  }
  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    throw new Error("آدرس واردشده معتبر نیست.");
  }
  if (parsed.protocol.toLowerCase() !== "https:") {
    throw new Error("فقط آدرس‌های HTTPS مجاز هستند.");
  }
  if (!parsed.hostname) {
    throw new Error("دامنه آدرس معتبر نیست.");
  }
  if (parsed.username || parsed.password) {
    throw new Error("آدرس دارای اطلاعات ورود مجاز نیست.");
  }
  if (parsed.port && parsed.port !== "443") {
    throw new Error("فقط پورت استاندارد HTTPS مجاز است.");
  }
  if (isPrivateOrLocalHost(parsed.hostname)) {
    throw new Error("دامنه محلی یا آدرس IP خصوصی مجاز نیست.");
  }
  return trimmed;
}

async function sha256Hex(input: string): Promise<string> {
  const digest = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(input),
  );
  return Array.from(new Uint8Array(digest))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

export async function addSource(
  db: D1Database,
  params: {
    sourceType: string;
    name: string;
    locator: string;
    category: string;
  },
): Promise<[boolean, number | string]> {
  const sourceType = params.sourceType.toLowerCase().trim();
  const name = params.name.trim();
  const locator = params.locator.trim();
  const category = params.category.trim().toLowerCase();

  if (sourceType !== "rss" && sourceType !== "telegram") {
    return [false, "نوع منبع باید rss یا telegram باشد."];
  }
  if (!name || name.length > 80) {
    return [false, "نام منبع باید بین ۱ تا ۸۰ کاراکتر باشد."];
  }
  if (!Object.prototype.hasOwnProperty.call(CATEGORIES, category)) {
    return [
      false,
      "دسته‌بندی نامعتبر است.\nدسته‌های مجاز: " + Object.keys(CATEGORIES).join(", "),
    ];
  }

  let url: string;
  if (sourceType === "telegram") {
    const username = locator.replace(/^@+/, "").trim();
    if (!/^[A-Za-z][A-Za-z0-9_]{4,31}$/.test(username)) {
      return [false, "نام کاربری کانال تلگرام معتبر نیست."];
    }
    url = `https://t.me/s/${username}`;
  } else {
    try {
      url = validatePublicHttpsUrl(locator);
    } catch (error) {
      return [false, (error as Error).message];
    }
  }

  const sourceKey = "custom_" + (await sha256Hex(url)).slice(0, 20);

  try {
    const inserted = await db
      .prepare(
        `INSERT INTO source_registry
           (source_key, name, url, source_type, category, language, enabled, is_builtin, created_at)
         VALUES (?, ?, ?, ?, ?, 'fa', 1, 0, ?)
         RETURNING id`,
      )
      .bind(sourceKey, name, url, sourceType, category, nowUtc())
      .first<{ id: number }>();
    if (!inserted) return [false, "ثبت منبع ناموفق بود."];
    return [true, inserted.id];
  } catch (error) {
    const message = (error as Error).message || "";
    if (message.includes("UNIQUE") || message.includes("unique")) {
      return [false, "این منبع قبلاً در سیستم ثبت شده است."];
    }
    throw error;
  }
}

export async function getAllSources(db: D1Database): Promise<SourceRow[]> {
  const rows = await db
    .prepare(
      `SELECT * FROM source_registry
       ORDER BY is_builtin DESC, id ASC`,
    )
    .all<SourceRow>();
  return rows.results;
}

export async function getEnabledSources(db: D1Database): Promise<SourceRecord[]> {
  const rows = await db
    .prepare(
      `SELECT source_key AS id, name, url, source_type, category, language, enabled
       FROM source_registry
       WHERE enabled = 1 AND language = 'fa'
       ORDER BY id ASC`,
    )
    .all<SourceRecord>();
  return rows.results;
}

export async function getSource(
  db: D1Database,
  sourceId: number,
): Promise<SourceRow | null> {
  const row = await db
    .prepare("SELECT * FROM source_registry WHERE id = ?")
    .bind(sourceId)
    .first<SourceRow>();
  return row || null;
}

export async function setSourceEnabled(
  db: D1Database,
  sourceId: number,
  enabled: boolean,
): Promise<boolean> {
  const result = await db
    .prepare("UPDATE source_registry SET enabled = ? WHERE id = ?")
    .bind(enabled ? 1 : 0, sourceId)
    .run();
  return result.meta.changes === 1;
}

export async function deleteSource(
  db: D1Database,
  sourceId: number,
): Promise<boolean> {
  const result = await db
    .prepare(
      "DELETE FROM source_registry WHERE id = ? AND is_builtin = 0",
    )
    .bind(sourceId)
    .run();
  return result.meta.changes === 1;
}

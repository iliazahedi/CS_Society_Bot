/**
 * Cloudflare Worker environment (bindings + vars + secrets).
 *
 * Secrets (wrangler secret put):
 *   BOT_TOKEN, WEBHOOK_SECRET, SETUP_TOKEN
 * Vars (wrangler.toml [vars]):
 *   ADMIN_IDS, OWNER_ID, CHANNEL
 */

export interface Env {
  BOT_TOKEN: string;
  WEBHOOK_SECRET: string;
  SETUP_TOKEN: string;
  ADMIN_IDS: string;
  OWNER_ID: string;
  CHANNEL: string;
  DB: D1Database;
  AUTH: KVNamespace;
}

export interface Config {
  botToken: string;
  adminIds: Set<number>;
  ownerId: number | null;
  channel: string;
  webhookSecret: string;
  setupToken: string;
}

/** Parse "1,2,3" into a set of numeric IDs (parity with config.py). */
export function parseAdminIds(raw: string): Set<number> {
  const ids = new Set<number>();
  for (const item of (raw || "").split(",")) {
    const trimmed = item.trim();
    if (!trimmed) continue;
    if (!/^\d+$/.test(trimmed)) {
      throw new Error("ADMIN_IDS must contain numeric Telegram IDs.");
    }
    ids.add(parseInt(trimmed, 10));
  }
  return ids;
}

export function getConfig(env: Env): Config {
  const adminIds = parseAdminIds(env.ADMIN_IDS);

  let ownerId: number | null = null;
  const ownerRaw = (env.OWNER_ID || "").trim();
  if (ownerRaw) {
    if (!/^\d+$/.test(ownerRaw)) {
      throw new Error("OWNER_ID must be a numeric Telegram ID.");
    }
    ownerId = parseInt(ownerRaw, 10);
    if (!adminIds.has(ownerId)) {
      throw new Error("OWNER_ID must also exist in ADMIN_IDS.");
    }
  } else if (adminIds.size === 1) {
    ownerId = nextOf(adminIds);
  }

  return {
    botToken: (env.BOT_TOKEN || "").trim(),
    adminIds,
    ownerId,
    channel: (env.CHANNEL || "").trim(),
    webhookSecret: env.WEBHOOK_SECRET || "",
    setupToken: env.SETUP_TOKEN || "",
  };
}

function nextOf(set: Set<number>): number {
  for (const v of set) return v;
  /* istanbul ignore next */
  throw new Error("empty set");
}

export function isAdmin(config: Config, userId: number | null | undefined): boolean {
  return userId != null && config.adminIds.has(userId);
}

export function isOwner(config: Config, userId: number | null | undefined): boolean {
  return userId != null && config.ownerId === userId;
}

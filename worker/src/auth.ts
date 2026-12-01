/**
 * Access control (port of access_control.py).
 * Allowlist lives in Workers KV under the key `authorized_users`
 * with the same JSON shape as authorized_users.json.
 *
 * Configured administrators are always authorized.
 */

import { isAdmin, type Config } from "./env.ts";

const ALLOWLIST_KEY = "authorized_users";

interface AllowlistFile {
  authorized_users?: unknown[];
}

function parseEntries(raw: string | null): number[] {
  if (!raw) return [];
  let data: unknown;
  try {
    data = JSON.parse(raw);
  } catch {
    // Invalid file ⇒ fail closed (parity with Python).
    return [];
  }

  let entries: unknown[];
  if (Array.isArray(data)) {
    entries = data;
  } else if (data && typeof data === "object") {
    const list = (data as AllowlistFile).authorized_users;
    entries = Array.isArray(list) ? list : [];
  } else {
    return [];
  }

  const ids: number[] = [];
  for (const entry of entries) {
    let value: unknown = null;
    if (entry && typeof entry === "object" && !Array.isArray(entry)) {
      value = (entry as { user_id?: unknown }).user_id;
    } else {
      value = entry;
    }
    if (typeof value === "boolean") continue;
    if (typeof value === "number" && Number.isInteger(value) && value > 0) {
      ids.push(value);
    } else if (typeof value === "string" && /^\d+$/.test(value.trim())) {
      const parsed = parseInt(value.trim(), 10);
      if (parsed > 0) ids.push(parsed);
    }
  }
  return ids;
}

export async function getAuthorizedUserIds(kv: KVNamespace): Promise<Set<number>> {
  const raw = await kv.get(ALLOWLIST_KEY, "text");
  return new Set(parseEntries(raw));
}

export async function isAuthorizedUser(
  config: Config,
  kv: KVNamespace,
  userId: number | null | undefined,
): Promise<boolean> {
  if (userId == null) return false;
  if (isAdmin(config, userId)) return true;
  const ids = await getAuthorizedUserIds(kv);
  return ids.has(userId);
}

async function saveIds(kv: KVNamespace, ids: Set<number>): Promise<void> {
  const payload: AllowlistFile = {
    authorized_users: Array.from(ids).sort((a, b) => a - b),
  };
  await kv.put(ALLOWLIST_KEY, JSON.stringify(payload));
}

/** Owner command: /allow <id> */
export async function allowUser(
  kv: KVNamespace,
  userId: number,
): Promise<boolean> {
  const ids = await getAuthorizedUserIds(kv);
  if (ids.has(userId)) return false;
  ids.add(userId);
  await saveIds(kv, ids);
  return true;
}

/** Owner command: /deny <id> */
export async function denyUser(
  kv: KVNamespace,
  userId: number,
): Promise<boolean> {
  const ids = await getAuthorizedUserIds(kv);
  if (!ids.has(userId)) return false;
  ids.delete(userId);
  await saveIds(kv, ids);
  return true;
}

export async function listUsers(kv: KVNamespace): Promise<number[]> {
  const ids = await getAuthorizedUserIds(kv);
  return Array.from(ids).sort((a, b) => a - b);
}

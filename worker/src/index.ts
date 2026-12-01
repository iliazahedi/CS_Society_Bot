/**
 * CS Society Bot — Cloudflare Worker entry point.
 *
 * Routes:
 *   POST /webhook          — Telegram webhook (secret header verified)
 *   GET  /health           — liveness probe
 *   GET  /__setup?token=…  — one-shot setup: schema, seed, setMyCommands, setWebhook
 */

import { getConfig, type Env } from "./env.ts";
import { handleUpdate } from "./handlers.ts";
import { scheduledCollection } from "./collection.ts";
import { ensureSchema } from "./sources.ts";
import { TelegramAPI } from "./telegram.ts";
import type { TgUpdate } from "./tg-types.ts";

const COMMANDS = [
  { command: "start", description: "شروع" },
  { command: "help", description: "راهنما" },
  { command: "myid", description: "شناسه تلگرام" },
  { command: "ping", description: "وضعیت ربات" },
  { command: "admin", description: "پنل مدیریت" },
  { command: "new", description: "ثبت محتوای دستی" },
  { command: "cancel", description: "لغو عملیات" },
  { command: "sources", description: "منابع خبری" },
  { command: "fetchnews", description: "جمع‌آوری اخبار" },
  { command: "events", description: "رویدادها" },
  { command: "qualityreport", description: "گزارش کیفیت" },
  { command: "addsource", description: "افزودن منبع" },
  { command: "sourceenable", description: "فعال‌سازی منبع" },
  { command: "sourcedisable", description: "غیرفعال‌سازی منبع" },
  { command: "sourcedelete", description: "حذف منبع" },
  { command: "checkchannel", description: "بررسی کانال" },
  { command: "allow", description: "افزودن کاربر مجاز" },
  { command: "deny", description: "حذف کاربر مجاز" },
  { command: "users", description: "فهرست کاربران مجاز" },
];

function json(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data, null, 2), {
    status,
    headers: { "content-type": "application/json; charset=utf-8" },
  });
}

async function handleWebhook(
  request: Request,
  env: Env,
): Promise<Response> {
  const config = getConfig(env);

  if (!config.webhookSecret) {
    return json({ ok: false, error: "WEBHOOK_SECRET is not configured" }, 500);
  }

  const provided = request.headers.get("x-telegram-bot-api-secret-token");
  if (provided !== config.webhookSecret) {
    return json({ ok: false, error: "unauthorized" }, 401);
  }

  if (request.method !== "POST") {
    return json({ ok: false, error: "method not allowed" }, 405);
  }

  let update: TgUpdate;
  try {
    update = (await request.json()) as TgUpdate;
  } catch {
    return json({ ok: false, error: "invalid json" }, 400);
  }

  try {
    await handleUpdate(update, env);
  } catch (error) {
    // Telegram retries on non-2xx — log and acknowledge to avoid loops.
    console.error("Update handling failed", error);
  }

  return json({ ok: true });
}

async function handleSetup(
  request: Request,
  env: Env,
): Promise<Response> {
  const config = getConfig(env);
  const url = new URL(request.url);
  const token = url.searchParams.get("token") || "";

  if (!config.setupToken || token !== config.setupToken) {
    return json({ ok: false, error: "unauthorized" }, 401);
  }

  const report: Record<string, unknown> = {};

  // 1. Schema + built-in sources.
  await ensureSchema(env.DB);
  report["schema"] = "ok";

  // 2. Verify the bot token.
  const api = new TelegramAPI(config.botToken);
  const me = await api.getMe();
  report["bot"] = { id: me.id, username: me.username };

  // 3. Command menu.
  await api.setMyCommands(COMMANDS);
  report["commands"] = COMMANDS.length;

  // 4. Webhook.
  const webhookUrl = `${url.origin}/webhook`;
  if (!config.webhookSecret) {
    return json(
      { ok: false, error: "WEBHOOK_SECRET secret is not set", report },
      500,
    );
  }
  await api.setWebhook(webhookUrl, config.webhookSecret);
  report["webhook"] = webhookUrl;

  // 5. Config summary.
  report["admins"] = Array.from(config.adminIds);
  report["owner_id"] = config.ownerId;
  report["channel"] = config.channel;
  report["next"] = "یک پیام /ping به ربات بفرستید و با wrangler tail لاگ‌ها را ببینید.";

  return json({ ok: true, report });
}

export default {
  async fetch(
    request: Request,
    env: Env,
    _ctx: ExecutionContext,
  ): Promise<Response> {
    const url = new URL(request.url);

    try {
      if (url.pathname === "/health") {
        return new Response("ok", { status: 200 });
      }
      if (url.pathname === "/webhook") {
        return await handleWebhook(request, env);
      }
      if (url.pathname === "/__setup") {
        return await handleSetup(request, env);
      }
      return json({ ok: false, error: "not found" }, 404);
    } catch (error) {
      console.error("Unhandled request error", error);
      return json(
        { ok: false, error: (error as Error).message || "internal error" },
        500,
      );
    }
  },

  async scheduled(
    _event: ScheduledController,
    env: Env,
    _ctx: ExecutionContext,
  ): Promise<void> {
    try {
      await scheduledCollection(env);
    } catch (error) {
      console.error("Scheduled collection failed", error);
    }
  },
} satisfies ExportedHandler<Env>;

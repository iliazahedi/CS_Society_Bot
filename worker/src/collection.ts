/**
 * News collection engine (port of run_rss_collection / scheduled fetch).
 *
 * Free-plan strategy:
 *   - Cron fires every 10 minutes and processes a rotating batch of sources
 *     (cursor in KV), so every source is still checked about once per hour
 *     while each invocation stays well inside the 10 ms CPU budget.
 *   - `/fetchnews` processes up to MANUAL_BATCH sources immediately.
 */

import { getConfig, type Env } from "./env.ts";
import { fetchSource, type SourceRecord } from "./collector.ts";
import { classifyArticle, createQualityCheckedDraft, sendReview } from "./content.ts";
import { DuplicateContentError, getDraft } from "./db.ts";
import { getEnabledSources } from "./sources.ts";
import { TelegramAPI } from "./telegram.ts";
import { isPersian } from "./util.ts";
import { MAX_NEW_ITEMS_PER_SOURCE } from "./settings.ts";

export interface CollectionResult {
  created: number;
  duplicates: number;
  errors: number;
  notificationsFailed: number;
  sourcesChecked: number;
  locked?: boolean;
}

const CURSOR_KEY = "collection:cursor";
const LOCK_KEY = "collection:lock";
const ERROR_NOTIFY_KEY = "collection:last_error_notify";
const LOCK_TTL_SECONDS = 240;
const ERROR_NOTIFY_INTERVAL_MS = 6 * 3600 * 1000;

// One source per invocation keeps worst-case CPU (fetch + parse + up to
// two draft creations) inside the free plan's 10 ms budget. The rotation
// cursor still guarantees every source is visited regularly.
export const CRON_BATCH_SIZE = 1;
export const MANUAL_BATCH_SIZE = 1;

async function acquireLock(kv: KVNamespace): Promise<boolean> {
  const existing = await kv.get(LOCK_KEY);
  if (existing) return false;
  await kv.put(LOCK_KEY, String(Date.now()), { expirationTtl: LOCK_TTL_SECONDS });
  return true;
}

async function releaseLock(kv: KVNamespace): Promise<void> {
  await kv.delete(LOCK_KEY);
}

async function nextBatch(
  kv: KVNamespace,
  sources: SourceRecord[],
  batchSize: number,
): Promise<SourceRecord[]> {
  if (!sources.length) return [];
  const raw = await kv.get(CURSOR_KEY);
  let cursor = raw ? parseInt(raw, 10) : 0;
  if (!Number.isFinite(cursor)) cursor = 0;
  const batch: SourceRecord[] = [];
  for (let i = 0; i < Math.min(batchSize, sources.length); i++) {
    batch.push(sources[(cursor + i) % sources.length]);
  }
  await kv.put(CURSOR_KEY, String(cursor + batchSize));
  return batch;
}

export function formatCollectionReport(result: CollectionResult): string {
  return (
    "🌐 گزارش جمع‌آوری محتوا\n\n" +
    `🔎 منابع بررسی‌شده: ${result.sourcesChecked}\n` +
    `✅ پیش‌نویس‌های جدید: ${result.created}\n` +
    `♻️ موارد تکراری: ${result.duplicates}\n` +
    `⚠️ خطاهای دریافت یا پردازش: ${result.errors}\n` +
    `📨 خطای اطلاع‌رسانی: ${result.notificationsFailed}\n\n` +
    "تمام محتواها برای انتشار نیازمند تأیید ادمین هستند."
  );
}

export async function runRssCollection(
  env: Env,
  batchSize: number,
  maxPerSource: number = MAX_NEW_ITEMS_PER_SOURCE,
): Promise<CollectionResult> {
  const config = getConfig(env);
  const empty: CollectionResult = {
    created: 0,
    duplicates: 0,
    errors: 0,
    notificationsFailed: 0,
    sourcesChecked: 0,
  };

  if (config.ownerId == null) {
    return { ...empty, errors: 1 };
  }

  const locked = await acquireLock(env.AUTH);
  if (!locked) {
    return { ...empty, locked: true };
  }

  const api = new TelegramAPI(config.botToken);

  try {
    const enabledSources = await getEnabledSources(env.DB);
    if (!enabledSources.length) return empty;

    const batch = await nextBatch(env.AUTH, enabledSources, batchSize);

    let created = 0;
    let duplicates = 0;
    let errors = 0;
    let notificationsFailed = 0;

    for (const source of batch) {
      const result = await fetchSource(source);
      if (result.error) {
        errors += 1;
        console.error(`Source failed: ${result.source} | ${result.error}`);
        continue;
      }

      let createdFromSource = 0;
      for (const article of result.items) {
        if (createdFromSource >= maxPerSource) break;

        if (!isPersian(article.title)) {
          console.warn(`Non-Persian article skipped: ${article.source_name}`);
          continue;
        }

        const rawText =
          `${article.title}\n\n` +
          `${article.summary}\n\n` +
          `منبع: ${article.source_name}\n` +
          `لینک منبع: ${article.source_url}`;

        const category = classifyArticle(
          article.title,
          article.summary,
          article.default_category,
        );

        let draftId: number;
        try {
          draftId = await createQualityCheckedDraft(env.DB, {
            authorId: 0,
            category,
            rawText,
            sourceId: article.source_id,
            sourceName: article.source_name,
            sourceUrl: article.source_url,
            publishedAt: article.published_at,
            // Auto-collected drafts scan a small window of recent drafts so
            // one cron invocation stays inside the 10 ms CPU budget.
            previousLimit: 10,
          });
        } catch (error) {
          if (error instanceof DuplicateContentError) {
            duplicates += 1;
            continue;
          }
          errors += 1;
          console.error("RSS draft creation failed", error);
          continue;
        }

        const draft = await getDraft(env.DB, draftId);
        created += 1;
        createdFromSource += 1;

        if (!draft) continue;
        try {
          await sendReview(api, env, draft);
        } catch (notifyError) {
          notificationsFailed += 1;
          console.error(`Admin notification failed: ${draftId}`, notifyError);
        }
      }
    }

    return {
      created,
      duplicates,
      errors,
      notificationsFailed,
      sourcesChecked: batch.length,
    };
  } finally {
    await releaseLock(env.AUTH);
  }
}

/** Scheduled collection with throttled owner notifications (cron entry). */
export async function scheduledCollection(env: Env): Promise<void> {
  const config = getConfig(env);
  if (config.ownerId == null) return;

  console.log("Scheduled collection started.");
  const result = await runRssCollection(env, CRON_BATCH_SIZE, 1);
  if (result.locked) return;

  console.log(`Scheduled collection finished: ${JSON.stringify(result)}`);

  const shouldNotify =
    result.created > 0 ||
    result.notificationsFailed > 0 ||
    (result.errors > 0 && (await shouldNotifyErrors(env)));

  if (shouldNotify) {
    const api = new TelegramAPI(config.botToken);
    try {
      await api.sendMessage(
        config.ownerId,
        "⏰ گزارش جمع‌آوری خودکار\n\n" + formatCollectionReport(result),
      );
    } catch (error) {
      console.error("Scheduled report delivery failed", error);
    }
  }
}

/** Error reports are throttled to once per 6 hours to avoid spam. */
async function shouldNotifyErrors(env: Env): Promise<boolean> {
  const last = await env.AUTH.get(ERROR_NOTIFY_KEY);
  const lastMs = last ? parseInt(last, 10) : 0;
  if (Number.isFinite(lastMs) && Date.now() - lastMs < ERROR_NOTIFY_INTERVAL_MS) {
    return false;
  }
  await env.AUTH.put(ERROR_NOTIFY_KEY, String(Date.now()), {
    expirationTtl: 7 * 24 * 3600,
  });
  return true;
}

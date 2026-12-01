/**
 * Draft creation, keyboards, review messages and publishing
 * (port of the corresponding sections of bot.py).
 */

import { getConfig, type Env } from "./env.ts";
import {
  DuplicateContentError,
  createDraft,
  getPreviousDraftsForQuality,
  markPublished,
  updateQualityAssessment,
  type DecodedDraft,
} from "./db.ts";
import { assessQuality, formatQualityReport } from "./quality.ts";
import { isPersian } from "./util.ts";
import {
  CATEGORIES,
  EVENT_CATEGORIES,
  formatContent,
  getCategoryKeyboardData,
} from "./templates.ts";
import { extractEventDetails } from "./eventParser.ts";
import { TelegramAPI } from "./telegram.ts";
import type {
  TgInlineKeyboardMarkup,
} from "./tg-types.ts";

export const BOT_SOCIETY_TAG = "#انجمن_علمی_کامپیوتر";

// ------------------------------------------------------------
// Helpers
// ------------------------------------------------------------

export function extractManualSourceUrl(rawText: string): string {
  const labels = ["منبع:", "منبع خبر:", "لینک منبع:", "آدرس منبع:"];
  for (const rawLine of rawText.split("\n")) {
    const line = rawLine.trim();
    if (!labels.some((label) => line.startsWith(label))) continue;
    const match = line.match(/https:\/\/[^\s<>]+/i);
    if (match) {
      return match[0].replace(/[.,،؛؟!)]+$/g, "");
    }
  }
  return "";
}

export function getEventData(category: string, rawText: string) {
  if (!EVENT_CATEGORIES.has(category)) return null;
  return extractEventDetails(rawText);
}

export function classifyArticle(
  title: string,
  summary: string,
  defaultCategory: string,
): string {
  const text = `${title} ${summary}`.toLowerCase();

  const competitionKeywords = [
    "مسابقه",
    "المپیاد",
    "هکاتون",
    "رقابت برنامه‌نویسی",
    "icpc",
    "contest",
    "competition",
  ];
  const workshopKeywords = ["کارگاه", "دوره آموزشی", "workshop"];
  const eventKeywords = [
    "همایش",
    "سمینار",
    "رویداد",
    "وبینار",
    "نشست",
    "کنفرانس",
    "conference",
    "webinar",
  ];

  if (competitionKeywords.some((w) => text.includes(w))) return "competition";
  if (workshopKeywords.some((w) => text.includes(w))) return "workshop";
  if (eventKeywords.some((w) => text.includes(w))) return "event";
  if (Object.prototype.hasOwnProperty.call(CATEGORIES, defaultCategory)) {
    return defaultCategory;
  }
  return "news";
}

// ------------------------------------------------------------
// Quality-checked draft creation (create_quality_checked_draft)
// ------------------------------------------------------------

export async function evaluateAndStoreQuality(
  db: D1Database,
  draftId: number,
  params: {
    category: string;
    title: string;
    rawText: string;
    sourceUrl?: string;
    publishedAt?: string;
    eventData?: Record<string, unknown> | null;
    previousLimit?: number;
  },
) {
  const previousDrafts = await getPreviousDraftsForQuality(
    db,
    params.previousLimit ?? 60,
  );
  const assessment = assessQuality({
    title: params.title,
    rawText: params.rawText,
    category: params.category,
    sourceUrl: params.sourceUrl ?? "",
    publishedAt: params.publishedAt ?? "",
    eventData: params.eventData ?? null,
    previousDrafts,
    excludeId: draftId,
  });
  await updateQualityAssessment(db, draftId, assessment);
  return assessment;
}

export async function createQualityCheckedDraft(
  db: D1Database,
  params: {
    authorId: number;
    category: string;
    rawText: string;
    sourceId?: string | null;
    sourceName?: string | null;
    sourceUrl?: string | null;
    publishedAt?: string | null;
    mediaFileId?: string | null;
    mediaType?: string | null;
    /** How many previous drafts to scan for near-duplicates (CPU budget). */
    previousLimit?: number;
  },
): Promise<number> {
  if (!isPersian(params.rawText)) {
    throw new Error("فقط محتوای فارسی قابل ثبت است.");
  }

  const sourceUrl = params.sourceUrl || extractManualSourceUrl(params.rawText);

  const [title, formattedText] = formatContent(
    params.category,
    params.rawText,
    Boolean(params.mediaFileId),
  );

  const eventData = getEventData(params.category, params.rawText);

  const previousDrafts = await getPreviousDraftsForQuality(
    db,
    params.previousLimit ?? 60,
  );
  const assessment = assessQuality({
    title,
    rawText: params.rawText,
    category: params.category,
    sourceUrl: sourceUrl || "",
    publishedAt: params.publishedAt || "",
    eventData,
    previousDrafts,
  });

  const draftId = await createDraft(db, {
    authorId: params.authorId,
    category: params.category,
    title,
    rawText: params.rawText,
    formattedText,
    mediaFileId: params.mediaFileId ?? null,
    mediaType: params.mediaType ?? null,
    sourceId: params.sourceId ?? null,
    sourceName: params.sourceName ?? null,
    sourceUrl: sourceUrl || null,
    sourcePublishedAt: params.publishedAt ?? null,
    eventData,
  });

  await updateQualityAssessment(db, draftId, assessment);
  return draftId;
}

export { DuplicateContentError };

// ------------------------------------------------------------
// Keyboards
// ------------------------------------------------------------

export function adminKeyboard(): TgInlineKeyboardMarkup {
  const rows: Array<Array<{ text: string; callback_data: string }>> = [
    [{ text: "📝 ثبت محتوای جدید", callback_data: "admin:new" }],
    [{ text: "🌐 جمع‌آوری اخبار", callback_data: "admin:fetch" }],
    [{ text: "⚙️ مدیریت منابع", callback_data: "admin:sources" }],
    [{ text: "🧪 گزارش کیفیت", callback_data: "admin:quality" }],
    [{ text: "📅 رویدادهای ثبت‌شده", callback_data: "admin:events" }],
    [{ text: "📊 وضعیت ربات", callback_data: "admin:status" }],
    [{ text: "📢 بررسی کانال", callback_data: "admin:channel" }],
    [{ text: "📚 سوابق محتوا", callback_data: "admin:history" }],
    [{ text: "🆔 شناسه من", callback_data: "admin:myid" }],
  ];
  return { inline_keyboard: rows };
}

export function categoryKeyboard(): TgInlineKeyboardMarkup {
  return {
    inline_keyboard: getCategoryKeyboardData().map(([key, label]) => [
      { text: label, callback_data: `content:category:${key}` },
    ]),
  };
}

export function draftKeyboard(
  draftId: number,
  approved = false,
): TgInlineKeyboardMarkup {
  if (approved) {
    return {
      inline_keyboard: [
        [
          {
            text: "🔄 تلاش مجدد برای انتشار",
            callback_data: `draft:publish:${draftId}`,
          },
        ],
      ],
    };
  }
  return {
    inline_keyboard: [
      [
        {
          text: "✏️ ویرایش پیش‌نویس",
          callback_data: `draft:edit:${draftId}`,
        },
      ],
      [
        {
          text: "✅ تأیید و انتشار",
          callback_data: `draft:approve:${draftId}`,
        },
      ],
      [
        {
          text: "❌ رد محتوا",
          callback_data: `draft:reject:${draftId}`,
        },
      ],
    ],
  };
}

// ------------------------------------------------------------
// Event report
// ------------------------------------------------------------

const EVENT_REPORT_LABELS: Array<[string, string]> = [
  ["date", "📅 تاریخ برگزاری"],
  ["time", "🕒 ساعت"],
  ["deadline", "⏳ مهلت ثبت‌نام"],
  ["venue", "📍 محل برگزاری"],
  ["format", "🌐 نحوه برگزاری"],
  ["organizer", "🏛 برگزارکننده"],
  ["instructor", "👨‍🏫 مدرس / سخنران"],
  ["audience", "👥 مخاطبان"],
  ["fee", "💰 هزینه"],
  ["prize", "🏆 جوایز"],
  ["registration_url", "🔗 لینک ثبت‌نام"],
  ["contact", "📞 اطلاعات تماس"],
];

export function formatEventReport(draft: DecodedDraft): string {
  const details = draft.event_data as Record<string, string>;
  if (!details || !Object.keys(details).length) {
    return "اطلاعات ساختاریافته‌ای برای این محتوا موجود نیست.";
  }
  const lines: string[] = [
    `📋 اطلاعات رویداد شماره ${draft.id}`,
    "",
    `عنوان: ${draft.title}`,
    "",
  ];
  let found = false;
  for (const [key, label] of EVENT_REPORT_LABELS) {
    const value = details[key];
    if (value && typeof value === "string") {
      found = true;
      lines.push(`${label}: ${value}`);
    }
  }
  if (!found) lines.push("جزئیات رویداد هنوز مشخص نشده است.");
  return lines.join("\n");
}

// ------------------------------------------------------------
// Send draft to main admin (send_review)
// ------------------------------------------------------------

export async function sendReview(
  api: TelegramAPI,
  env: Env,
  draft: DecodedDraft,
): Promise<void> {
  const config = getConfig(env);
  if (config.ownerId == null) {
    throw new Error("Main administrator is not configured.");
  }

  if (draft.media_file_id) {
    await api.sendPhoto(
      config.ownerId,
      draft.media_file_id,
      `🖼 پوستر پیش‌نویس شماره ${draft.id}`,
    );
  }

  const categoryInfo = CATEGORIES[draft.category];
  const categoryName = categoryInfo ? categoryInfo.name : draft.category;

  let header =
    "📥 پیش‌نویس جدید برای بررسی\n\n" +
    `🆔 شناسه محتوا: ${draft.id}\n` +
    `📂 دسته‌بندی: ${categoryName}\n`;
  if (draft.source_name) header += `🌐 منبع: ${draft.source_name}\n`;
  if (draft.source_url) header += `🔗 لینک منبع: ${draft.source_url}\n`;

  const body =
    "\n--------------------\n\n" +
    `${draft.formatted_text}\n\n` +
    "--------------------\n\n";

  const assessment = draft.quality_report as Record<string, unknown>;
  const qualityText =
    assessment && Object.keys(assessment).length
      ? formatQualityReport(assessment as never)
      : "⚠️ ارزیابی کیفیت انجام نشده است.";

  const availableLength =
    3900 - header.length - body.length - qualityText.length - 10;

  let preview: string;
  if (availableLength < draft.formatted_text.length) {
    preview =
      draft.formatted_text.slice(0, Math.max(0, availableLength)) +
      "\n\n... ادامه متن در نسخه کامل محتوا ثبت شده است.";
  } else {
    preview = draft.formatted_text;
  }

  const reviewText =
    header +
    "\n--------------------\n\n" +
    preview +
    "\n\n--------------------\n\n" +
    qualityText +
    "\n\n" +
    "برای انتشار، محتوای بالا را بررسی و تأیید کن.";

  await api.sendMessage(config.ownerId, reviewText.slice(0, 4000), {
    replyMarkup: draftKeyboard(draft.id),
  });
}

// ------------------------------------------------------------
// Publishing
// ------------------------------------------------------------

export interface PublishResult {
  ok: boolean;
  result: string | number;
  canRetry: boolean;
}

export function channelReference(channel: string): string | null {
  const value = (channel || "").trim();
  return value ? value : null;
}

export async function publishApprovedDraft(
  db: D1Database,
  api: TelegramAPI,
  env: Env,
  draft: DecodedDraft,
): Promise<PublishResult> {
  const channel = channelReference(getConfig(env).channel);
  if (channel === null) {
    return { ok: false, result: "کانال تنظیم نشده است.", canRetry: true };
  }
  if (draft.status !== "approved") {
    return {
      ok: false,
      result: "محتوا هنوز تأیید نشده است.",
      canRetry: false,
    };
  }

  try {
    let sent;
    if (draft.media_type === "photo" && draft.media_file_id) {
      sent = await api.sendPhoto(channel, draft.media_file_id, draft.formatted_text);
    } else {
      sent = await api.sendMessage(channel, draft.formatted_text, {
        disableWebPagePreview: false,
      });
    }

    const updated = await markPublished(db, draft.id, sent.message_id);
    if (!updated) {
      console.error("Telegram sent message but database update failed.");
      return {
        ok: false,
        result:
          "پیام در تلگرام ارسال شد، اما ثبت وضعیت در دیتابیس ناموفق بود. " +
          "قبل از تلاش مجدد، کانال را بررسی کن.",
        canRetry: false,
      };
    }
    return { ok: true, result: sent.message_id, canRetry: false };
  } catch (error) {
    console.error(`Publishing failed for draft ${draft.id}`, error);
    return {
      ok: false,
      result: `خطای تلگرام: ${(error as Error).name}`,
      canRetry: true,
    };
  }
}

export async function safeNotify(
  api: TelegramAPI,
  chatId: number | null | undefined,
  text: string,
): Promise<void> {
  // RSS drafts have author_id=0.
  if (!chatId || chatId <= 0) return;
  try {
    await api.sendMessage(chatId, text);
  } catch (error) {
    console.error("Notification delivery failed", error);
  }
}

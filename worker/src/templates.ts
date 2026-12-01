/**
 * Content templates (port of templates.py v0.9.0).
 */

import { extractEventDetails, formatEventDetails } from "./eventParser.ts";

export const MAX_CONTENT_LENGTH = 2800;

export const EVENT_CATEGORIES = new Set([
  "event",
  "competition",
  "workshop",
  "opportunity",
]);

export interface CategoryInfo {
  name: string;
  emoji: string;
  tag: string;
}

export const CATEGORIES: Record<string, CategoryInfo> = {
  news: { name: "اخبار فناوری", emoji: "📰", tag: "#اخبار" },
  event: { name: "رویدادهای دانشگاهی", emoji: "🎓", tag: "#رویداد" },
  competition: { name: "مسابقات علمی", emoji: "🏆", tag: "#مسابقات" },
  workshop: { name: "کارگاه و دوره آموزشی", emoji: "💻", tag: "#کارگاه" },
  opportunity: { name: "فراخوان و فرصت علمی", emoji: "📣", tag: "#فراخوان" },
  announcement: { name: "اطلاعیه انجمن", emoji: "📌", tag: "#اطلاعیه" },
};

export function parseContent(rawText: string): [string, string] {
  const text = (rawText || "").trim();
  if (!text) {
    throw new Error("متن محتوا خالی است.");
  }
  if (Array.from(text).length > MAX_CONTENT_LENGTH) {
    throw new Error(`حداکثر طول متن ${MAX_CONTENT_LENGTH} کاراکتر است.`);
  }
  const lines = text.split("\n");
  const title = lines[0].trim().slice(0, 160);
  const body = lines.slice(1).join("\n").trim();
  return [title, body];
}

export function formatContent(
  category: string,
  rawText: string,
  hasMedia = false,
): [string, string] {
  const info = CATEGORIES[category];
  if (!info) {
    throw new Error("دسته‌بندی معتبر نیست.");
  }

  const [title, body] = parseContent(rawText);

  const parts: string[] = [`${info.emoji} ${info.name}`, "", `📍 عنوان: ${title}`];

  if (EVENT_CATEGORIES.has(category)) {
    const details = extractEventDetails(rawText);
    const detailLines = formatEventDetails(details);
    if (detailLines.length) {
      parts.push("", "📋 اطلاعات رویداد:", ...detailLines);
    }
  }

  if (body) {
    parts.push("", "📝 توضیحات تکمیلی:", body);
  }

  parts.push("", info.tag, "#انجمن_علمی_کامپیوتر");

  const formattedText = parts.join("\n");

  if (hasMedia && Array.from(formattedText).length > 1024) {
    throw new Error(
      "متن پست تصویری باید حداکثر ۱۰۲۴ کاراکتر باشد. متن را کوتاه‌تر کن یا پست را بدون تصویر ارسال کن.",
    );
  }

  if (Array.from(formattedText).length > 3900) {
    throw new Error("متن نهایی بیش از حد مجاز است.");
  }

  return [title, formattedText];
}

export function getCategoryKeyboardData(): Array<[string, string]> {
  return [
    ["news", "📰 اخبار"],
    ["event", "🎓 رویداد"],
    ["competition", "🏆 مسابقات"],
    ["workshop", "💻 کارگاه"],
    ["opportunity", "📣 فراخوان"],
    ["announcement", "📌 اطلاعیه"],
  ];
}

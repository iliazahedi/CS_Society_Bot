/**
 * Event information extractor (port of event_parser.py v0.9.0).
 * Extracts explicitly stated event details — never invents missing information.
 */

export type EventData = Record<string, string | string[]> & {
  other_links?: string[];
};

function normalizeLabel(value: string): string {
  let v = (value || "").trim().toLowerCase();
  v = v.replace(/ي/g, "ی").replace(/ك/g, "ک").replace(/\u200c/g, "");
  v = v.replace(/\s+/g, "");
  return v.replace(/^[\s؛،,:：\-—]+|[\s؛،,:：\-—]+$/g, "");
}

const FIELD_LABELS: Record<string, string[]> = {
  date: ["تاریخ", "تاریخ برگزاری", "تاریخ شروع", "تاریخ اجرا", "روز برگزاری"],
  time: ["ساعت", "ساعت برگزاری", "زمان برگزاری"],
  deadline: [
    "مهلت ثبت نام",
    "آخرین مهلت ثبت نام",
    "مهلت نام نویسی",
    "مهلت ارسال آثار",
    "مهلت ارسال",
  ],
  venue: ["محل برگزاری", "مکان برگزاری", "محل اجرا", "نشانی", "آدرس"],
  organizer: ["برگزارکننده", "برگزار کنندگان", "میزبان", "مجری"],
  audience: ["مخاطبان", "مخاطبین", "ویژه", "مناسب برای"],
  fee: ["هزینه", "هزینه شرکت", "هزینه ثبت نام", "شهریه", "مبلغ"],
  format: ["نحوه برگزاری", "شیوه برگزاری", "نوع برگزاری"],
  instructor: ["مدرس", "سخنران", "استاد"],
  registration_url: ["لینک ثبت نام", "آدرس ثبت نام", "پیوند ثبت نام"],
  contact: ["راه ارتباطی", "اطلاعات تماس", "پشتیبانی"],
  prize: ["جوایز", "جایزه", "مبلغ جایزه"],
};

const LABEL_LOOKUP: Record<string, string> = {};
for (const [field, labels] of Object.entries(FIELD_LABELS)) {
  for (const label of labels) {
    LABEL_LOOKUP[normalizeLabel(label)] = field;
  }
}

const DIGIT = "[0-9۰-۹٠-٩]";
const MONTH =
  "(?:فروردین|اردیبهشت|خرداد|تیر|مرداد|شهریور|مهر|آبان|آذر|دی|بهمن|اسفند)";

const DATE_PATTERN = new RegExp(
  `${DIGIT}{1,2}\\s+${MONTH}\\s+${DIGIT}{4}|${DIGIT}{4}[/-]${DIGIT}{1,2}[/-]${DIGIT}{1,2}`,
  "g",
);

const TIME_PATTERN = new RegExp(
  `${DIGIT}{1,2}(?::[۰-۹0-9]{2})?\\s*(?:صبح|بعدازظهر|عصر|شب)?`,
);

function extractLabeledValues(text: string): Record<string, string> {
  const result: Record<string, string> = {};
  for (const rawLine of text.split("\n")) {
    let line = rawLine.trim();
    if (!line) continue;

    // Remove common decorative prefixes.
    line = line.replace(/^[📅🕒📍👤💰🎓📣📞🔗🏆✅▪️•\-\s]+/, "");

    let separator: string | null = null;
    if (line.includes("：")) separator = "：";
    else if (line.includes(":")) separator = ":";

    if (separator === null) continue;

    const idx = line.indexOf(separator);
    const label = line.slice(0, idx);
    const value = line.slice(idx + 1);

    const field = LABEL_LOOKUP[normalizeLabel(label)];
    if (!field) continue;

    const trimmed = value.trim();
    if (trimmed && !(field in result)) {
      result[field] = trimmed;
    }
  }
  return result;
}

function extractInlineDate(text: string): string {
  DATE_PATTERN.lastIndex = 0;
  const match = DATE_PATTERN.exec(text);
  return match ? match[0] : "";
}

function extractInlineTime(text: string): string {
  const re = new RegExp(`(?:ساعت|در ساعت)\\s*(${TIME_PATTERN.source})`);
  const match = re.exec(text);
  return match ? match[1].trim() : "";
}

function detectFormat(text: string): string {
  const normalized = text.toLowerCase();
  if (normalized.includes("حضوری و آنلاین")) return "حضوری و آنلاین";
  if (normalized.includes("حضوری")) return "حضوری";
  if (
    normalized.includes("آنلاین") ||
    normalized.includes("مجازی") ||
    normalized.includes("برخط")
  ) {
    return "آنلاین / مجازی";
  }
  return "";
}

export function extractLinks(text: string): string[] {
  const matches = text.match(/https?:\/\/[^\s<>"'،؛]+/gi) || [];
  const cleaned: string[] = [];
  for (const raw of matches) {
    const link = raw.replace(/[.,؛،؟!\])}]+$/g, "");
    if (link && !cleaned.includes(link)) cleaned.push(link);
  }
  return cleaned.slice(0, 10);
}

export function extractEventDetails(rawText: string): EventData {
  const result: EventData = extractLabeledValues(rawText);

  if (!result["date"]) {
    const date = extractInlineDate(rawText);
    if (date) result["date"] = date;
  }

  if (!result["time"]) {
    const time = extractInlineTime(rawText);
    if (time) result["time"] = time;
  }

  if (!result["format"]) {
    const format = detectFormat(rawText);
    if (format) result["format"] = format;
  }

  // Registration URL only from an explicitly labeled line.
  if (!result["registration_url"]) {
    for (const line of rawText.split("\n")) {
      const colonIdx = line.indexOf(":");
      const normalized = normalizeLabel(
        colonIdx >= 0 ? line.slice(0, colonIdx) : "",
      );
      if (
        normalized === "ثبتنام" ||
        normalized === "لینکثبتنام" ||
        normalized === "آدرسثبتنام"
      ) {
        const links = extractLinks(line);
        if (links.length) {
          result["registration_url"] = links[0];
          break;
        }
      }
    }
  }

  result["other_links"] = extractLinks(rawText);
  return result;
}

const DISPLAY_FIELDS: Array<[string, string]> = [
  ["date", "📅 تاریخ برگزاری"],
  ["time", "🕒 ساعت"],
  ["deadline", "⏳ مهلت ثبت‌نام"],
  ["venue", "📍 محل برگزاری"],
  ["format", "🌐 نحوه برگزاری"],
  ["organizer", "🏛 برگزارکننده"],
  ["instructor", "👨‍🏫 مدرس / سخنران"],
  ["audience", "👥 مخاطبان"],
  ["fee", "💰 هزینه شرکت"],
  ["prize", "🏆 جوایز"],
  ["registration_url", "🔗 ثبت‌نام"],
  ["contact", "📞 اطلاعات تماس"],
];

export function formatEventDetails(details: EventData | null | undefined): string[] {
  const lines: string[] = [];
  if (!details) return lines;
  for (const [key, label] of DISPLAY_FIELDS) {
    const value = details[key];
    if (value && !Array.isArray(value)) {
      lines.push(`${label}: ${value}`);
    }
  }
  return lines;
}

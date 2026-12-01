/**
 * Content quality control (port of quality_control.py v1.0.0).
 *
 * CPU-conscious deviation from the Python original:
 *   - previous drafts compared: 100 (Python: 300)
 *   - title similarity (SequenceMatcher) is only computed when the cheap
 *     token Jaccard score is >= 0.20 — below that neither duplicate rule
 *     can fire, so results are identical while staying inside the
 *     10 ms CPU budget of the Workers free plan.
 */

import { isPersian, parseTimestamp } from "./util.ts";

export const COMPUTER_KEYWORDS = [
  // Persian
  "کامپیوتر",
  "رایانه",
  "علوم کامپیوتر",
  "مهندسی کامپیوتر",
  "مهندسی نرم افزار",
  "برنامه نویسی",
  "برنامه‌نویسی",
  "هوش مصنوعی",
  "یادگیری ماشین",
  "یادگیری عمیق",
  "امنیت سایبری",
  "امنیت شبکه",
  "الگوریتم",
  "علم داده",
  "داده کاوی",
  "پردازش تصویر",
  "پردازش زبان",
  "رباتیک",
  "شبکه کامپیوتری",
  "نرم افزار",
  "سخت افزار",
  "فناوری اطلاعات",
  "اینترنت اشیا",
  "پایگاه داده",
  "سیستم عامل",
  "توسعه وب",
  "مسابقه برنامه نویسی",
  "هکاتون",
  "پایتون",
  "سی پلاس پلاس",
  "انجمن علمی کامپیوتر",
  "انجمن علمی علوم کامپیوتر",
  "python",
  "programming",
  "computer science",
  "artificial intelligence",
  "machine learning",
  "cybersecurity",
  "software",
  "database",
  "algorithm",
  "icpc",
  "hackathon",
  "data science",
  "robotics",
  "github",
  "linux",
  "javascript",
  "react",
  "java",
  "ctf",
];

// Single combined pass: remove diacritics, ZWNJ → space, map Arabic
// yeh/kaf, replace anything non-word with a space (Python-parity order).
const NORM_RE = /[\u064B-\u065F\u0670]|\u200c|[^\p{L}\p{N}_\s]+|[يك]/gu;

export function normalizeText(text: string): string {
  let value = (text ?? "").toLowerCase();
  value = value.replace(NORM_RE, (match) => {
    if (match === "ي") return "ی";
    if (match === "ك") return "ک";
    if (match.length === 1) {
      const c = match.charCodeAt(0);
      if ((c >= 0x064b && c <= 0x065f) || c === 0x0670) return "";
      if (c === 0x200c) return " ";
    }
    return " ";
  });
  return value.replace(/\s+/g, " ").trim();
}

let keywordPairs: Array<[string, string]> | null = null;
function getKeywordPairs(): Array<[string, string]> {
  if (!keywordPairs) {
    keywordPairs = COMPUTER_KEYWORDS.map(
      (k) => [normalizeText(k), k] as [string, string],
    ).filter(([normalized]) => normalized.length > 0);
  }
  return keywordPairs;
}

export function calculateRelevance(text: string): [number, string[]] {
  const normalized = normalizeText(text);
  const matched: string[] = [];
  for (const [normalizedKeyword, original] of getKeywordPairs()) {
    if (normalized.includes(normalizedKeyword)) {
      matched.push(original);
    }
  }
  const count = matched.length;
  let score = 0;
  if (count >= 3) score = 25;
  else if (count === 2) score = 20;
  else if (count === 1) score = 15;
  return [score, matched];
}

export function validateSourceUrl(sourceUrl: string): boolean {
  if (!sourceUrl) return false;
  try {
    if (/\s/.test(sourceUrl)) return false;
    const parsed = new URL(sourceUrl.trim());
    if (parsed.protocol.toLowerCase() !== "https:") return false;
    if (!parsed.hostname) return false;
    if (parsed.username || parsed.password) return false;
    if (parsed.port && parsed.port !== "443") return false;
    return true;
  } catch {
    return false;
  }
}

export function calculateFreshness(publishedAt: string): [number, string | null] {
  if (!publishedAt) {
    return [4, "تاریخ انتشار مشخص نیست."];
  }
  const ms = parseTimestamp(publishedAt);
  if (!ms) {
    return [4, "تاریخ انتشار قابل تشخیص نیست."];
  }
  const now = Date.now();
  const ageDays = (now - ms) / 86400000;
  if (ageDays < -1) return [3, "تاریخ انتشار در آینده ثبت شده است."];
  if (ageDays <= 7) return [10, null];
  if (ageDays <= 30) return [7, "خبر بیش از یک هفته قدمت دارد."];
  if (ageDays <= 45) return [4, "خبر نسبتاً قدیمی است."];
  return [0, "خبر قدیمی است و باید بررسی شود."];
}

export function calculateTitleQuality(title: string): [number, string | null] {
  const value = (title ?? "").trim();
  const length = Array.from(value).length;
  if (length >= 15 && length <= 120) return [10, null];
  if (length >= 8 && length < 15) return [6, "عنوان کوتاه است."];
  if (length > 120 && length <= 180) return [6, "عنوان طولانی است."];
  return [2, "عنوان نیاز به بازنویسی دارد."];
}

export function calculateBodyQuality(rawText: string): [number, string | null] {
  const lines = (rawText || "").split("\n");
  const body = lines.slice(1).join("\n").trim();
  const withoutLinks = body.replace(/https?:\/\/\S+/g, "").trim();
  const meaningfulLength = Array.from(withoutLinks).length;
  if (meaningfulLength >= 250) return [10, null];
  if (meaningfulLength >= 100) return [8, null];
  if (meaningfulLength >= 50) return [5, "توضیحات کوتاه است."];
  return [2, "توضیحات کافی برای ارزیابی وجود ندارد."];
}

export function calculateEventCompleteness(
  category: string,
  eventData: Record<string, unknown> | null | undefined,
): [number, string[]] {
  const eventCategories = new Set([
    "event",
    "competition",
    "workshop",
    "opportunity",
  ]);
  if (!eventCategories.has(category)) {
    return [10, []];
  }
  const details = eventData || {};
  const requiredFields: Array<[string, string]> = [
    ["date", "تاریخ برگزاری"],
    ["organizer", "برگزارکننده"],
    ["registration_url", "لینک ثبت‌نام"],
    ["venue", "محل برگزاری"],
    ["deadline", "مهلت ثبت‌نام"],
  ];
  let completed = 0;
  const missing: string[] = [];
  for (const [key, label] of requiredFields) {
    const value = details[key];
    if (value != null && String(value).trim()) completed += 1;
    else missing.push(label);
  }
  return [completed * 2, missing];
}

export function tokenSimilarity(textA: string, textB: string): number {
  return tokenSimilaritySets(
    new Set(normalizeText(textA).split(" ").filter(Boolean)),
    new Set(normalizeText(textB).split(" ").filter(Boolean)),
  );
}

function tokenSimilaritySets(a: Set<string>, b: Set<string>): number {
  if (a.size === 0 || b.size === 0) return 0;
  let intersection = 0;
  const [small, large] = a.size <= b.size ? [a, b] : [b, a];
  for (const word of small) {
    if (large.has(word)) intersection += 1;
  }
  const union = a.size + b.size - intersection;
  return union === 0 ? 0 : intersection / union;
}

/**
 * Longest-common-substring recursion (Ratcliff/Obershelp), equivalent to
 * Python's difflib.SequenceMatcher(...).ratio() without autojunk.
 */
export function sequenceMatcherRatio(a: string, b: string): number {
  if (a.length === 0 && b.length === 0) return 1.0;
  const total = a.length + b.length;
  if (total === 0) return 1.0;
  const blocks: Array<[number, number, number]> = [];
  collectMatchingBlocks(a, b, 0, a.length, 0, b.length, blocks);
  let matched = 0;
  for (const [, , len] of blocks) matched += len;
  return (2 * matched) / total;
}

function collectMatchingBlocks(
  a: string,
  b: string,
  i1: number,
  i2: number,
  j1: number,
  j2: number,
  out: Array<[number, number, number]>,
): void {
  if (i1 >= i2 || j1 >= j2) return;
  const found = longestMatch(a, b, i1, i2, j1, j2);
  if (!found) return;
  const [ia, ib, len] = found;
  collectMatchingBlocks(a, b, i1, ia, j1, ib, out);
  out.push([ia, ib, len]);
  collectMatchingBlocks(a, b, ia + len, i2, ib + len, j2, out);
}

function longestMatch(
  a: string,
  b: string,
  i1: number,
  i2: number,
  j1: number,
  j2: number,
): [number, number, number] | null {
  const n = i2 - i1;
  const m = j2 - j1;
  if (n <= 0 || m <= 0) return null;
  // Rolling DP: best[i] = length of longest common suffix ending at a[i-1], b[j-1]
  let prev = new Int32Array(m + 1);
  let cur = new Int32Array(m + 1);
  let bestLen = 0;
  let bestI = i1;
  let bestJ = j1;
  for (let i = 1; i <= n; i++) {
    const ca = a.charCodeAt(i1 + i - 1);
    for (let j = 1; j <= m; j++) {
      if (ca === b.charCodeAt(j1 + j - 1)) {
        cur[j] = prev[j - 1] + 1;
        if (cur[j] > bestLen) {
          bestLen = cur[j];
          bestI = i1 + i - bestLen;
          bestJ = j1 + j - bestLen;
        }
      } else {
        cur[j] = 0;
      }
    }
    const tmp = prev;
    prev = cur;
    cur = tmp;
    cur.fill(0);
  }
  if (bestLen === 0) return null;
  return [bestI, bestJ, bestLen];
}

export interface PreviousDraft {
  id: number;
  status?: string;
  title?: string;
  raw_text?: string;
}

export function findNearDuplicate(
  title: string,
  rawText: string,
  previousDrafts: PreviousDraft[],
  excludeId: number | null = null,
): { draft_id: number; similarity: number } | null {
  const newTitle = normalizeText(title);
  const newText = normalizeText(rawText);
  const newWords = new Set(newText.split(" ").filter(Boolean));

  let bestMatch: { draft_id: number; similarity: number } | null = null;
  let bestScore = 0;

  for (const draft of previousDrafts) {
    if (excludeId != null && draft.id === excludeId) continue;
    const status = draft.status;
    if (status !== "pending" && status !== "approved" && status !== "published") {
      continue;
    }
    const oldWords = new Set(
      normalizeText(draft.raw_text ?? "").split(" ").filter(Boolean),
    );
    const bodyScore = tokenSimilaritySets(newWords, oldWords);
    // Neither duplicate rule can fire below 0.20 body similarity.
    if (bodyScore < 0.2) continue;

    const titleScore = sequenceMatcherRatio(
      newTitle,
      normalizeText(draft.title ?? ""),
    );
    const totalScore = titleScore * 0.55 + bodyScore * 0.45;
    const possibleDuplicate =
      (titleScore >= 0.92 && bodyScore >= 0.2) || totalScore >= 0.86;

    if (possibleDuplicate && totalScore > bestScore) {
      bestScore = totalScore;
      bestMatch = {
        draft_id: draft.id,
        similarity: Math.round(totalScore * 1000) / 10,
      };
    }
  }
  return bestMatch;
}

export interface Assessment {
  score: number;
  status: string;
  status_label: string;
  warnings: string[];
  checks: Record<string, unknown>;
  duplicate_of: number | null;
}

export function assessQuality(params: {
  title: string;
  rawText: string;
  category: string;
  sourceUrl?: string;
  publishedAt?: string;
  eventData?: Record<string, unknown> | null;
  previousDrafts?: PreviousDraft[];
  excludeId?: number | null;
}): Assessment {
  const {
    title,
    rawText,
    category,
    sourceUrl = "",
    publishedAt = "",
    eventData = null,
    previousDrafts = [],
    excludeId = null,
  } = params;

  const warnings: string[] = [];
  const checks: Record<string, unknown> = {};
  let score = 0;

  const languageOk = isPersian(rawText);
  checks["persian"] = languageOk;
  if (languageOk) score += 20;
  else warnings.push("متن فارسی کافی ندارد.");

  const [relevanceScore, matched] = calculateRelevance(`${title} ${rawText}`);
  score += relevanceScore;
  checks["relevance_score"] = relevanceScore;
  checks["matched_keywords"] = matched;
  if (relevanceScore === 0) {
    warnings.push("ارتباط محتوا با علوم کامپیوتر مشخص نیست.");
  }

  const [titleScore, titleWarning] = calculateTitleQuality(title);
  score += titleScore;
  checks["title_score"] = titleScore;
  if (titleWarning) warnings.push(titleWarning);

  const [bodyScore, bodyWarning] = calculateBodyQuality(rawText);
  score += bodyScore;
  checks["body_score"] = bodyScore;
  if (bodyWarning) warnings.push(bodyWarning);

  const sourceOk = validateSourceUrl(sourceUrl);
  checks["source_available"] = sourceOk;
  if (sourceOk) score += 15;
  else {
    warnings.push("لینک منبع معتبر از نظر ساختار HTTPS ثبت نشده است.");
  }

  const [freshnessScore, freshnessWarning] = calculateFreshness(publishedAt);
  score += freshnessScore;
  checks["freshness_score"] = freshnessScore;
  if (freshnessWarning) warnings.push(freshnessWarning);

  const [eventScore, missingEventFields] = calculateEventCompleteness(
    category,
    eventData,
  );
  score += eventScore;
  checks["event_score"] = eventScore;
  checks["missing_event_fields"] = missingEventFields;
  if (missingEventFields.length) {
    warnings.push("اطلاعات رویداد ناقص است: " + missingEventFields.join("، "));
  }

  const similar = findNearDuplicate(title, rawText, previousDrafts, excludeId);
  checks["possible_duplicate"] = similar;
  if (similar) {
    warnings.push(
      "احتمال محتوای مشابه با پیش‌نویس شماره " +
        `${similar.draft_id} وجود دارد ` +
        `(${similar.similarity}٪ شباهت متنی).`,
    );
  }

  const finalScore = Math.min(100, Math.max(0, score));

  let status: string;
  let statusLabel: string;
  if (finalScore >= 80) {
    status = "good";
    statusLabel = "کیفیت خوب";
  } else if (finalScore >= 60) {
    status = "review";
    statusLabel = "نیازمند بررسی";
  } else {
    status = "weak";
    statusLabel = "نیازمند اصلاح";
  }

  return {
    score: finalScore,
    status,
    status_label: statusLabel,
    warnings,
    checks,
    duplicate_of: similar ? similar.draft_id : null,
  };
}

export function formatQualityReport(assessment: Assessment): string {
  const lines: string[] = [
    "🧪 ارزیابی کیفیت محتوا",
    "",
    `امتیاز: ${assessment.score}/100`,
    `وضعیت: ${assessment.status_label}`,
    "",
  ];
  if (assessment.warnings.length) {
    lines.push("⚠️ موارد قابل بررسی:");
    for (const warning of assessment.warnings.slice(0, 6)) {
      lines.push(`• ${warning}`);
    }
  } else {
    lines.push("✅ مشکل مهمی در بررسی اولیه مشاهده نشد.");
  }
  lines.push("");
  lines.push("این امتیاز جایگزین بررسی انسانی و راستی‌آزمایی خبر نیست.");
  return lines.join("\n");
}

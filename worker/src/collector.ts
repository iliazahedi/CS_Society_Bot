/**
 * Multi-source Persian collector (port of news_collector.py v0.7.0).
 *
 * CPU-conscious design for the Workers free plan (10 ms CPU/invocation):
 *   - responses are truncated to the first MAX_PARSE_BYTES before parsing
 *     (feeds publish newest items first);
 *   - RSS/Atom and t.me/s/ pages are parsed with single-pass regex scans
 *     instead of a full DOM/tree parse.
 */

import {
  cleanHtml,
  decodeEntities,
  isPersian,
  normalizeUrl,
  parseTimestamp,
  toIsoSeconds,
  truncate,
} from "./util.ts";

export const MAX_RESPONSE_SIZE = 5 * 1024 * 1024;
export const MAX_PARSE_BYTES = 400 * 1024;
export const REQUEST_TIMEOUT_MS = 25_000;

/** Candidate cap per feed before sorting/slicing (CPU budget guard). */
export const MAX_CANDIDATES = 14;

import {
  MAX_ITEMS_TO_SCAN_PER_SOURCE,
  MAX_TELEGRAM_POSTS_TO_SCAN_PER_SOURCE,
  MAX_ARTICLE_AGE_DAYS,
} from "./settings.ts";

export {
  MAX_ITEMS_TO_SCAN_PER_SOURCE,
  MAX_TELEGRAM_POSTS_TO_SCAN_PER_SOURCE,
  MAX_ARTICLE_AGE_DAYS,
};

export interface SourceRecord {
  id: string;
  name: string;
  url: string;
  source_type: string;
  category: string;
  language: string;
  enabled: number;
  username?: string;
}

export interface Article {
  source_id: string;
  source_name: string;
  source_url: string;
  guid: string;
  title: string;
  summary: string;
  published_at: string;
  default_category: string;
}

const COMPUTER_KEYWORDS = [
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
  "امنیت اطلاعات",
  "امنیت شبکه",
  "الگوریتم",
  "داده کاوی",
  "داده‌کاوی",
  "علم داده",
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
  "مسابقات برنامه‌نویسی",
  "هکاتون",
  "پایتون",
  "سی پلاس پلاس",
  "سی‌پلاس‌پلاس",
  "انجمن علمی کامپیوتر",
  "انجمن علمی علوم کامپیوتر",
  "python",
  "programming",
  "computer science",
  "artificial intelligence",
  "machine learning",
  "deep learning",
  "cybersecurity",
  "cyber security",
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
  "c++",
  "iot",
  "ctf",
];

function normalizeSearchText(text: string): string {
  let value = (text || "").toLowerCase();
  value = value.replace(/ي/g, "ی").replace(/ك/g, "ک").replace(/\u200c/g, " ");
  value = value.replace(/\s+/g, " ");
  return value.trim();
}

// Normalized once at module load (was re-normalized per keyword per call).
const NORMALIZED_KEYWORDS: string[] = COMPUTER_KEYWORDS.map((keyword) =>
  normalizeSearchText(keyword),
).filter((keyword) => keyword.length > 0);

export function isComputerRelevant(text: string): boolean {
  const normalized = normalizeSearchText(text);
  for (const keyword of NORMALIZED_KEYWORDS) {
    if (normalized.includes(keyword)) return true;
  }
  return false;
}

function normalizeDatetime(value: string): string {
  if (!value) return "";
  const ms = parseTimestamp(value);
  if (!ms) return "";
  return toIsoSeconds(new Date(ms));
}

function getTimestamp(value: string): number {
  return parseTimestamp(normalizeDatetime(value));
}

function isRecent(publishedAt: string): boolean {
  const timestamp = getTimestamp(publishedAt);
  if (!timestamp) return true;
  const cutoff = Date.now() - MAX_ARTICLE_AGE_DAYS * 86400000;
  return timestamp >= cutoff;
}

async function downloadText(url: string): Promise<string> {
  const response = await fetch(url, {
    headers: {
      "User-Agent": "Mozilla/5.0 (compatible; CSSocietyBot/1.0)",
      "Accept-Language": "fa-IR,fa;q=0.9",
    },
    signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
    redirect: "follow",
  });
  if (!response.ok) {
    throw new Error(`HTTP ${response.status}`);
  }
  const buffer = await response.arrayBuffer();
  if (buffer.byteLength > MAX_RESPONSE_SIZE) {
    throw new Error("Response exceeds maximum permitted size.");
  }
  const slice = buffer.byteLength > MAX_PARSE_BYTES
    ? buffer.slice(0, MAX_PARSE_BYTES)
    : buffer;
  return new TextDecoder("utf-8", { fatal: false, ignoreBOM: false }).decode(slice);
}

// ------------------------------------------------------------
// RSS / Atom
// ------------------------------------------------------------

function stripCdata(value: string): string {
  const match = value.match(/^\s*<!\[CDATA\[([\s\S]*?)\]\]>\s*$/);
  return match ? match[1] : value;
}

const TAG_RE_CACHE = new Map<string, RegExp>();
function tagRe(name: string): RegExp {
  let re = TAG_RE_CACHE.get(name);
  if (!re) {
    re = new RegExp(`<${name}[^>]*>([\\s\\S]*?)<\\/${name}>`, "i");
    TAG_RE_CACHE.set(name, re);
  }
  return re;
}

function firstTag(block: string, names: string[]): string {
  for (const name of names) {
    const match = tagRe(name).exec(block);
    if (match) return stripCdata(match[1]);
  }
  return "";
}

function atomLink(block: string): string {
  // <link href="..."/> (Atom) — prefer rel="alternate" or no rel.
  const links = block.match(/<link\b[^>]*>/gi) || [];
  let fallback = "";
  for (const tag of links) {
    const hrefMatch = /href\s*=\s*"([^"]+)"/i.exec(tag);
    if (!hrefMatch) continue;
    const relMatch = /rel\s*=\s*"([^"]+)"/i.exec(tag);
    const rel = relMatch ? relMatch[1].toLowerCase() : "alternate";
    if (rel === "alternate") return hrefMatch[1];
    if (!fallback) fallback = hrefMatch[1];
  }
  return fallback;
}

function parseRssDate(block: string): string {
  for (const name of ["pubDate", "published", "updated", "dc:date", "date"]) {
    const raw = firstTag(block, [name]);
    if (raw) {
      const ms = Date.parse(decodeEntities(raw).trim());
      if (Number.isFinite(ms)) return toIsoSeconds(new Date(ms));
    }
  }
  return "";
}

export function parseRssFeed(xml: string): Article[] {
  const isAtom = /<entry[\s>]/i.test(xml) && !/<item[\s>]/i.test(xml);
  const tagName = isAtom ? "entry" : "item";
  const blockRe = new RegExp(
    `<${tagName}[\\s>][\\s\\S]*?<\\/${tagName}>`,
    "gi",
  );

  const articles: Article[] = [];
  let match: RegExpExecArray | null;
  while ((match = blockRe.exec(xml)) !== null) {
    const block = match[0];
    const rawTitle = firstTag(block, ["title"]);
    const title = truncate(cleanHtml(rawTitle), 250);
    if (!title) continue;

    let link = "";
    const linkText = firstTag(block, ["link"]);
    if (linkText) {
      link = cleanHtml(linkText);
    }
    if (!link) {
      link = atomLink(block);
    }
    if (!link) {
      const guid = firstTag(block, ["guid", "id"]);
      if (/^https?:\/\//i.test(guid)) link = guid;
    }
    link = normalizeUrl(link);
    if (!link) continue;

    // Persian headline required.
    if (!isPersian(title)) continue;

    // Cheap relevance check on the title first — most CS feeds match here
    // and we can skip normalizing the (much longer) summary.
    const titleRelevant = isComputerRelevant(title);

    let summaryRaw = firstTag(block, [
      "description",
      "summary",
      "content:encoded",
      "content",
    ]);
    // Bound the cleaning cost — summaries are truncated to 1500 anyway.
    if (summaryRaw.length > 1800) summaryRaw = summaryRaw.slice(0, 1800);
    let summary = cleanHtml(summaryRaw);
    if (!isPersian(summary)) {
      summary =
        "خلاصه فارسی در فید موجود نیست. برای مطالعه جزئیات به منبع اصلی مراجعه کنید.";
    }

    if (!titleRelevant && !isComputerRelevant(summary)) continue;

    const publishedAt = parseRssDate(block);
    if (!isRecent(publishedAt)) continue;

    const guidRaw = firstTag(block, ["guid", "id"]);
    articles.push({
      source_id: "",
      source_name: "",
      source_url: link,
      guid: guidRaw ? cleanHtml(guidRaw) : link,
      title,
      summary: truncate(summary, 1500),
      published_at: publishedAt,
      default_category: "",
    });

    // Early stop: feeds are newest-first, 16 candidates are enough to
    // pick the 15 freshest after sorting — keeps CPU inside budget.
    if (articles.length >= MAX_CANDIDATES) break;
  }

  articles.sort((a, b) => getTimestamp(b.published_at) - getTimestamp(a.published_at));
  return articles.slice(0, MAX_ITEMS_TO_SCAN_PER_SOURCE);
}

// ------------------------------------------------------------
// Public Telegram pages (t.me/s/)
// ------------------------------------------------------------

interface TelegramPost {
  post_ref: string;
  text: string;
  links: string[];
  published_at: string;
  permalink: string;
}

export function parseTelegramPage(html: string): TelegramPost[] {
  const positions: Array<{ ref: string; pos: number }> = [];
  const attrRe = /data-post="([^"]+)"/g;
  let m: RegExpExecArray | null;
  while ((m = attrRe.exec(html)) !== null) {
    positions.push({ ref: m[1], pos: m.index });
  }

  const posts: TelegramPost[] = [];
  for (let i = 0; i < positions.length; i++) {
    const start = positions[i].pos;
    const end = i + 1 < positions.length ? positions[i + 1].pos : html.length;
    const segment = html.slice(start, end);

    // Message text container.
    let text = "";
    const textMarker = segment.search(/class="[^"]*tgme_widget_message_text/);
    if (textMarker >= 0) {
      let textEnd = segment.length;
      const endMatch = segment
        .slice(textMarker)
        .search(
          /class="[^"]*tgme_widget_message_(meta|footer|reply|poll|media)/,
        );
      if (endMatch >= 0) textEnd = textMarker + endMatch;
      const textHtml = segment.slice(textMarker, textEnd);
      text = cleanHtml(textHtml, true);
    }

    // <time datetime="...">
    let publishedAt = "";
    const timeMatch = /<time[^>]*datetime="([^"]*)"/i.exec(segment);
    if (timeMatch) publishedAt = timeMatch[1];

    // Permalink on the date link.
    let permalink = "";
    const dateLink =
      /<a[^>]*href="([^"]+)"[^>]*class="[^"]*tgme_widget_message_date/i.exec(
        segment,
      ) ||
      /<a[^>]*class="[^"]*tgme_widget_message_date[^"]*"[^>]*href="([^"]+)"/i.exec(
        segment,
      );
    if (dateLink) permalink = dateLink[1];

    // External links inside the message text.
    const links: string[] = [];
    if (textMarker >= 0) {
      const anchorRe = /<a[^>]*href="([^"]+)"/g;
      let am: RegExpExecArray | null;
      const scope = segment.slice(
        textMarker,
        textMarker + Math.min(segment.length, 20000),
      );
      while ((am = anchorRe.exec(scope)) !== null) {
        links.push(decodeEntities(am[1]));
      }
    }

    if (text || permalink) {
      posts.push({
        post_ref: positions[i].ref,
        text,
        links,
        published_at: publishedAt,
        permalink,
      });
    }
    if (posts.length >= MAX_CANDIDATES) break;
  }
  return posts;
}

function buildTelegramArticle(
  source: SourceRecord,
  post: TelegramPost,
): Article | null {
  const text = post.text;
  if (!text) return null;
  if (!isPersian(text)) return null;
  if (!isComputerRelevant(text)) return null;
  if (!isRecent(post.published_at)) return null;

  const lines = text
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => line.length > 0);
  if (!lines.length) return null;

  const title = truncate(lines[0], 250);
  let summary = lines.slice(1).join("\n").trim();

  const relatedLinks: string[] = [];
  for (const link of post.links) {
    if (!/^https?:\/\//i.test(link)) continue;
    if (link.toLowerCase().includes("t.me/")) continue;
    if (!relatedLinks.includes(link)) relatedLinks.push(link);
  }
  if (relatedLinks.length) {
    summary += "\n\nپیوندهای مرتبط:\n" + relatedLinks.slice(0, 5).join("\n");
  }
  summary = truncate(summary, 1500);

  let permalink =
    post.permalink || `https://t.me/${post.post_ref}`;
  permalink = normalizeUrl(permalink);
  if (!permalink) return null;

  return {
    source_id: source.id,
    source_name: source.name,
    source_url: permalink,
    guid: post.post_ref,
    title,
    summary,
    published_at: normalizeDatetime(post.published_at),
    default_category: source.category,
  };
}

// ------------------------------------------------------------
// Dispatcher
// ------------------------------------------------------------

export async function fetchSource(
  source: SourceRecord,
): Promise<{ source: string; items: Article[]; error: string | null }> {
  try {
    if ((source.language || "fa") !== "fa") {
      throw new Error("Source is not configured for Persian.");
    }
    const html = await downloadText(source.url);
    let articles: Article[];

    if (source.source_type === "telegram") {
      const posts = parseTelegramPage(html);
      if (!posts.length) {
        throw new Error(
          "No Telegram posts found. The public page layout may have changed.",
        );
      }
      articles = posts
        .map((post) => buildTelegramArticle(source, post))
        .filter((a): a is Article => a != null);
      articles.sort(
        (a, b) => getTimestamp(b.published_at) - getTimestamp(a.published_at),
      );
      articles = articles.slice(0, MAX_TELEGRAM_POSTS_TO_SCAN_PER_SOURCE);
    } else if (source.source_type === "rss") {
      articles = parseRssFeed(html).map((article) => ({
        ...article,
        source_id: source.id,
        source_name: source.name,
        default_category: source.category,
      }));
    } else {
      throw new Error(`Unsupported source type: ${source.source_type}`);
    }

    return { source: source.name, items: articles, error: null };
  } catch (error) {
    console.error(
      `Source failed: ${source.name} | ${(error as Error).message}`,
    );
    return {
      source: source.name,
      items: [],
      error: (error as Error).name || "Error",
    };
  }
}

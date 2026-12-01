/**
 * CPU budget benchmark for the free Workers plan (10 ms CPU/invocation).
 *
 * Simulates the two hot paths of the Worker:
 *   1. Cron invocation  : parse one feed + create up to 2 auto drafts
 *                         (near-dup window = 10 previous drafts)
 *   2. Manual submission: full quality assessment (near-dup window = 60)
 *
 * Run: npm run bench
 */
import { parseRssFeed, parseTelegramPage } from "../src/collector.ts";
import { assessQuality, findNearDuplicate } from "../src/quality.ts";

function time(label: string, fn: () => unknown): number {
  const start = performance.now();
  fn();
  const elapsed = performance.now() - start;
  console.log(`${label}: ${elapsed.toFixed(2)} ms`);
  return elapsed;
}

// --- Synthetic RSS feed (~220 KB, newest first) ---
const items: string[] = [];
for (let i = 0; i < 60; i++) {
  const body = `خبر شماره ${i} در حوزه هوش مصنوعی، یادگیری ماشین، برنامه‌نویسی پایتون و توسعه نرم‌افزار. `.repeat(40);
  items.push(`
  <item>
    <title>عنوان خبر ${i} با موضوع الگوریتم و علم داده</title>
    <link>https://example.com/news/${i}?utm_source=feed</link>
    <guid>https://example.com/news/${i}</guid>
    <description><![CDATA[<p>${body}</p>]]></description>
    <pubDate>Mon, 30 Nov 2026 10:00:00 +0000</pubDate>
  </item>`);
}
const rssFeed = `<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>${items.join("")}</channel></rss>`;
console.log(`RSS feed size: ${(rssFeed.length / 1024).toFixed(0)} KB`);

// --- Synthetic Telegram page ---
const tgPosts: string[] = [];
for (let i = 0; i < 30; i++) {
  const text = `متن پست ${i} درباره رویداد دانشگاهی، کارگاه نرم‌افزار و مسابقات برنامه‌نویسی. `.repeat(60);
  tgPosts.push(`
<div class="tgme_widget_message" data-post="channel/${1000 + i}">
  <div class="tgme_widget_message_text js-message_text">${text}
    <a href="https://example.com/${i}">لینک</a>
  </div>
  <a class="tgme_widget_message_date" href="https://t.me/channel/${1000 + i}">
    <time datetime="2026-11-28T10:00:00+00:00">Nov 28</time>
  </a>
</div>`);
}
const tgPage = `<html><body>${tgPosts.join("")}</body></html>`;

// --- Previous drafts ---
function makePrevious(count: number) {
  return Array.from({ length: count }, (_, i) => ({
    id: i + 1,
    status: i % 3 === 0 ? "pending" : "published",
    title: `برگزاری کارگاه هوش مصنوعی شماره ${i} در دانشگاه`,
    raw_text:
      `کارگاه هوش مصنوعی شماره ${i}\n\nاین کارگاه در حوزه یادگیری ماشین و پردازش زبان طبیعی برگزار می‌شود و ثبت‌نام از طریق سایت انجمن علمی کامپیوتر امکان‌پذیر است. `.repeat(3),
  }));
}
const previous60 = makePrevious(60);
const previous10 = makePrevious(10);

const newTitle = "برگزاری کارگاه یادگیری عمیق در دانشگاه شریف";
const newText =
  "کارگاه یادگیری عمیق\n\n" +
  "این کارگاه در حوزه شبکه‌های عصبی و پردازش تصویر برگزار می‌شود و علاقه‌مندان می‌توانند از طریق وب‌سایت انجمن ثبت‌نام کنند. ".repeat(2);

function autoQuality() {
  return assessQuality({
    title: newTitle,
    rawText: newText,
    category: "event",
    sourceUrl: "https://example.com/x",
    publishedAt: new Date().toISOString(),
    previousDrafts: previous10,
  });
}

function manualQuality() {
  return assessQuality({
    title: newTitle,
    rawText: newText,
    category: "event",
    sourceUrl: "https://example.com/x",
    publishedAt: new Date().toISOString(),
    previousDrafts: previous60,
  });
}

// ============================================================
// Path 1: cron invocation (first run in this process ≈ cold isolate)
// ============================================================
console.log("\n--- cron path (parse + 1 auto draft, cold) ---");
const cronStart = performance.now();
parseRssFeed(rssFeed);
autoQuality();
const cronCold = performance.now() - cronStart;
console.log(`cron cold composition: ${cronCold.toFixed(2)} ms`);

// Warm repeats
const rssMs = time("parseRssFeed (warm)", () => parseRssFeed(rssFeed));
const tgMs = time("parseTelegramPage (warm)", () => parseTelegramPage(tgPage));
const autoMs = time("auto assessQuality (warm)", () => autoQuality());

// ============================================================
// Path 2: manual webhook submission (quality with 60-draft window)
// ============================================================
console.log("\n--- manual submission path ---");
const manualCold = time("manual assessQuality (cold)", () => manualQuality());
const manualWarm = time("manual assessQuality (warm)", () => manualQuality());
const dupWarm = time("findNearDuplicate(60) (warm)", () =>
  findNearDuplicate(newTitle, newText, previous60),
);

// ============================================================
console.log("\n--- summary ---");
const budget = 10;
const cronTotal = Math.max(cronCold, rssMs + autoMs);
const manualTotal = Math.max(manualCold, manualWarm);
console.log(`worst cron path:      ${cronTotal.toFixed(2)} ms / ${budget} ms`);
console.log(`worst manual path:    ${manualTotal.toFixed(2)} ms / ${budget} ms`);
console.log(`telegram parse:       ${tgMs.toFixed(2)} ms / ${budget} ms`);

if (cronTotal > budget || manualTotal > budget || tgMs > budget) {
  console.warn("❌  Exceeds the free-plan CPU budget.");
  process.exitCode = 1;
} else if (cronTotal > budget * 0.8 || manualTotal > budget * 0.8) {
  console.warn("⚠️  Within budget but close (over 80%).");
} else {
  console.log("✅  Comfortably inside the free-plan CPU budget.");
}

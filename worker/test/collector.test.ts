import { test } from "node:test";
import assert from "node:assert/strict";
import { parseRssFeed, parseTelegramPage, isComputerRelevant } from "../src/collector.ts";

const RSS_FEED = `<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">
<channel>
  <title>نمونه</title>
  <item>
    <title>انتشار هوش مصنوعی جدید گوگل برای برنامه‌نویسی</title>
    <link>https://example.com/ai-news?utm_source=feed</link>
    <guid>https://example.com/ai-news</guid>
    <description><![CDATA[<p>مدل جدید یادگیری ماشین برای کمک به توسعه‌دهندگان نرم‌افزار معرفی شد.</p>]]></description>
    <pubDate>Mon, 30 Nov 2026 10:00:00 +0000</pubDate>
  </item>
  <item>
    <title>News about cooking pasta</title>
    <link>https://example.com/pasta</link>
    <description>A recipe for pasta.</description>
    <pubDate>Mon, 30 Nov 2026 09:00:00 +0000</pubDate>
  </item>
  <item>
    <title>مروری بر الگوریتم‌های نوین داده کاوی</title>
    <link>https://example.com/data-mining</link>
    <description>در این مقاله به بررسی روش‌های علم داده و پردازش زبان می‌پردازیم.</description>
    <pubDate>Mon, 30 Nov 2026 08:00:00 +0000</pubDate>
  </item>
  <item>
    <title>خبر قدیمی فناوری اطلاعات</title>
    <link>https://example.com/old</link>
    <description>خبری قدیمی درباره فناوری اطلاعات و نرم‌افزار.</description>
    <pubDate>Mon, 01 Sep 2025 08:00:00 +0000</pubDate>
  </item>
</channel>
</rss>`;

test("parseRssFeed keeps Persian CS-relevant, recent items only", () => {
  const articles = parseRssFeed(RSS_FEED);
  assert.equal(articles.length, 2);
  assert.equal(
    articles[0].title,
    "انتشار هوش مصنوعی جدید گوگل برای برنامه‌نویسی",
  );
  // utm params stripped
  assert.equal(articles[0].source_url, "https://example.com/ai-news");
  // newest first
  assert.equal(articles[1].title, "مروری بر الگوریتم‌های نوین داده کاوی");
});

test("parseRssFeed handles Atom entries", () => {
  const atom = `<?xml version="1.0"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <title>کارگاه امنیت سایبری و اینترنت اشیا</title>
    <link href="https://example.com/iot-workshop"/>
    <id>tag:example.com,2026:iot</id>
    <summary>کارگاه عملی در حوزه امنیت شبکه و اینترنت اشیا برگزار می‌شود.</summary>
    <updated>2026-11-29T12:00:00Z</updated>
  </entry>
</feed>`;
  const articles = parseRssFeed(atom);
  assert.equal(articles.length, 1);
  assert.equal(articles[0].source_url, "https://example.com/iot-workshop");
  assert.ok(articles[0].published_at.startsWith("2026-11-29"));
});

const TELEGRAM_PAGE = `<!DOCTYPE html>
<html><body>
<div class="tgme_widget_message" data-post="sharif_prm/123">
  <div class="tgme_widget_message_text js-message_text">
    <b>فراخوان ثبت‌نام هکاتون برنامه‌نویسی</b><br>
    ثبت‌نام تیم‌ها تا ۲۰ آذر ادامه دارد.<br>
    <a href="https://example.com/hackathon-register">لینک ثبت‌نام</a>
  </div>
  <a class="tgme_widget_message_date" href="https://t.me/sharif_prm/123">
    <time datetime="2026-11-28T10:00:00+00:00">Nov 28</time>
  </a>
</div>
<div class="tgme_widget_message" data-post="sharif_prm/122">
  <div class="tgme_widget_message_text js-message_text">
    اطلاعیه عمومی درباره زمانبندی کلاس‌ها
  </div>
  <a class="tgme_widget_message_date" href="https://t.me/sharif_prm/122">
    <time datetime="2026-11-27T08:00:00+00:00">Nov 27</time>
  </a>
</div>
</body></html>`;

test("parseTelegramPage extracts posts with text, links and time", () => {
  const posts = parseTelegramPage(TELEGRAM_PAGE);
  assert.equal(posts.length, 2);
  assert.equal(posts[0].post_ref, "sharif_prm/123");
  assert.ok(posts[0].text.includes("هکاتون برنامه‌نویسی"));
  assert.ok(posts[0].text.includes("لینک ثبت‌نام"));
  assert.equal(posts[0].published_at, "2026-11-28T10:00:00+00:00");
  assert.equal(posts[0].permalink, "https://t.me/sharif_prm/123");
  assert.ok(posts[0].links.includes("https://example.com/hackathon-register"));
});

test("isComputerRelevant matches Persian and English keywords", () => {
  assert.equal(isComputerRelevant("اخبار هوش مصنوعی و یادگیری عمیق"), true);
  assert.equal(isComputerRelevant("a post about machine learning models"), true);
  assert.equal(isComputerRelevant("دستور پخت قورمه سبزی"), false);
});

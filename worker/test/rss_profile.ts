import { parseRssFeed } from "../src/collector.ts";
import { cleanHtml, isPersian, normalizeUrl } from "../src/util.ts";
import { isComputerRelevant } from "../src/collector.ts";

const items: string[] = [];
for (let i = 0; i < 60; i++) {
  const body = `خبر شماره ${i} در حوزه هوش مصنوعی، یادگیری ماشین، برنامه‌نویسی پایتون و توسعه نرم‌افزار. `.repeat(40);
  items.push(
    `<item><title>عنوان خبر ${i} با موضوع الگوریتم و علم داده</title><link>https://example.com/news/${i}?utm_source=feed</link><guid>https://example.com/news/${i}</guid><description><![CDATA[<p>${body}</p>]]></description><pubDate>Mon, 30 Nov 2026 10:00:00 +0000</pubDate></item>`,
  );
}
const rss = `<?xml version="1.0"?><rss><channel>${items.join("")}</channel></rss>`;

// COLD measurement (fresh process = cold)
const t0 = performance.now();
const result = parseRssFeed(rss);
console.log("COLD parseRssFeed:", (performance.now() - t0).toFixed(2), "ms →", result.length, "items");

// warm
for (let k = 0; k < 5; k++) parseRssFeed(rss);
const t1 = performance.now();
for (let k = 0; k < 20; k++) parseRssFeed(rss);
console.log("WARM parseRssFeed:", ((performance.now() - t1) / 20).toFixed(2), "ms");

// Section breakdown (warm)
const blockRe = /<item[\s>][\s\S]*?<\/item>/gi;
const blocks: string[] = [];
let m: RegExpExecArray | null;
while ((m = blockRe.exec(rss)) !== null) blocks.push(m[0]);

let t = performance.now();
const descs: string[] = [];
for (const b of blocks) {
  const dm = /<description[^>]*>([\s\S]*?)<\/description>/i.exec(b);
  descs.push(dm ? dm[1] : "");
}
console.log("  extract desc:", (performance.now() - t).toFixed(2), "ms");

t = performance.now();
const cleaned = descs.map((d) => cleanHtml(d.length > 4000 ? d.slice(0, 4000) : d));
console.log("  cleanHtml:", (performance.now() - t).toFixed(2), "ms");

t = performance.now();
for (const c of cleaned) {
  isPersian(c);
  isComputerRelevant(`title ${c}`);
}
console.log("  persian+relevance:", (performance.now() - t).toFixed(2), "ms");

t = performance.now();
for (const b of blocks) {
  const lm = /<link[^>]*>([\s\S]*?)<\/link>/i.exec(b);
  if (lm) normalizeUrl(lm[1]);
}
console.log("  links:", (performance.now() - t).toFixed(2), "ms");

import { test } from "node:test";
import assert from "node:assert/strict";
import {
  assessQuality,
  calculateFreshness,
  calculateRelevance,
  findNearDuplicate,
  formatQualityReport,
  normalizeText,
  sequenceMatcherRatio,
  tokenSimilarity,
  validateSourceUrl,
} from "../src/quality.ts";

test("normalizeText keeps Persian letters (critical for relevance)", () => {
  const normalized = normalizeText("برنامه‌نویسی پایتون!");
  assert.ok(normalized.includes("برنامه نویسی") || normalized.includes("برنامه‌نویسی".replace(/\u200c/g, " ")));
  assert.ok(normalized.includes("پایتون"));
  assert.ok(!normalized.includes("!"));
});

test("calculateRelevance scores keyword matches", () => {
  const [score, matched] = calculateRelevance(
    "کارگاه هوش مصنوعی و یادگیری ماشین با پایتون",
  );
  assert.ok(score >= 20);
  assert.ok(matched.length >= 2);

  const [zero] = calculateRelevance("درباره آشپزی و سفر");
  assert.equal(zero, 0);
});

test("validateSourceUrl accepts only clean https URLs", () => {
  assert.equal(validateSourceUrl("https://example.com/news"), true);
  assert.equal(validateSourceUrl("http://example.com"), false);
  assert.equal(validateSourceUrl("https://user:pass@example.com"), false);
  assert.equal(validateSourceUrl("https://example.com:8080"), false);
  assert.equal(validateSourceUrl("https://example.com/path with space"), false);
  assert.equal(validateSourceUrl(""), false);
  // Parity with Python: the quality check validates HTTPS structure only;
  // blocking local hosts is done separately by the source registry.
  assert.equal(validateSourceUrl("https://localhost/x"), true);
});

test("calculateFreshness tiers by age", () => {
  const fresh = new Date(Date.now() - 2 * 86400000).toISOString();
  const old = new Date(Date.now() - 40 * 86400000).toISOString();
  assert.equal(calculateFreshness(fresh)[0], 10);
  assert.equal(calculateFreshness(old)[0], 4);
  assert.equal(calculateFreshness("")[0], 4);
  assert.equal(calculateFreshness("garbage")[0], 4);
});

test("sequenceMatcherRatio matches difflib behavior on simple cases", () => {
  assert.equal(sequenceMatcherRatio("", ""), 1);
  assert.equal(sequenceMatcherRatio("abc", "abc"), 1);
  assert.equal(sequenceMatcherRatio("abcdef", "abcdef"), 1);
  const partial = sequenceMatcherRatio("همایش هوش مصنوعی ایران", "همایش هوش مصنوعی تهران");
  assert.ok(partial > 0.7 && partial < 1);
  assert.equal(sequenceMatcherRatio("abc", "xyz"), 0);
});

test("tokenSimilarity is Jaccard over normalized words", () => {
  assert.equal(tokenSimilarity("پایتون جالب", "پایتون جالب"), 1);
  assert.equal(tokenSimilarity("الف ب", "پ ت"), 0);
});

test("findNearDuplicate detects identical content", () => {
  const previous = [
    {
      id: 7,
      status: "published",
      title: "برگزاری کارگاه پایتون در دانشگاه شریف",
      raw_text: "کارگاه پایتون\n\nثبت نام از طریق لینک سایت دانشگاه",
    },
  ];
  const match = findNearDuplicate(
    "برگزاری کارگاه پایتون در دانشگاه شریف",
    "کارگاه پایتون\n\nثبت نام از طریق لینک سایت دانشگاه",
    previous,
  );
  assert.ok(match);
  assert.equal(match!.draft_id, 7);
  assert.ok(match!.similarity >= 86);
});

test("findNearDuplicate ignores rejected drafts and excludeId", () => {
  const previous = [
    { id: 3, status: "rejected", title: "خبر مشابه", raw_text: "متن مشابه کاملاً یکسان" },
    { id: 4, status: "pending", title: "خبر مشابه", raw_text: "متن مشابه کاملاً یکسان" },
  ];
  const match = findNearDuplicate(
    "خبر مشابه",
    "متن مشابه کاملاً یکسان",
    previous,
    4,
  );
  assert.equal(match, null);
});

test("assessQuality produces a full report", () => {
  const assessment = assessQuality({
    title: "انتشار نسخه جدید پایتون با قابلیت‌های تازه",
    rawText:
      "انتشار نسخه جدید پایتون با قابلیت‌های تازه\n\n" +
      "نسخه جدید زبان برنامه‌نویسی پایتون با بهبودهای هوش مصنوعی و یادگیری ماشین منتشر شد. " +
      "این نسخه تغییرات زیادی در بخش کامپایلر و کتابخانه استاندارد دارد و برای توسعه‌دهندگان نرم‌افزار مفید خواهد بود.",
    category: "news",
    sourceUrl: "https://example.com/python-news",
    publishedAt: new Date().toISOString(),
    previousDrafts: [],
  });

  assert.ok(assessment.score >= 80);
  assert.equal(assessment.status, "good");
  assert.equal(assessment.status_label, "کیفیت خوب");
  assert.ok(Array.isArray(assessment.warnings));

  const report = formatQualityReport(assessment);
  assert.ok(report.includes("امتیاز:"));
  assert.ok(report.includes("/100"));
});

test("assessQuality flags weak content", () => {
  const assessment = assessQuality({
    title: "ک",
    rawText: "hi",
    category: "news",
    sourceUrl: "",
    publishedAt: "",
    previousDrafts: [],
  });
  assert.ok(assessment.score < 60);
  assert.equal(assessment.status, "weak");
});

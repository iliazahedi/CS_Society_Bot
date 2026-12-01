import { test } from "node:test";
import assert from "node:assert/strict";
import {
  CATEGORIES,
  MAX_CONTENT_LENGTH,
  formatContent,
  getCategoryKeyboardData,
  parseContent,
} from "../src/templates.ts";

test("parseContent takes the first line as title", () => {
  const [title, body] = parseContent("عنوان اول\nبدنه متن\nخط سوم");
  assert.equal(title, "عنوان اول");
  assert.equal(body, "بدنه متن\nخط سوم");
});

test("parseContent enforces max length", () => {
  const long = "الف".repeat(MAX_CONTENT_LENGTH + 1);
  assert.throws(() => parseContent(long), /حداکثر طول متن/);
});

test("formatContent builds a templated post", () => {
  const [title, formatted] = formatContent(
    "news",
    "خبر مهم درباره هوش مصنوعی\nتوضیحات تکمیلی خبر",
  );
  assert.equal(title, "خبر مهم درباره هوش مصنوعی");
  assert.ok(formatted.startsWith("📰 اخبار فناوری"));
  assert.ok(formatted.includes("📍 عنوان: خبر مهم درباره هوش مصنوعی"));
  assert.ok(formatted.includes("#اخبار"));
  assert.ok(formatted.includes("#انجمن_علمی_کامپیوتر"));
  assert.ok(!formatted.includes("📋 اطلاعات رویداد"));
});

test("formatContent adds event details for event categories", () => {
  const [, formatted] = formatContent(
    "event",
    "کنفرانس نرم‌افزار\nتاریخ: ۲۵ آذر ۱۴۰۵",
  );
  assert.ok(formatted.includes("📋 اطلاعات رویداد:"));
  assert.ok(formatted.includes("📅 تاریخ برگزاری: ۲۵ آذر ۱۴۰۵"));
});

test("formatContent rejects unknown categories", () => {
  assert.throws(() => formatContent("nope", "متن"), /دسته‌بندی معتبر نیست/);
});

test("photo posts must stay within the 1024 caption limit", () => {
  const longBody = "متن ".repeat(400);
  assert.throws(
    () => formatContent("news", `عنوان\n${longBody}`, true),
    /۱۰۲۴/,
  );
});

test("category keyboard data covers all six categories", () => {
  const data = getCategoryKeyboardData();
  assert.equal(data.length, 6);
  for (const [key] of data) {
    assert.ok(Object.prototype.hasOwnProperty.call(CATEGORIES, key));
  }
});

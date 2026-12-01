import { test } from "node:test";
import assert from "node:assert/strict";
import {
  extractEventDetails,
  extractLinks,
  formatEventDetails,
} from "../src/eventParser.ts";

test("extracts labeled event fields", () => {
  const text = [
    "کارگاه پایتون",
    "تاریخ برگزاری: ۲۵ آذر ۱۴۰۵",
    "ساعت: ۱۰ صبح",
    "محل برگزاری: دانشکده کامپیوتر",
    "مهلت ثبت نام: ۲۰ آذر ۱۴۰۵",
    "هزینه: رایگان",
    "لینک ثبت نام: https://example.com/register",
  ].join("\n");

  const details = extractEventDetails(text);
  assert.equal(details["date"], "۲۵ آذر ۱۴۰۵");
  assert.equal(details["time"], "۱۰ صبح");
  assert.equal(details["venue"], "دانشکده کامپیوتر");
  assert.equal(details["deadline"], "۲۰ آذر ۱۴۰۵");
  assert.equal(details["fee"], "رایگان");
  assert.equal(details["registration_url"], "https://example.com/register");
});

test("normalizes Arabic yeh/kaf and ZWNJ in labels", () => {
  const text = "تاريخ برگزاری: 1405/10/1";
  const details = extractEventDetails(text);
  assert.equal(details["date"], "1405/10/1");
});

test("falls back to inline date extraction", () => {
  const details = extractEventDetails("همایش هوش مصنوعی در ۱۵ دی ۱۴۰۵ برگزار می‌شود");
  assert.equal(details["date"], "۱۵ دی ۱۴۰۵");
});

test("detects online / in-person format", () => {
  assert.equal(
    extractEventDetails("رویداد به صورت حضوری و آنلاین برگزار می‌شود")["format"],
    "حضوری و آنلاین",
  );
  assert.equal(
    extractEventDetails("کلاس به صورت مجازی برگزار می‌شود")["format"],
    "آنلاین / مجازی",
  );
});

test("never invents missing information", () => {
  const details = extractEventDetails("متن ساده بدون برچسب");
  assert.ok(!details["date"]);
  assert.ok(!details["venue"]);
  assert.deepEqual(details["other_links"], []);
});

test("extractLinks dedupes and trims trailing punctuation", () => {
  const links = extractLinks("لینک: https://a.com/x. و https://a.com/x دوباره https://b.com/y!");
  assert.deepEqual(links, ["https://a.com/x", "https://b.com/y"]);
});

test("formatEventDetails renders labeled lines only for present fields", () => {
  const lines = formatEventDetails({ date: "۲۵ آذر", other_links: ["https://x"] });
  assert.deepEqual(lines, ["📅 تاریخ برگزاری: ۲۵ آذر"]);
});

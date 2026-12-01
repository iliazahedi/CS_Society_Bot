import { test } from "node:test";
import assert from "node:assert/strict";
import {
  cleanHtml,
  contentFingerprint,
  decodeEntities,
  isPersian,
  normalizeUrl,
  truncate,
} from "../src/util.ts";

test("isPersian requires at least 5 Persian characters", () => {
  assert.equal(isPersian("سلام دنیا"), true);
  assert.equal(isPersian("hi hello"), false);
  assert.equal(isPersian("abcک"), false);
  assert.equal(isPersian(""), false);
});

test("decodeEntities handles named and numeric entities", () => {
  assert.equal(decodeEntities("a &amp; b &lt;c&gt; &#65; &#x42;"), 'a & b <c> A B');
  assert.equal(decodeEntities("no entities"), "no entities");
});

test("cleanHtml strips tags and collapses whitespace", () => {
  const html = "<p>Hello <b>world</b></p>\n<p>Line&nbsp;two</p>";
  assert.equal(cleanHtml(html), "Hello world Line two");
});

test("cleanHtml keeps newlines when requested", () => {
  const html = "<div>خط اول</div><div>خط دوم</div>";
  assert.equal(cleanHtml(html, true), "خط اول\nخط دوم");
});

test("normalizeUrl strips tracking params and fragment", () => {
  assert.equal(
    normalizeUrl("https://Example.com/Path/?utm_source=x&b=2&fbclid=abc#frag"),
    "https://example.com/Path/?b=2",
  );
  assert.equal(normalizeUrl("not a url"), "");
  assert.equal(normalizeUrl(""), "");
});

test("contentFingerprint is stable for whitespace/case variants", async () => {
  const a = await contentFingerprint("سلام   دنیا\n");
  const b = await contentFingerprint("سلام دنیا");
  assert.equal(a, b);
  assert.equal(a.length, 64);
  const c = await contentFingerprint("سلام دنیا!");
  assert.notEqual(a, c);
});

test("truncate counts code points", () => {
  assert.equal(truncate("abcdef", 3), "abc");
  assert.equal(truncate("کوتاه", 10), "کوتاه");
});

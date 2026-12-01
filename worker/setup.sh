#!/usr/bin/env bash
# ==============================================================
# CS Society Bot — راه‌اندازی یک‌مرحله‌ای روی Cloudflare (رایگان)
#
# کارهایی که انجام می‌دهد:
#   ۱. ورود به Cloudflare (اگر لازم باشد راهنمایی می‌کند)
#   ۲. ساخت دیتابیس D1 و فضای KV (در صورت نیاز)
#   ۳. درج خودکار شناسه‌ها در wrangler.toml
#   ۴. اعمال schema.sql روی D1 (جداول + منابع پیش‌فرض)
#   ۵. انتقال فهرست کاربران مجاز به KV
#
# اجرا:  bash setup.sh   (یا npm run setup)
# ==============================================================

set -euo pipefail
cd "$(dirname "$0")"

if [ -x "./node_modules/.bin/wrangler" ]; then
  WRANGLER="./node_modules/.bin/wrangler"
else
  WRANGLER="npx --yes wrangler"
fi

echo "🔎 بررسی ورود به Cloudflare..."
if ! $WRANGLER whoami >/dev/null 2>&1; then
  echo "👉 ابتدا وارد حساب Cloudflare شوید:"
  echo "     $WRANGLER login"
  echo "   (پلن رایگان کافی است؛ نیازی به کارت اعتباری نیست)"
  exit 1
fi
echo "✅ ورود برقرار است."

# ------------------------------------------------------------
# ۱) دیتابیس D1
# ------------------------------------------------------------
if grep -q 'database_id = "REPLACE_ME"' wrangler.toml; then
  echo "🗄  ساخت دیتابیس D1..."
  CREATE_OUT=$($WRANGLER d1 create cs-society-bot 2>&1 || true)
  DB_ID=$(printf '%s\n' "$CREATE_OUT" | grep -oE '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}' | head -1 || true)
  if [ -z "${DB_ID:-}" ]; then
    echo "$CREATE_OUT"
    echo "❌ نتوانستم شناسه D1 را پیدا کنم. اگر دیتابیس قبلاً ساخته شده،"
    echo "   شناسه آن را دستی در wrangler.toml (database_id) بگذارید."
    exit 1
  fi
  sed -i "s/database_id = \"REPLACE_ME\"/database_id = \"$DB_ID\"/" wrangler.toml
  echo "✅ database_id = $DB_ID"
else
  echo "ℹ️  database_id قبلاً تنظیم شده."
fi

# ------------------------------------------------------------
# ۲) فضای KV
# ------------------------------------------------------------
if grep -q '^id = "REPLACE_ME"' wrangler.toml; then
  echo "🗂  ساخت فضای KV..."
  KV_OUT=$($WRANGLER kv namespace create AUTH 2>&1 || true)
  KV_ID=$(printf '%s\n' "$KV_OUT" | grep -oE 'id = "[0-9a-f]{32}"' | head -1 | grep -oE '[0-9a-f]{32}' || true)
  if [ -z "${KV_ID:-}" ]; then
    echo "$KV_OUT"
    echo "❌ نتوانستم شناسه KV را پیدا کنم. آن را دستی در wrangler.toml بگذارید."
    exit 1
  fi
  sed -i "s/^id = \"REPLACE_ME\"/id = \"$KV_ID\"/" wrangler.toml
  echo "✅ kv id = $KV_ID"
else
  echo "ℹ️  شناسه KV قبلاً تنظیم شده."
fi

# ------------------------------------------------------------
# ۳) اعمال schema روی D1 (جداول + منابع پیش‌فرض)
# ------------------------------------------------------------
echo "📐 اعمال schema.sql روی D1..."
$WRANGLER d1 execute cs-society-bot --remote --file=./schema.sql --yes
echo "✅ جدول‌ها ساخته و منابع پیش‌فرض ثبت شدند."

# ------------------------------------------------------------
# ۴) انتقال فهرست کاربران مجاز به KV
# ------------------------------------------------------------
if [ -f "../authorized_users.json" ]; then
  echo "👥 انتقال authorized_users.json به KV..."
  $WRANGLER kv key put authorized_users --binding AUTH --path ../authorized_users.json --remote
  echo "✅ فهرست کاربران مجاز در KV ذخیره شد."
else
  echo "⚠️  فایل ../authorized_users.json پیدا نشد؛ فهرست خالی خواهد بود."
  echo "   بعداً با دستور /allow در تلگرام می‌توانید کاربر اضافه کنید."
fi

echo ""
echo "=============================================================="
echo "🎉 راه‌اندازی زیرساخت تمام شد!"
echo "=============================================================="
echo ""
echo "مرحله بعد (یک‌بار):"
echo "  ۱) متغیرها را در بخش [vars] فایل wrangler.toml ویرایش کنید:"
echo "       ADMIN_IDS, OWNER_ID, CHANNEL"
echo "  ۲) رمزها را ثبت کنید:"
echo "       $WRANGLER secret put BOT_TOKEN"
echo "       $WRANGLER secret put WEBHOOK_SECRET   # یک رشته تصادفی بلند"
echo "       $WRANGLER secret put SETUP_TOKEN      # یک رشته تصادفی کوتاه"
echo "  ۳) استقرار:"
echo "       npm run deploy"
echo "  ۴) راه‌اندازی webhook (مرورگر یا curl):"
echo "       https://<your-worker>.workers.dev/__setup?token=<SETUP_TOKEN>"
echo ""
echo "راهنمای کامل: worker/README.md"

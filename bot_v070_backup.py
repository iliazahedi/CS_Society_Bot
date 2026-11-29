
"""
CS Society Bot
Version: 0.6.0

Features:
- Telegram bot
- Admin authentication
- Admin panel
- Manual text/photo submission
- RSS news collection
- Automatic RSS scheduling
- Source management
- Category classification
- Duplicate detection
- SQLite storage
- Draft editing
- Main admin approval
- Controlled publication
"""

import asyncio
import logging

from telegram import (
    Update,
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)

from telegram.error import TelegramError

from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

from config import (
    BOT_TOKEN,
    ADMIN_IDS,
    OWNER_ID,
    TEST_CHANNEL,
    validate_config,
)

from database import (
    init_db,
    create_draft,
    get_draft,
    approve_draft,
    reject_draft,
    mark_published,
    get_recent_drafts,
    update_pending_draft,
    DuplicateContentError,
)

from templates import (
    CATEGORIES,
    format_content,
    get_category_keyboard_data,
    MAX_CONTENT_LENGTH,
)

from sources import (
    RSS_SOURCES,
    COLLECTION_INTERVAL_SECONDS,
    MAX_NEW_ITEMS_PER_SOURCE,
)

from news_collector import collect_all_sources


# =====================================================
# 1. LOGGING
# =====================================================

logging.basicConfig(
    format=(
        "%(asctime)s - %(name)s - "
        "%(levelname)s - %(message)s"
    ),
    level=logging.INFO,
)

logger = logging.getLogger(__name__)


# Prevent two simultaneous RSS collections
RSS_COLLECTION_LOCK = asyncio.Lock()


# =====================================================
# 2. AUTHENTICATION
# =====================================================

def is_admin(user_id):

    return (
        user_id is not None
        and user_id in ADMIN_IDS
    )


def is_owner(user_id):

    return (
        user_id is not None
        and user_id == OWNER_ID
    )


# =====================================================
# 3. CHANNEL REFERENCE
# =====================================================

def get_channel_reference():

    value = TEST_CHANNEL.strip()

    if not value:
        return None

    if value.lstrip("-").isdigit():
        return int(value)

    return value


# =====================================================
# 4. CHANNEL DIAGNOSTICS
# =====================================================

async def get_channel_report(bot):

    channel_reference = get_channel_reference()

    if channel_reference is None:
        return "⚠️ کانال آزمایشی تنظیم نشده است."

    try:

        channel = await bot.get_chat(
            channel_reference
        )

        if channel.type != "channel":
            return "❌ مقصد انتخاب‌شده کانال نیست."

        bot_info = await bot.get_me()

        member = await bot.get_chat_member(
            chat_id=channel.id,
            user_id=bot_info.id,
        )

        if member.status == "creator":

            is_channel_admin = True
            can_post = True

        elif member.status == "administrator":

            is_channel_admin = True

            can_post = bool(
                getattr(
                    member,
                    "can_post_messages",
                    False,
                )
            )

        else:

            is_channel_admin = False
            can_post = False

        return (
            "📢 گزارش کانال\n\n"
            f"نام: {channel.title}\n"
            f"شناسه: {channel.id}\n"
            f"ربات: @{bot_info.username}\n\n"
            f"مدیر کانال: "
            f"{'✅' if is_channel_admin else '❌'}\n"
            f"مجوز انتشار: "
            f"{'✅' if can_post else '❌'}\n\n"
            + (
                "🟢 کانال آماده انتشار است."
                if is_channel_admin and can_post
                else "🔴 دسترسی ربات را بررسی کن."
            )
        )

    except TelegramError as error:

        logger.exception(
            "Channel diagnostic failed."
        )

        return (
            "❌ بررسی کانال ناموفق بود.\n"
            f"نوع خطا: {type(error).__name__}"
        )


# =====================================================
# 5. KEYBOARDS
# =====================================================

def admin_keyboard():

    return InlineKeyboardMarkup([

        [
            InlineKeyboardButton(
                "📝 ثبت محتوای جدید",
                callback_data="admin:new",
            )
        ],

        [
            InlineKeyboardButton(
                "🌐 جمع‌آوری اخبار",
                callback_data="admin:fetch",
            )
        ],

        [
            InlineKeyboardButton(
                "📊 وضعیت ربات",
                callback_data="admin:status",
            )
        ],

        [
            InlineKeyboardButton(
                "📢 بررسی کانال",
                callback_data="admin:channel",
            )
        ],

        [
            InlineKeyboardButton(
                "📚 سوابق محتوا",
                callback_data="admin:history",
            )
        ],

        [
            InlineKeyboardButton(
                "🆔 شناسه من",
                callback_data="admin:myid",
            )
        ],

    ])


def category_keyboard():

    buttons = []

    for key, label in get_category_keyboard_data():

        buttons.append([
            InlineKeyboardButton(
                label,
                callback_data=f"content:category:{key}",
            )
        ])

    return InlineKeyboardMarkup(buttons)


def draft_keyboard(
    draft_id,
    approved=False,
):

    if approved:

        keyboard = [

            [
                InlineKeyboardButton(
                    "🔄 تلاش مجدد برای انتشار",
                    callback_data=f"draft:publish:{draft_id}",
                )
            ]

        ]

    else:

        keyboard = [

            [
                InlineKeyboardButton(
                    "✏️ ویرایش پیش‌نویس",
                    callback_data=f"draft:edit:{draft_id}",
                )
            ],

            [
                InlineKeyboardButton(
                    "✅ تأیید و انتشار",
                    callback_data=f"draft:approve:{draft_id}",
                )
            ],

            [
                InlineKeyboardButton(
                    "❌ رد محتوا",
                    callback_data=f"draft:reject:{draft_id}",
                )
            ],

        ]

    return InlineKeyboardMarkup(keyboard)


# =====================================================
# 6. CATEGORY CLASSIFICATION
# =====================================================

def classify_article(
    title,
    summary,
    default_category,
):

    text = f"{title} {summary}".casefold()

    competition_keywords = (
        "competition",
        "contest",
        "hackathon",
        "olympiad",
        "icpc",
        "مسابقه",
        "المپیاد",
        "هکاتون",
        "رقابت علمی",
    )

    event_keywords = (
        "conference",
        "seminar",
        "webinar",
        "workshop",
        "event",
        "symposium",
        "همایش",
        "سمینار",
        "وبینار",
        "رویداد",
        "کارگاه",
    )

    if any(
        word in text
        for word in competition_keywords
    ):
        return "competition"

    if any(
        word in text
        for word in event_keywords
    ):
        return "event"

    if default_category in CATEGORIES:
        return default_category

    return "news"


# =====================================================
# 7. ADMIN REVIEW MESSAGE
# =====================================================

async def send_review(
    bot,
    draft,
):

    if OWNER_ID is None:

        raise RuntimeError(
            "Main administrator is not configured."
        )

    if draft.get("media_file_id"):

        await bot.send_photo(
            chat_id=OWNER_ID,
            photo=draft["media_file_id"],
            caption=(
                f"🖼 پوستر پیش‌نویس شماره {draft['id']}"
            ),
        )

    review_text = (

        "📥 پیش‌نویس جدید برای بررسی\n\n"

        f"🆔 شناسه محتوا: {draft['id']}\n"

        f"📂 دسته‌بندی: "
        f"{CATEGORIES[draft['category']]['name']}\n"

    )

    if draft.get("source_name"):

        review_text += (
            f"🌐 منبع: {draft['source_name']}\n"
        )

    if draft.get("source_published_at"):

        review_text += (
            f"🕒 تاریخ منبع: "
            f"{draft['source_published_at']}\n"
        )

    review_text += (
        "\n----------------------\n\n"
        f"{draft['formatted_text']}\n\n"
        "----------------------\n\n"
        "برای انتشار باید تأیید کنی."
    )

    await bot.send_message(
        chat_id=OWNER_ID,
        text=review_text,
        reply_markup=draft_keyboard(
            draft["id"]
        ),
    )


# =====================================================
# 8. RSS SOURCE LIST
# =====================================================

def get_sources_text():

    enabled = [
        source
        for source in RSS_SOURCES
        if source.get("enabled")
    ]

    lines = [
        "🌐 منابع خبری فعال\n"
    ]

    for index, source in enumerate(
        enabled,
        start=1,
    ):

        category = CATEGORIES.get(
            source["category"],
            {},
        ).get(
            "name",
            source["category"],
        )

        lines.append(
            f"{index}. {source['name']}\n"
            f"📂 {category}\n"
            f"🔗 {source['url']}\n"
        )

    lines.append(
        f"📊 تعداد منابع فعال: {len(enabled)}"
    )

    return "\n".join(lines)


# =====================================================
# 9. RSS COLLECTION ENGINE
# =====================================================

async def run_rss_collection(bot):
    """
    Collect articles and create pending drafts.

    No article is automatically published.
    """

    if OWNER_ID is None:

        return {
            "created": 0,
            "duplicates": 0,
            "errors": 1,
            "notifications_failed": 0,
        }

    async with RSS_COLLECTION_LOCK:

        results = await collect_all_sources()

        created = 0
        duplicates = 0
        errors = 0
        notifications_failed = 0

        for feed_result in results:

            if feed_result["error"]:

                errors += 1

                logger.error(
                    "Source failed: %s | %s",
                    feed_result["source"],
                    feed_result["error"],
                )

                continue

            created_from_source = 0

            for article in feed_result["items"]:

                if (
                    created_from_source
                    >= MAX_NEW_ITEMS_PER_SOURCE
                ):
                    break

                try:

                    category = classify_article(
                        article["title"],
                        article["summary"],
                        article["default_category"],
                    )

                    raw_text = (

                        f"{article['title']}\n\n"

                        f"{article['summary']}\n\n"

                        f"منبع: {article['source_name']}\n"

                        f"لینک اصلی: {article['source_url']}"

                    )

                    title, formatted_text = format_content(
                        category,
                        raw_text,
                    )

                    draft_id = create_draft(

                        author_id=0,

                        category=category,

                        title=title,

                        raw_text=raw_text,

                        formatted_text=formatted_text,

                        source_id=article["source_id"],

                        source_name=article["source_name"],

                        source_url=article["source_url"],

                        source_published_at=article["published_at"],

                    )

                except DuplicateContentError:

                    duplicates += 1
                    continue

                except Exception:

                    logger.exception(
                        "Failed to create RSS draft."
                    )

                    errors += 1
                    continue

                draft = get_draft(draft_id)

                created += 1
                created_from_source += 1

                try:

                    await send_review(
                        bot,
                        draft,
                    )

                except TelegramError:

                    notifications_failed += 1

                    logger.exception(
                        "Could not notify owner. Draft ID: %s",
                        draft_id,
                    )

                except Exception:

                    notifications_failed += 1

                    logger.exception(
                        "Unexpected review notification error."
                    )

        return {

            "created": created,

            "duplicates": duplicates,

            "errors": errors,

            "notifications_failed": notifications_failed,

        }


# =====================================================
# 10. COLLECTION REPORT
# =====================================================

def format_collection_report(result):

    return (

        "🌐 گزارش جمع‌آوری اخبار\n\n"

        f"✅ پیش‌نویس‌های جدید: {result['created']}\n"

        f"♻️ موارد تکراری: {result['duplicates']}\n"

        f"⚠️ خطاهای دریافت یا پردازش: {result['errors']}\n"

        f"📨 خطاهای ارسال به ادمین: "
        f"{result['notifications_failed']}\n\n"

        "هیچ محتوایی بدون تأیید ادمین اصلی منتشر نشده است."

    )


# =====================================================
# 11. MANUAL RSS COLLECTION
# =====================================================

async def fetchnews_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    user = update.effective_user
    chat = update.effective_chat
    message = update.effective_message

    if not user or not chat or not message:
        return

    if chat.type != "private" or not is_admin(user.id):

        await message.reply_text(
            "⛔ دسترسی غیرمجاز."
        )

        return

    await message.reply_text(
        "🔎 در حال بررسی منابع خبری...\n"
        "لطفاً تا پایان عملیات ربات را روشن نگه دار."
    )

    try:

        result = await run_rss_collection(
            context.bot
        )

        await message.reply_text(
            format_collection_report(result)
        )

    except Exception:

        logger.exception(
            "Manual RSS collection failed."
        )

        await message.reply_text(
            "❌ جمع‌آوری اخبار با خطا مواجه شد. "
            "گزارش خطا را در PyCharm بررسی کن."
        )


# =====================================================
# 12. SCHEDULED RSS COLLECTION
# =====================================================

async def scheduled_rss_fetch(
    context: ContextTypes.DEFAULT_TYPE,
):

    logger.info(
        "Scheduled RSS collection started."
    )

    try:

        result = await run_rss_collection(
            context.bot
        )

        report = format_collection_report(
            result
        )

        if result["created"] > 0 or result["errors"] > 0:

            await context.bot.send_message(
                chat_id=OWNER_ID,
                text=(
                    "⏰ گزارش جمع‌آوری خودکار\n\n"
                    + report
                ),
            )

        logger.info(
            "RSS collection complete: %s",
            result,
        )

    except Exception:

        logger.exception(
            "Scheduled RSS collection failed."
        )


# =====================================================
# 13. ADMIN SOURCES COMMAND
# =====================================================

async def sources_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    user = update.effective_user
    chat = update.effective_chat
    message = update.effective_message

    if not user or not chat or not message:
        return

    if chat.type != "private" or not is_admin(user.id):

        await message.reply_text(
            "⛔ دسترسی غیرمجاز."
        )

        return

    await message.reply_text(
        get_sources_text()
    )


# =====================================================
# 14. CATEGORY KEYBOARD
# =====================================================

def category_keyboard():

    buttons = []

    for key, label in get_category_keyboard_data():

        buttons.append([

            InlineKeyboardButton(
                label,
                callback_data=f"content:category:{key}",
            )

        ])

    return InlineKeyboardMarkup(buttons)


# =====================================================
# 15. ADMIN KEYBOARD
# =====================================================

def admin_keyboard():

    return InlineKeyboardMarkup([

        [
            InlineKeyboardButton(
                "📝 ثبت محتوای جدید",
                callback_data="admin:new",
            )
        ],

        [
            InlineKeyboardButton(
                "🌐 جمع‌آوری اخبار",
                callback_data="admin:fetch",
            )
        ],

        [
            InlineKeyboardButton(
                "📊 وضعیت ربات",
                callback_data="admin:status",
            )
        ],

        [
            InlineKeyboardButton(
                "📢 بررسی کانال",
                callback_data="admin:channel",
            )
        ],

        [
            InlineKeyboardButton(
                "📚 سوابق محتوا",
                callback_data="admin:history",
            )
        ],

        [
            InlineKeyboardButton(
                "🆔 شناسه من",
                callback_data="admin:myid",
            )
        ],

    ])


# =====================================================
# 16. DRAFT KEYBOARD
# =====================================================

def draft_keyboard(
    draft_id,
    approved=False,
):

    if approved:

        keyboard = [

            [
                InlineKeyboardButton(
                    "🔄 تلاش مجدد برای انتشار",
                    callback_data=f"draft:publish:{draft_id}",
                )
            ]

        ]

    else:

        keyboard = [

            [
                InlineKeyboardButton(
                    "✏️ ویرایش پیش‌نویس",
                    callback_data=f"draft:edit:{draft_id}",
                )
            ],

            [
                InlineKeyboardButton(
                    "✅ تأیید و انتشار",
                    callback_data=f"draft:approve:{draft_id}",
                )
            ],

            [
                InlineKeyboardButton(
                    "❌ رد محتوا",
                    callback_data=f"draft:reject:{draft_id}",
                )
            ],

        ]

    return InlineKeyboardMarkup(keyboard)


# =====================================================
# 17. PUBLISH APPROVED CONTENT
# =====================================================

async def publish_approved_draft(
    draft,
    context,
):

    channel_reference = get_channel_reference()

    if channel_reference is None:

        return (
            False,
            "کانال آزمایشی تنظیم نشده است.",
            True,
        )

    if draft["status"] != "approved":

        return (
            False,
            "محتوا تأیید نشده است.",
            False,
        )

    try:

        if (
            draft.get("media_type") == "photo"
            and draft.get("media_file_id")
        ):

            sent_message = await context.bot.send_photo(

                chat_id=channel_reference,

                photo=draft["media_file_id"],

                caption=draft["formatted_text"],

            )

        else:

            sent_message = await context.bot.send_message(

                chat_id=channel_reference,

                text=draft["formatted_text"],

                disable_web_page_preview=False,

            )

    except TelegramError as error:

        logger.exception(
            "Publishing failed for draft %s",
            draft["id"],
        )

        return (
            False,
            f"خطای تلگرام: {type(error).__name__}",
            True,
        )

    updated = mark_published(
        draft_id=draft["id"],
        channel_message_id=sent_message.message_id,
    )

    if not updated:

        return (
            False,
            "پیام ارسال شد ولی ذخیره وضعیت در دیتابیس ناموفق بود. "
            "قبل از تلاش مجدد کانال را بررسی کن.",
            False,
        )

    return (
        True,
        sent_message.message_id,
        False,
    )


# =====================================================
# 18. START COMMAND
# =====================================================

async def start(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    user = update.effective_user
    message = update.effective_message

    if not user or not message:
        return

    await message.reply_text(
        f"سلام {user.first_name} 👋\n\n"

        "به دستیار رسانه‌ای انجمن علمی کامپیوتر خوش آمدی.\n\n"

        "📰 اخبار فناوری\n"
        "🤖 هوش مصنوعی\n"
        "🔐 امنیت سایبری\n"
        "🎓 رویدادهای دانشگاهی\n"
        "🏆 مسابقات علمی\n"
        "💻 کارگاه‌ها و دوره‌های آموزشی\n\n"

        "برای راهنما /help را بفرست."
    )


# =====================================================
# 19. HELP COMMAND
# =====================================================

async def help_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    message = update.effective_message

    if not message:
        return

    await message.reply_text(
        "📌 دستورات ربات\n\n"

        "/start - شروع\n"
        "/help - راهنما\n"
        "/myid - شناسه تلگرام\n"
        "/ping - وضعیت ربات\n"
        "/admin - پنل مدیریت\n"
        "/new - ثبت محتوای دستی\n"
        "/cancel - لغو عملیات\n"
        "/fetchnews - جمع‌آوری اخبار\n"
        "/sources - مشاهده منابع خبری\n"
        "/checkchannel - بررسی کانال"
    )


# =====================================================
# 20. MY ID
# =====================================================

async def my_id(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    user = update.effective_user
    chat = update.effective_chat
    message = update.effective_message

    if not user or not chat or not message:
        return

    if chat.type != "private":

        await message.reply_text(
            "این دستور را در گفت‌وگوی خصوصی اجرا کن."
        )

        return

    await message.reply_text(
        f"شناسه تلگرام شما:\n{user.id}"
    )


# =====================================================
# 21. PING
# =====================================================

async def ping(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    message = update.effective_message

    if message:

        await message.reply_text(
            "✅ ربات آنلاین است."
        )


# =====================================================
# 22. ADMIN COMMAND
# =====================================================

async def admin_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    user = update.effective_user
    chat = update.effective_chat
    message = update.effective_message

    if not user or not chat or not message:
        return

    if chat.type != "private" or not is_admin(user.id):

        await message.reply_text(
            "⛔ دسترسی غیرمجاز."
        )

        return

    await message.reply_text(
        "🛡 پنل مدیریت انجمن علمی کامپیوتر",
        reply_markup=admin_keyboard(),
    )


# =====================================================
# 23. START MANUAL CONTENT
# =====================================================

async def start_new_content(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    user = update.effective_user
    chat = update.effective_chat
    message = update.effective_message

    if not user or not chat or not message:
        return

    if chat.type != "private" or not is_admin(user.id):

        await message.reply_text(
            "⛔ اجازه ثبت محتوا را نداری."
        )

        return

    context.user_data["content_state"] = "awaiting_content"

    context.user_data.pop(
        "editing_draft_id",
        None,
    )

    await message.reply_text(
        "📝 متن محتوا یا پوستر همراه توضیحات را ارسال کن.\n\n"
        "خط اول: عنوان\n"
        "خطوط بعدی: توضیحات و لینک منبع\n\n"
        "برای لغو /cancel را بفرست."
    )


# =====================================================
# 24. RECEIVE MANUAL CONTENT
# =====================================================

async def receive_content(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    user = update.effective_user
    chat = update.effective_chat
    message = update.effective_message

    if not user or not chat or not message:
        return

    if chat.type != "private" or not is_admin(user.id):
        return

    editing_id = context.user_data.get(
        "editing_draft_id"
    )

    state = context.user_data.get(
        "content_state"
    )

    if not editing_id and state != "awaiting_content":
        return

    if message.photo:

        raw_text = (
            message.caption or ""
        ).strip()

        media_file_id = message.photo[-1].file_id
        media_type = "photo"

        if not raw_text:

            await message.reply_text(
                "لطفاً توضیحات را در Caption عکس قرار بده."
            )

            return

    else:

        raw_text = (
            message.text or ""
        ).strip()

        media_file_id = None
        media_type = None

    if not raw_text:

        await message.reply_text(
            "متن محتوا خالی است."
        )

        return

    if len(raw_text) > MAX_CONTENT_LENGTH:

        await message.reply_text(
            f"حداکثر طول متن {MAX_CONTENT_LENGTH} کاراکتر است."
        )

        return

    # Existing draft editing
    if editing_id:

        draft = get_draft(editing_id)

        if not draft or draft["status"] != "pending":

            context.user_data.pop(
                "editing_draft_id",
                None,
            )

            await message.reply_text(
                "این پیش‌نویس قابل ویرایش نیست."
            )

            return

        try:

            title, formatted_text = format_content(
                draft["category"],
                raw_text,
                has_media=bool(media_file_id),
            )

            updated = update_pending_draft(

                draft_id=editing_id,

                title=title,

                raw_text=raw_text,

                formatted_text=formatted_text,

                media_file_id=media_file_id,

                media_type=media_type,

            )

            if not updated:

                await message.reply_text(
                    "ویرایش انجام نشد."
                )

                return

        except (DuplicateContentError, ValueError) as error:

            await message.reply_text(
                f"⚠️ {error}"
            )

            return

        context.user_data.pop(
            "editing_draft_id",
            None,
        )

        updated_draft = get_draft(
            editing_id
        )

        await message.reply_text(
            "✅ پیش‌نویس ویرایش شد."
        )

        try:

            await send_review(
                context.bot,
                updated_draft,
            )

        except TelegramError:

            logger.exception(
                "Updated draft notification failed."
            )

        return

    # New draft preparation
    context.user_data["draft_text"] = raw_text

    context.user_data["draft_media_file_id"] = media_file_id

    context.user_data["draft_media_type"] = media_type

    context.user_data["content_state"] = "awaiting_category"

    await message.reply_text(
        "📂 دسته‌بندی محتوا را انتخاب کن:",
        reply_markup=category_keyboard(),
    )


# =====================================================
# 25. CANCEL
# =====================================================

async def cancel(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    for key in (
        "content_state",
        "draft_text",
        "draft_media_file_id",
        "draft_media_type",
        "editing_draft_id",
    ):

        context.user_data.pop(
            key,
            None,
        )

    message = update.effective_message

    if message:

        await message.reply_text(
            "✅ عملیات لغو شد."
        )


# =====================================================
# 26. CATEGORY CALLBACK
# =====================================================

async def category_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    query = update.callback_query
    user = update.effective_user
    chat = update.effective_chat

    if not query or not user:
        return

    if not chat or chat.type != "private" or not is_admin(user.id):

        await query.answer(
            "⛔ دسترسی غیرمجاز.",
            show_alert=True,
        )

        return

    if context.user_data.get("content_state") != "awaiting_category":

        await query.answer(
            "فرایند ثبت محتوا منقضی شده است.",
            show_alert=True,
        )

        return

    category = query.data.split(":")[-1]

    if category not in CATEGORIES:

        await query.answer(
            "دسته‌بندی نامعتبر است.",
            show_alert=True,
        )

        return

    raw_text = context.user_data.get(
        "draft_text"
    )

    if not raw_text:

        await query.answer(
            "متن محتوا پیدا نشد.",
            show_alert=True,
        )

        return

    media_file_id = context.user_data.get(
        "draft_media_file_id"
    )

    media_type = context.user_data.get(
        "draft_media_type"
    )

    try:

        title, formatted_text = format_content(
            category,
            raw_text,
            has_media=bool(media_file_id),
        )

        draft_id = create_draft(

            author_id=user.id,

            category=category,

            title=title,

            raw_text=raw_text,

            formatted_text=formatted_text,

            media_file_id=media_file_id,

            media_type=media_type,

        )

    except DuplicateContentError as error:

        await query.answer(
            f"محتوای مشابه با شناسه {error.existing_id} وجود دارد.",
            show_alert=True,
        )

        return

    except ValueError as error:

        await query.answer(
            str(error)[:180],
            show_alert=True,
        )

        return

    for key in (
        "content_state",
        "draft_text",
        "draft_media_file_id",
        "draft_media_type",
    ):

        context.user_data.pop(
            key,
            None,
        )

    await query.answer()

    await query.edit_message_text(
        f"✅ پیش‌نویس شماره {draft_id} ذخیره شد.\n"
        "در انتظار بررسی ادمین اصلی است."
    )

    draft = get_draft(draft_id)

    try:

        await send_review(
            context.bot,
            draft,
        )

    except TelegramError:

        logger.exception(
            "Manual draft notification failed."
        )

        await message_if_available(
            context.bot,
            user.id,
            "⚠️ پیش‌نویس ذخیره شد اما اطلاع‌رسانی به ادمین ناموفق بود."
        )


# =====================================================
# 27. SAFE NOTIFICATION
# =====================================================

async def message_if_available(
    bot,
    chat_id,
    text,
):

    try:

        await bot.send_message(
            chat_id=chat_id,
            text=text,
        )

    except TelegramError:

        logger.exception(
            "Notification delivery failed."
        )


# =====================================================
# 28. DRAFT REVIEW CALLBACK
# =====================================================

async def draft_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    query = update.callback_query
    user = update.effective_user
    chat = update.effective_chat

    if not query or not user:
        return

    if not is_owner(user.id):

        await query.answer(
            "⛔ فقط ادمین اصلی اجازه این عملیات را دارد.",
            show_alert=True,
        )

        return

    if not chat or chat.type != "private":

        await query.answer(
            "این عملیات فقط در گفت‌وگوی خصوصی مجاز است.",
            show_alert=True,
        )

        return

    parts = query.data.split(":")

    if len(parts) != 3:

        await query.answer(
            "درخواست نامعتبر است.",
            show_alert=True,
        )

        return

    action = parts[1]

    try:

        draft_id = int(parts[2])

    except ValueError:

        await query.answer(
            "شناسه نامعتبر است.",
            show_alert=True,
        )

        return

    draft = get_draft(draft_id)

    if not draft:

        await query.answer(
            "محتوا پیدا نشد.",
            show_alert=True,
        )

        return

    # -------------------------------------------------
    # EDIT
    # -------------------------------------------------

    if action == "edit":

        if draft["status"] != "pending":

            await query.answer(
                "فقط پیش‌نویس در انتظار تأیید قابل ویرایش است.",
                show_alert=True,
            )

            return

        context.user_data["editing_draft_id"] = draft_id

        await query.answer()

        await query.edit_message_text(
            f"✏️ ویرایش پیش‌نویس شماره {draft_id}\n\n"
            "نسخه جدید متن یا عکس همراه توضیحات را ارسال کن.\n"
            "برای حذف پوستر فقط متن را بفرست.\n"
            "برای لغو /cancel را ارسال کن."
        )

        return

    # -------------------------------------------------
    # APPROVE
    # -------------------------------------------------

    if action == "approve":

        if draft["status"] != "pending":

            await query.answer(
                "این محتوا قبلاً بررسی شده است.",
                show_alert=True,
            )

            return

        updated = approve_draft(
            draft_id,
            user.id,
        )

        if not updated:

            await query.answer(
                "تغییر وضعیت محتوا ناموفق بود.",
                show_alert=True,
            )

            return

        draft = get_draft(draft_id)

        await query.answer(
            "محتوا تأیید شد."
        )

        await query.edit_message_text(
            f"در حال انتشار محتوای {draft_id}..."
        )

        success, result, can_retry = (
            await publish_approved_draft(
                draft,
                context,
            )
        )

        if success:

            await query.edit_message_text(
                f"✅ محتوا منتشر شد.\n"
                f"شناسه پیام کانال: {result}"
            )

            await message_if_available(
                context.bot,
                draft["author_id"],
                f"✅ محتوای شماره {draft_id} منتشر شد."
            )

        else:

            await query.edit_message_text(
                f"⚠️ انتشار ناموفق بود.\n\n{result}",
                reply_markup=(
                    draft_keyboard(
                        draft_id,
                        approved=True,
                    )
                    if can_retry
                    else None
                ),
            )

        return

    # -------------------------------------------------
    # RETRY
    # -------------------------------------------------

    if action == "publish":

        if draft["status"] == "published":

            await query.answer(
                "این محتوا قبلاً منتشر شده است.",
                show_alert=True,
            )

            return

        if draft["status"] != "approved":

            await query.answer(
                "این محتوا تأیید نشده است.",
                show_alert=True,
            )

            return

        await query.answer(
            "در حال تلاش مجدد..."
        )

        success, result, can_retry = (
            await publish_approved_draft(
                draft,
                context,
            )
        )

        if success:

            await query.edit_message_text(
                f"✅ محتوا منتشر شد.\n"
                f"شناسه پیام: {result}"
            )

        else:

            await query.edit_message_text(
                f"⚠️ انتشار ناموفق بود.\n\n{result}",
                reply_markup=(
                    draft_keyboard(
                        draft_id,
                        approved=True,
                    )
                    if can_retry
                    else None
                ),
            )

        return

    # -------------------------------------------------
    # REJECT
    # -------------------------------------------------

    if action == "reject":

        if draft["status"] != "pending":

            await query.answer(
                "این محتوا قبلاً بررسی شده است.",
                show_alert=True,
            )

            return

        updated = reject_draft(
            draft_id,
            user.id,
        )

        if not updated:

            await query.answer(
                "رد محتوا ناموفق بود.",
                show_alert=True,
            )

            return

        await query.answer(
            "محتوا رد شد."
        )

        await query.edit_message_text(
            f"❌ محتوای شماره {draft_id} رد شد."
        )

        await message_if_available(
            context.bot,
            draft["author_id"],
            f"❌ محتوای شماره {draft_id} رد شد."
        )


# =====================================================
# 29. ADMIN CALLBACK
# =====================================================

async def admin_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    query = update.callback_query
    user = update.effective_user
    chat = update.effective_chat

    if not query or not user:
        return

    if not is_admin(user.id):

        await query.answer(
            "⛔ دسترسی غیرمجاز.",
            show_alert=True,
        )

        return

    if not chat or chat.type != "private":

        await query.answer(
            "این پنل فقط در گفت‌وگوی خصوصی قابل استفاده است.",
            show_alert=True,
        )

        return

    await query.answer()

    if query.data == "admin:home":

        await query.edit_message_text(
            "🛡 پنل مدیریت انجمن",
            reply_markup=admin_keyboard(),
        )

    elif query.data == "admin:new":

        context.user_data["content_state"] = "awaiting_content"

        context.user_data.pop(
            "editing_draft_id",
            None,
        )

        await query.edit_message_text(
            "📝 متن یا پوستر همراه توضیحات را ارسال کن.\n"
            "برای لغو /cancel را بفرست."
        )

    elif query.data == "admin:fetch":

        await query.edit_message_text(
            "🔎 جمع‌آوری اخبار آغاز شد..."
        )

        result = await run_rss_collection(
            context.bot
        )

        await query.edit_message_text(
            format_collection_report(result),
            reply_markup=admin_keyboard(),
        )

    elif query.data == "admin:status":

        bot_info = await context.bot.get_me()

        await query.edit_message_text(
            "📊 وضعیت ربات\n\n"
            "🟢 آنلاین\n"
            f"🤖 @{bot_info.username}\n"
            f"🆔 {bot_info.id}\n"
            f"👮 تعداد مدیران: {len(ADMIN_IDS)}\n"
            f"👑 ادمین اصلی: "
            f"{'تنظیم شده' if OWNER_ID else 'تنظیم نشده'}\n"
            f"📢 کانال: {TEST_CHANNEL or 'تنظیم نشده'}\n"
            f"🌐 منابع RSS: "
            f"{sum(1 for s in RSS_SOURCES if s['enabled'])}",
            reply_markup=admin_keyboard(),
        )

    elif query.data == "admin:channel":

        report = await get_channel_report(
            context.bot
        )

        await query.edit_message_text(
            report,
            reply_markup=admin_keyboard(),
        )

    elif query.data == "admin:myid":

        await query.edit_message_text(
            f"🆔 شناسه شما:\n{user.id}",
            reply_markup=admin_keyboard(),
        )

    elif query.data == "admin:history":

        if not is_owner(user.id):

            await query.edit_message_text(
                "⛔ سوابق فقط برای ادمین اصلی قابل مشاهده است.",
                reply_markup=admin_keyboard(),
            )

            return

        drafts = get_recent_drafts(10)

        if not drafts:

            history_text = "📚 هنوز محتوایی ثبت نشده است."

        else:

            history_text = "📚 آخرین محتواها\n\n"

            for draft in drafts:

                category_name = CATEGORIES.get(
                    draft["category"],
                    {},
                ).get(
                    "name",
                    draft["category"],
                )

                source = draft.get("source_name") or "ارسال دستی"

                history_text += (
                    f"🆔 {draft['id']}\n"
                    f"📍 {draft['title']}\n"
                    f"📂 {category_name}\n"
                    f"🌐 {source}\n"
                    f"وضعیت: {draft['status']}\n"
                    "--------------------\n"
                )

        await query.edit_message_text(
            history_text,
            reply_markup=admin_keyboard(),
        )


# =====================================================
# 30. CHECK CHANNEL COMMAND
# =====================================================

async def check_channel_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    user = update.effective_user
    chat = update.effective_chat
    message = update.effective_message

    if not user or not chat or not message:
        return

    if chat.type != "private" or not is_admin(user.id):

        await message.reply_text(
            "⛔ دسترسی غیرمجاز."
        )

        return

    report = await get_channel_report(
        context.bot
    )

    await message.reply_text(report)


# =====================================================
# 31. POST INIT
# =====================================================

async def post_init(
    application: Application,
):

    bot_info = await application.bot.get_me()

    commands = [

        BotCommand("start", "شروع"),

        BotCommand("help", "راهنما"),

        BotCommand("myid", "شناسه تلگرام"),

        BotCommand("ping", "وضعیت ربات"),

        BotCommand("admin", "پنل مدیریت"),

        BotCommand("new", "ثبت محتوا"),

        BotCommand("cancel", "لغو عملیات"),

        BotCommand("fetchnews", "جمع‌آوری اخبار"),

        BotCommand("sources", "منابع خبری"),

        BotCommand("checkchannel", "بررسی کانال"),

    ]

    await application.bot.set_my_commands(
        commands
    )

    # Schedule RSS collection every hour.
    if application.job_queue is not None:

        application.job_queue.run_repeating(

            scheduled_rss_fetch,

            interval=COLLECTION_INTERVAL_SECONDS,

            first=COLLECTION_INTERVAL_SECONDS,

            name="rss_collector",

        )

        logger.info(
            "RSS scheduler enabled. Interval: %s seconds",
            COLLECTION_INTERVAL_SECONDS,
        )

    else:

        logger.error(
            "JobQueue is unavailable. "
            "Install python-telegram-bot[job-queue]."
        )

    logger.info(
        "Bot connected: @%s | ID: %s",
        bot_info.username,
        bot_info.id,
    )

    logger.info(
        "Registered admins: %s",
        len(ADMIN_IDS),
    )


# =====================================================
# 32. ERROR HANDLER
# =====================================================

async def error_handler(
    update: object,
    context: ContextTypes.DEFAULT_TYPE,
):

    logger.error(
        "Update processing error.",
        exc_info=context.error,
    )


# =====================================================
# 33. MAIN
# =====================================================

def main():

    validate_config()

    init_db()

    logger.info(
        "Database initialized."
    )

    application = (

        Application.builder()

        .token(BOT_TOKEN)

        .post_init(post_init)

        .build()

    )

    # Basic commands
    application.add_handler(
        CommandHandler("start", start)
    )

    application.add_handler(
        CommandHandler("help", help_command)
    )

    application.add_handler(
        CommandHandler("myid", my_id)
    )

    application.add_handler(
        CommandHandler("ping", ping)
    )

    # Admin commands
    application.add_handler(
        CommandHandler("admin", admin_command)
    )

    application.add_handler(
        CommandHandler("new", start_new_content)
    )

    application.add_handler(
        CommandHandler("cancel", cancel)
    )

    application.add_handler(
        CommandHandler("fetchnews", fetchnews_command)
    )

    application.add_handler(
        CommandHandler("sources", sources_command)
    )

    application.add_handler(
        CommandHandler("checkchannel", check_channel_command)
    )

    # Photo messages
    application.add_handler(
        MessageHandler(
            filters.PHOTO,
            receive_content,
        )
    )

    # Text messages
    application.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            receive_content,
        )
    )

    # Admin panel
    application.add_handler(
        CallbackQueryHandler(
            admin_callback,
            pattern=r"^admin:",
        )
    )

    # Category selection
    application.add_handler(
        CallbackQueryHandler(
            category_callback,
            pattern=r"^content:category:",
        )
    )

    # Draft approval
    application.add_handler(
        CallbackQueryHandler(
            draft_callback,
            pattern=r"^draft:(edit|approve|reject|publish):\d+$",
        )
    )

    application.add_error_handler(
        error_handler
    )

    logger.info(
        "Starting CS Society Bot v0.6.0..."
    )

    application.run_polling(
        allowed_updates=Update.ALL_TYPES,
        drop_pending_updates=False,
    )


# =====================================================
# 34. ENTRY POINT
# =====================================================

if __name__ == "__main__":

    main()

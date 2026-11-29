
"""
=========================================================
CS SOCIETY BOT
Version: 1.1.0
=========================================================

Features:
1. Telegram bot connection
2. JSON allowlist-based user authorization
3. Admin authentication
4. Main administrator authorization
4. Interactive admin panel
5. Persian RSS collection
6. Persian university Telegram collection
7. Dynamic source management
8. Manual text submission
9. Poster submission
10. Category classification
11. Event information extraction
12. Quality scoring
13. Near-duplicate detection
14. SQLite content management
15. Draft editing
16. Admin approval and rejection
17. Controlled channel publishing
18. Scheduled news collection
19. Event reports
20. Quality reports

All publications require main administrator approval.
"""

import asyncio
import logging
import re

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

# =========================================================
# PROJECT CONFIGURATION
# =========================================================

from config import (
    BOT_TOKEN,
    ADMIN_IDS,
    OWNER_ID,
    TEST_CHANNEL,
    validate_config,
)

from access_control import (
    initialize_access_file,
    is_authorized_user,
)

# =========================================================
# DATABASE
# =========================================================

from database import (
    init_db,
    create_draft,
    get_draft,
    approve_draft,
    reject_draft,
    mark_published,
    get_recent_drafts,
    update_pending_draft,
    update_quality_assessment,
    search_events,
    get_quality_summary,
    DuplicateContentError,
)

# =========================================================
# CONTENT TEMPLATES
# =========================================================

from templates import (
    CATEGORIES,
    EVENT_CATEGORIES,
    format_content,
    get_category_keyboard_data,
    MAX_CONTENT_LENGTH,
)

# =========================================================
# EVENT PARSER
# =========================================================

from event_parser import (
    extract_event_details,
)

# =========================================================
# NEWS SOURCES
# =========================================================

from sources import (
    RSS_SOURCES,
    COLLECTION_INTERVAL_SECONDS,
    MAX_NEW_ITEMS_PER_SOURCE,
)

# =========================================================
# SOURCE MANAGER
# =========================================================

from source_manager import (
    init_source_manager,
    get_all_sources,
    get_enabled_sources,
    get_source,
    add_source,
    set_source_enabled,
    delete_source,
)

# =========================================================
# NEWS COLLECTOR
# =========================================================

from news_collector import (
    fetch_source,
)

# =========================================================
# QUALITY CONTROL
# =========================================================

from quality_control import (
    assess_quality,
    format_quality_report,
    is_persian_content,
)


# =========================================================
# 1. LOGGING CONFIGURATION
# =========================================================

logging.basicConfig(
    format=(
        "%(asctime)s - %(name)s - "
        "%(levelname)s - %(message)s"
    ),
    level=logging.INFO,
)

logger = logging.getLogger(__name__)

# Prevent simultaneous collection jobs.
COLLECTION_LOCK = asyncio.Lock()


# =========================================================
# 2. AUTHENTICATION
# =========================================================

def is_admin(user_id: int | None) -> bool:

    return (
        user_id is not None
        and user_id in ADMIN_IDS
    )


def is_owner(user_id: int | None) -> bool:

    return (
        user_id is not None
        and user_id == OWNER_ID
    )


def access_identity_message(user) -> str:
    """Build the private identity/access message shown to unapproved users."""
    username = (
        f"@{user.username}"
        if user.username
        else "تنظیم نشده"
    )

    return (
        "🔐 بررسی دسترسی ربات\n\n"
        "🆔 شناسه عددی تلگرام: "
        f"{user.id}\n"
        f"👤 نام کاربری: {username}\n"
        f"📛 نام نمایشی: {user.full_name}\n\n"
        "⛔ دسترسی شما هنوز فعال نشده است.\n\n"
        "برای فعال‌سازی، شناسه عددی بالا را برای مدیر اصلی ربات ارسال کن.\n"
        "پس از ثبت شناسه در فایل `authorized_users.json`، دسترسی شما فعال می‌شود.\n"
        "نام کاربری صرفاً جهت شناسایی است و ملاک دسترسی نیست. "
        "پس از تغییر نام کاربری نیز دسترسی شما حفظ می‌شود. "
    )


async def deny_unauthorized_update(update: Update, user) -> None:
    """Reject an update without exposing personal IDs in group chats."""
    query = update.callback_query
    chat = update.effective_chat
    message = update.effective_message

    if query:
        try:
            await query.answer(
                "⛔ دسترسی شما فعال نیست. برای دریافت راهنما به گفت‌وگوی خصوصی ربات مراجعه کن.",
                show_alert=True,
            )
        except TelegramError:
            logger.debug("Could not answer unauthorized callback query.")

    if not chat or chat.type != "private":
        if message and not query:
            try:
                await message.reply_text(
                    "⛔ دسترسی فعال نیست. برای دریافت شناسه و راهنمای فعال‌سازی، "
                    "در گفت‌وگوی خصوصی ربات دستور /start را ارسال کن."
                )
            except TelegramError:
                logger.debug("Could not reply to unauthorized group update.")
        return

    if message:
        try:
            await message.reply_text(
                access_identity_message(user),
            )
        except TelegramError:
            logger.exception("Could not send access information to user %s.", user.id)


def require_authorized_access(handler):
    """Guard every Telegram update handler with the JSON allowlist."""
    from functools import wraps

    @wraps(handler)
    async def wrapped(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user if update else None

        if user is None:
            return

        if not is_authorized_user(user.id):
            await deny_unauthorized_update(update, user)
            return

        return await handler(update, context)

    return wrapped


# =========================================================
# 3. CHANNEL CONFIGURATION
# =========================================================

def get_channel_reference():

    value = TEST_CHANNEL.strip()

    if not value:
        return None

    if value.lstrip("-").isdigit():
        return int(value)

    return value


async def get_channel_report(bot) -> str:

    channel = get_channel_reference()

    if channel is None:

        return (
            "⚠️ کانال آزمایشی تنظیم نشده است."
        )

    try:

        channel_info = await bot.get_chat(
            channel
        )

        if channel_info.type != "channel":

            return (
                "❌ مقصد انتخاب‌شده کانال تلگرامی نیست."
            )

        bot_info = await bot.get_me()

        member = await bot.get_chat_member(
            chat_id=channel_info.id,
            user_id=bot_info.id,
        )

        if member.status == "creator":

            channel_admin = True
            can_post = True

        elif member.status == "administrator":

            channel_admin = True

            can_post = bool(
                getattr(
                    member,
                    "can_post_messages",
                    False,
                )
            )

        else:

            channel_admin = False
            can_post = False

        return (

            "📢 گزارش اتصال کانال\n\n"

            f"🏷 نام کانال: {channel_info.title}\n"

            f"🆔 شناسه کانال: {channel_info.id}\n"

            f"🤖 ربات: @{bot_info.username}\n\n"

            f"👮 مدیر کانال: "
            f"{'✅ بله' if channel_admin else '❌ خیر'}\n"

            f"📤 مجوز ارسال پیام: "
            f"{'✅ فعال' if can_post else '❌ غیرفعال'}\n\n"

            + (

                "🟢 کانال آماده انتشار است."

                if channel_admin and can_post

                else "🔴 دسترسی ربات را اصلاح کن."

            )

        )

    except TelegramError as error:

        logger.exception(
            "Channel diagnostics failed."
        )

        return (
            "❌ بررسی کانال ناموفق بود.\n\n"
            f"نوع خطا: {type(error).__name__}"
        )


# =========================================================
# 4. EVENT INFORMATION
# =========================================================

def get_event_data(
    category: str,
    raw_text: str,
):

    if category not in EVENT_CATEGORIES:
        return None

    return extract_event_details(
        raw_text
    )


# =========================================================
# 5. SOURCE URL EXTRACTION
# =========================================================

def extract_manual_source_url(
    raw_text: str,
) -> str:

    labels = (
        "منبع:",
        "منبع خبر:",
        "لینک منبع:",
        "آدرس منبع:",
    )

    for line in raw_text.splitlines():

        line = line.strip()

        if any(
            line.startswith(label)
            for label in labels
        ):

            match = re.search(
                r"https://[^\s<>]+",
                line,
                flags=re.IGNORECASE,
            )

            if match:

                return match.group(0).rstrip(
                    ".,،؛؟!)"
                )

    return ""


# =========================================================
# 6. QUALITY ASSESSMENT
# =========================================================

def evaluate_and_store_quality(
    draft_id: int,
    category: str,
    title: str,
    raw_text: str,
    source_url: str = "",
    published_at: str = "",
    event_data: dict | None = None,
):

    previous_drafts = get_recent_drafts(
        limit=300
    )

    assessment = assess_quality(

        title=title,

        raw_text=raw_text,

        category=category,

        source_url=source_url,

        published_at=published_at,

        event_data=event_data,

        previous_drafts=previous_drafts,

        exclude_id=draft_id,

    )

    update_quality_assessment(
        draft_id,
        assessment,
    )

    return assessment


# =========================================================
# 7. CREATE QUALITY-CHECKED DRAFT
# =========================================================

def create_quality_checked_draft(
    author_id: int,
    category: str,
    raw_text: str,
    source_id: str | None = None,
    source_name: str | None = None,
    source_url: str | None = None,
    published_at: str | None = None,
    media_file_id: str | None = None,
    media_type: str | None = None,
):

    if not is_persian_content(raw_text):

        raise ValueError(
            "فقط محتوای فارسی قابل ثبت است."
        )

    if not source_url:

        source_url = extract_manual_source_url(
            raw_text
        )

    title, formatted_text = format_content(

        category,

        raw_text,

        has_media=bool(media_file_id),

    )

    event_data = get_event_data(
        category,
        raw_text,
    )

    # Get existing drafts before insertion.
    previous_drafts = get_recent_drafts(
        limit=300
    )

    assessment = assess_quality(

        title=title,

        raw_text=raw_text,

        category=category,

        source_url=source_url or "",

        published_at=published_at or "",

        event_data=event_data,

        previous_drafts=previous_drafts,

    )

    # Save the draft.
    draft_id = create_draft(

        author_id=author_id,

        category=category,

        title=title,

        raw_text=raw_text,

        formatted_text=formatted_text,

        media_file_id=media_file_id,

        media_type=media_type,

        source_id=source_id,

        source_name=source_name,

        source_url=source_url,

        source_published_at=published_at,

        event_data=event_data,

    )

    # Save quality assessment.
    update_quality_assessment(
        draft_id,
        assessment,
    )

    return draft_id


# =========================================================
# 8. EVENT REPORT
# =========================================================

def format_event_report(
    draft: dict,
) -> str:

    details = draft.get(
        "event_data",
        {},
    )

    if not details:

        return (
            "اطلاعات ساختاریافته‌ای برای این محتوا موجود نیست."
        )

    labels = [

        ("date", "📅 تاریخ برگزاری"),

        ("time", "🕒 ساعت"),

        ("deadline", "⏳ مهلت ثبت‌نام"),

        ("venue", "📍 محل برگزاری"),

        ("format", "🌐 نحوه برگزاری"),

        ("organizer", "🏛 برگزارکننده"),

        ("instructor", "👨‍🏫 مدرس / سخنران"),

        ("audience", "👥 مخاطبان"),

        ("fee", "💰 هزینه"),

        ("prize", "🏆 جوایز"),

        ("registration_url", "🔗 لینک ثبت‌نام"),

        ("contact", "📞 اطلاعات تماس"),

    ]

    lines = [

        f"📋 اطلاعات رویداد شماره {draft['id']}",

        "",

        f"عنوان: {draft['title']}",

        "",

    ]

    found = False

    for key, label in labels:

        value = details.get(key)

        if value:

            found = True

            lines.append(
                f"{label}: {value}"
            )

    if not found:

        lines.append(
            "جزئیات رویداد هنوز مشخص نشده است."
        )

    return "\n".join(lines)


# =========================================================
# 9. CONTENT CLASSIFICATION
# =========================================================

def classify_article(
    title: str,
    summary: str,
    default_category: str,
) -> str:

    text = f"{title} {summary}".casefold()

    competition_keywords = (

        "مسابقه",
        "المپیاد",
        "هکاتون",
        "رقابت برنامه‌نویسی",
        "icpc",
        "contest",
        "competition",

    )

    workshop_keywords = (

        "کارگاه",
        "دوره آموزشی",
        "workshop",

    )

    event_keywords = (

        "همایش",
        "سمینار",
        "رویداد",
        "وبینار",
        "نشست",
        "کنفرانس",
        "conference",
        "webinar",

    )

    if any(
        word in text
        for word in competition_keywords
    ):

        return "competition"

    if any(
        word in text
        for word in workshop_keywords
    ):

        return "workshop"

    if any(
        word in text
        for word in event_keywords
    ):

        return "event"

    if default_category in CATEGORIES:

        return default_category

    return "news"


# =========================================================
# 10. KEYBOARDS
# =========================================================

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
                "⚙️ مدیریت منابع",
                callback_data="admin:sources",
            )
        ],

        [
            InlineKeyboardButton(
                "🧪 گزارش کیفیت",
                callback_data="admin:quality",
            )
        ],

        [
            InlineKeyboardButton(
                "📅 رویدادهای ثبت‌شده",
                callback_data="admin:events",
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
    draft_id: int,
    approved: bool = False,
):

    if approved:

        rows = [

            [
                InlineKeyboardButton(
                    "🔄 تلاش مجدد برای انتشار",
                    callback_data=f"draft:publish:{draft_id}",
                )
            ]

        ]

    else:

        rows = [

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

    return InlineKeyboardMarkup(rows)


# =========================================================
# 11. SEND DRAFT TO MAIN ADMIN
# =========================================================

async def send_review(
    bot,
    draft: dict,
):

    if OWNER_ID is None:

        raise RuntimeError(
            "Main administrator is not configured."
        )

    # Send poster separately.
    if draft.get("media_file_id"):

        await bot.send_photo(

            chat_id=OWNER_ID,

            photo=draft["media_file_id"],

            caption=f"🖼 پوستر پیش‌نویس شماره {draft['id']}",

        )

    category_name = CATEGORIES[
        draft["category"]
    ]["name"]

    header = (

        "📥 پیش‌نویس جدید برای بررسی\n\n"

        f"🆔 شناسه محتوا: {draft['id']}\n"

        f"📂 دسته‌بندی: {category_name}\n"

    )

    if draft.get("source_name"):

        header += (
            f"🌐 منبع: {draft['source_name']}\n"
        )

    if draft.get("source_url"):

        header += (
            f"🔗 لینک منبع: {draft['source_url']}\n"
        )

    body = (

        "\n--------------------\n\n"

        f"{draft['formatted_text']}\n\n"

        "--------------------\n\n"

    )

    assessment = draft.get(
        "quality_report",
        {},
    )

    if assessment:

        quality_text = format_quality_report(
            assessment
        )

    else:

        quality_text = (
            "⚠️ ارزیابی کیفیت انجام نشده است."
        )

    # Keep review message within Telegram text limit.
    available_length = (
        3900 - len(header) - len(body) - len(quality_text) - 10
    )

    if available_length < len(draft["formatted_text"]):

        preview = draft["formatted_text"][
            :max(0, available_length)
        ]

        preview += "\n\n... ادامه متن در نسخه کامل محتوا ثبت شده است."

    else:

        preview = draft["formatted_text"]

    review_text = (

        header

        + "\n--------------------\n\n"

        + preview

        + "\n\n--------------------\n\n"

        + quality_text

        + "\n\n"

        + "برای انتشار، محتوای بالا را بررسی و تأیید کن."

    )

    await bot.send_message(

        chat_id=OWNER_ID,

        text=review_text[:4000],

        reply_markup=draft_keyboard(
            draft["id"]
        ),

    )


# =========================================================
# 12. NEWS COLLECTION ENGINE
# =========================================================

async def run_rss_collection(bot):

    if OWNER_ID is None:

        return {

            "created": 0,

            "duplicates": 0,

            "errors": 1,

            "notifications_failed": 0,

            "sources_checked": 0,

        }

    async with COLLECTION_LOCK:

        enabled_sources = get_enabled_sources()

        if not enabled_sources:

            return {

                "created": 0,

                "duplicates": 0,

                "errors": 0,

                "notifications_failed": 0,

                "sources_checked": 0,

            }

        results = await asyncio.gather(

            *[
                fetch_source(source)
                for source in enabled_sources
            ]

        )

        created = 0

        duplicates = 0

        errors = 0

        notifications_failed = 0

        for result in results:

            if result["error"]:

                errors += 1

                logger.error(
                    "Source failed: %s | %s",
                    result["source"],
                    result["error"],
                )

                continue

            created_from_source = 0

            for article in result["items"]:

                if (
                    created_from_source
                    >= MAX_NEW_ITEMS_PER_SOURCE
                ):

                    break

                # Enforce Persian content.
                if not is_persian_content(
                    article["title"]
                ):

                    logger.warning(
                        "Non-Persian article skipped: %s",
                        article["source_name"],
                    )

                    continue

                raw_text = (

                    f"{article['title']}\n\n"

                    f"{article['summary']}\n\n"

                    f"منبع: {article['source_name']}\n"

                    f"لینک منبع: {article['source_url']}"

                )

                category = classify_article(

                    article["title"],

                    article["summary"],

                    article["default_category"],

                )

                try:

                    draft_id = create_quality_checked_draft(

                        author_id=0,

                        category=category,

                        raw_text=raw_text,

                        source_id=article["source_id"],

                        source_name=article["source_name"],

                        source_url=article["source_url"],

                        published_at=article["published_at"],

                    )

                except DuplicateContentError:

                    duplicates += 1

                    continue

                except Exception:

                    errors += 1

                    logger.exception(
                        "RSS draft creation failed."
                    )

                    continue

                draft = get_draft(
                    draft_id
                )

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
                        "Admin notification failed: %s",
                        draft_id,
                    )

        return {

            "created": created,

            "duplicates": duplicates,

            "errors": errors,

            "notifications_failed": notifications_failed,

            "sources_checked": len(enabled_sources),

        }


def format_collection_report(
    result: dict,
) -> str:

    return (

        "🌐 گزارش جمع‌آوری محتوا\n\n"

        f"🔎 منابع بررسی‌شده: {result['sources_checked']}\n"

        f"✅ پیش‌نویس‌های جدید: {result['created']}\n"

        f"♻️ موارد تکراری: {result['duplicates']}\n"

        f"⚠️ خطاهای دریافت یا پردازش: {result['errors']}\n"

        f"📨 خطای اطلاع‌رسانی: "
        f"{result['notifications_failed']}\n\n"

        "تمام محتواها برای انتشار نیازمند تأیید ادمین هستند."

    )


# =========================================================
# 13. PUBLISH APPROVED DRAFT
# =========================================================

async def publish_approved_draft(
    draft: dict,
    context: ContextTypes.DEFAULT_TYPE,
):

    channel = get_channel_reference()

    if channel is None:

        return (
            False,
            "کانال تنظیم نشده است.",
            True,
        )

    if draft["status"] != "approved":

        return (
            False,
            "محتوا هنوز تأیید نشده است.",
            False,
        )

    try:

        if (

            draft.get("media_type") == "photo"

            and draft.get("media_file_id")

        ):

            sent_message = await context.bot.send_photo(

                chat_id=channel,

                photo=draft["media_file_id"],

                caption=draft["formatted_text"],

            )

        else:

            sent_message = await context.bot.send_message(

                chat_id=channel,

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

        draft["id"],

        sent_message.message_id,

    )

    if not updated:

        logger.error(
            "Telegram sent message but database update failed."
        )

        return (

            False,

            "پیام در تلگرام ارسال شد، اما ثبت وضعیت در دیتابیس ناموفق بود. "
            "قبل از تلاش مجدد، کانال را بررسی کن.",

            False,

        )

    return (
        True,
        sent_message.message_id,
        False,
    )


# =========================================================
# 14. SAFE NOTIFICATIONS
# =========================================================

async def safe_notify(
    bot,
    chat_id,
    text,
):

    # RSS drafts have author_id=0.
    if not chat_id or chat_id <= 0:
        return

    try:

        await bot.send_message(
            chat_id=chat_id,
            text=text,
        )

    except TelegramError:

        logger.exception(
            "Notification delivery failed."
        )


# =========================================================
# 15. BASIC COMMANDS
# =========================================================

@require_authorized_access
async def start(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    user = update.effective_user
    message = update.effective_message

    if not user or not message:
        return

    username = (
        f"@{user.username}"
        if user.username
        else "تنظیم نشده"
    )

    await message.reply_text(

        f"سلام {user.first_name} 👋\n\n"

        "✅ دسترسی حساب شما تأیید شد.\n\n"

        f"🆔 شناسه شما: {user.id}\n"

        f"👤 نام کاربری: {username}\n\n"

        "به دستیار رسانه‌ای انجمن علمی کامپیوتر خوش آمدی.\n\n"

        "📰 اخبار فناوری\n"

        "🤖 هوش مصنوعی\n"

        "🔐 امنیت سایبری\n"

        "🎓 رویدادهای دانشگاهی\n"

        "🏆 مسابقات علمی\n"

        "💻 کارگاه‌ها و دوره‌های آموزشی\n"

        "📣 فراخوان‌های علمی\n\n"

        "برای ارسال محتوا به صف بررسی مدیر، دستور /new را بفرست.\n"

        "برای مشاهده سایر دستورات /help را ارسال کن."

    )


@require_authorized_access
async def help_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    message = update.effective_message

    if not message:
        return

    user = update.effective_user

    if user and is_admin(user.id):
        help_text = (
            "📌 راهنمای دستورات مدیریتی ربات\n\n"
            "/start - شروع کار\n"
            "/help - راهنما\n"
            "/myid - شناسه تلگرام\n"
            "/ping - وضعیت ربات\n"
            "/admin - پنل مدیریت\n"
            "/new - ثبت محتوای دستی\n"
            "/cancel - لغو عملیات\n"
            "/sources - فهرست منابع\n"
            "/fetchnews - جمع‌آوری اخبار\n"
            "/events - رویدادهای ثبت‌شده\n"
            "/qualityreport - گزارش کیفیت\n"
            "/checkchannel - بررسی کانال\n\n"
            "مدیریت منابع:\n"
            "/addsource\n"
            "/sourceenable ID\n"
            "/sourcedisable ID\n"
            "/sourcedelete ID"
        )
    else:
        help_text = (
            "📌 راهنمای استفاده از ربات\n\n"
            "/start - نمایش وضعیت دسترسی\n"
            "/help - راهنما\n"
            "/myid - نمایش شناسه تلگرام\n"
            "/ping - بررسی آنلاین بودن ربات\n"
            "/new - ارسال خبر، رویداد یا پوستر برای بررسی مدیر\n"
            "/cancel - لغو ثبت محتوا\n\n"
            "محتوای ارسالی پس از بررسی مدیر اصلی و تأیید او امکان انتشار در کانال را دارد."
        )

    await message.reply_text(help_text)


@require_authorized_access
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
        f"🆔 شناسه عددی تلگرام شما:\n\n{user.id}"
    )


@require_authorized_access
async def ping(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    message = update.effective_message

    if message:

        await message.reply_text(
            "✅ ربات آنلاین است.\n"
            "ارتباط با تلگرام برقرار است."
        )


# =========================================================
# 16. ADMIN PANEL
# =========================================================

@require_authorized_access
async def admin_command(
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
            "پنل مدیریت فقط در گفت‌وگوی خصوصی قابل استفاده است."
        )

        return

    if not is_admin(user.id):

        await message.reply_text(
            "⛔ شما اجازه ورود به پنل مدیریت را ندارید."
        )

        return

    await message.reply_text(

        "🛡 پنل مدیریت انجمن علمی کامپیوتر\n\n"

        "یکی از امکانات مدیریتی را انتخاب کن:",

        reply_markup=admin_keyboard(),

    )


# =========================================================
# 17. MANUAL CONTENT SUBMISSION
# =========================================================

@require_authorized_access
async def start_new_content(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    user = update.effective_user
    chat = update.effective_chat
    message = update.effective_message

    if not user or not chat or not message:
        return

    if chat.type != "private" or not is_authorized_user(user.id):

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

        "📝 ثبت محتوای جدید\n\n"

        "متن فارسی یا پوستر همراه توضیحات را ارسال کن.\n\n"

        "برای ثبت منبع از این قالب استفاده کن:\n"

        "منبع: https://example.com\n\n"

        "برای رویدادها اطلاعاتی مثل تاریخ، ساعت، محل و مهلت ثبت‌نام را بنویس.\n\n"

        "برای لغو /cancel را ارسال کن."

    )


# =========================================================
# 18. RECEIVE MANUAL CONTENT
# =========================================================

@require_authorized_access
async def receive_content(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    user = update.effective_user
    chat = update.effective_chat
    message = update.effective_message

    if not user or not chat or not message:
        return

    if chat.type != "private" or not is_authorized_user(user.id):
        return

    editing_id = context.user_data.get(
        "editing_draft_id"
    )

    state = context.user_data.get(
        "content_state"
    )

    if not editing_id and state != "awaiting_content":
        return

    # ---------------------------------------------
    # PHOTO
    # ---------------------------------------------

    if message.photo:

        raw_text = (
            message.caption or ""
        ).strip()

        media_file_id = message.photo[-1].file_id

        media_type = "photo"

        if not raw_text:

            await message.reply_text(
                "لطفاً توضیحات فارسی را در Caption عکس بنویس."
            )

            return

    # ---------------------------------------------
    # TEXT
    # ---------------------------------------------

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
            f"حداکثر طول محتوا {MAX_CONTENT_LENGTH} کاراکتر است."
        )

        return

    if not is_persian_content(raw_text):

        await message.reply_text(

            "⛔ فقط محتوای فارسی پذیرفته می‌شود.\n\n"

            "متن انگلیسی را ارسال نکن."

        )

        return

    # ---------------------------------------------
    # EDIT EXISTING DRAFT
    # ---------------------------------------------

    if editing_id:

        draft = get_draft(
            editing_id
        )

        if not draft or draft["status"] != "pending":

            context.user_data.pop(
                "editing_draft_id",
                None,
            )

            await message.reply_text(
                "این پیش‌نویس دیگر قابل ویرایش نیست."
            )

            return

        category = draft["category"]

        try:

            title, formatted_text = format_content(

                category,

                raw_text,

                has_media=bool(media_file_id),

            )

            event_data = get_event_data(
                category,
                raw_text,
            )

            updated = update_pending_draft(

                draft_id=editing_id,

                title=title,

                raw_text=raw_text,

                formatted_text=formatted_text,

                media_file_id=media_file_id,

                media_type=media_type,

                event_data=event_data,

            )

            if not updated:

                await message.reply_text(
                    "ویرایش پیش‌نویس انجام نشد."
                )

                return

        except (
            ValueError,
            DuplicateContentError,
        ) as error:

            await message.reply_text(
                f"⚠️ {error}"
            )

            return

        context.user_data.pop(
            "editing_draft_id",
            None,
        )

        evaluate_and_store_quality(

            draft_id=editing_id,

            category=category,

            title=title,

            raw_text=raw_text,

            source_url=draft.get("source_url") or "",

            published_at=draft.get("source_published_at") or "",

            event_data=event_data,

        )

        updated_draft = get_draft(
            editing_id
        )

        try:

            await send_review(
                context.bot,
                updated_draft,
            )

            await message.reply_text(
                "✅ نسخه اصلاح‌شده برای بررسی مجدد ارسال شد."
            )

        except TelegramError:

            logger.exception(
                "Updated draft notification failed."
            )

            await message.reply_text(
                "پیش‌نویس ذخیره شد ولی ارسال پیش‌نمایش ناموفق بود."
            )

        return

    # ---------------------------------------------
    # NEW DRAFT
    # ---------------------------------------------

    context.user_data["draft_text"] = raw_text

    context.user_data["draft_media_file_id"] = media_file_id

    context.user_data["draft_media_type"] = media_type

    context.user_data["content_state"] = "awaiting_category"

    await message.reply_text(

        "📂 دسته‌بندی محتوا را انتخاب کن:",

        reply_markup=category_keyboard(),

    )


# =========================================================
# 19. CANCEL
# =========================================================

@require_authorized_access
async def cancel_command(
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


# =========================================================
# 20. CATEGORY CALLBACK
# =========================================================

@require_authorized_access
async def category_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    query = update.callback_query

    user = update.effective_user

    chat = update.effective_chat

    if not query or not user:
        return

    if not chat or chat.type != "private" or not is_authorized_user(user.id):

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

    raw_text = context.user_data.get(
        "draft_text"
    )

    if category not in CATEGORIES or not raw_text:

        await query.answer(
            "دسته‌بندی یا متن معتبر نیست.",
            show_alert=True,
        )

        return

    media_file_id = context.user_data.get(
        "draft_media_file_id"
    )

    media_type = context.user_data.get(
        "draft_media_type"
    )

    source_url = extract_manual_source_url(
        raw_text
    )

    try:

        draft_id = create_quality_checked_draft(

            author_id=user.id,

            category=category,

            raw_text=raw_text,

            source_url=source_url,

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

    except Exception:

        logger.exception(
            "Manual draft creation failed."
        )

        await query.answer(
            "خطا در ثبت محتوا.",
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
        f"✅ پیش‌نویس شماره {draft_id} ذخیره شد."
    )

    draft = get_draft(
        draft_id
    )

    try:

        await send_review(
            context.bot,
            draft,
        )

    except TelegramError:

        logger.exception(
            "Admin review notification failed."
        )

        await safe_notify(

            context.bot,

            user.id,

            "⚠️ پیش‌نویس ذخیره شد اما ارسال آن برای ادمین اصلی ناموفق بود.",

        )


# =========================================================
# 21. SOURCE MANAGEMENT
# =========================================================

def get_sources_text():

    sources = get_all_sources()

    if not sources:

        return "هنوز هیچ منبعی ثبت نشده است."

    lines = [

        "🌐 فهرست منابع خبری",

        "",

    ]

    for source in sources[:18]:

        category_name = CATEGORIES.get(
            source["category"],
            {},
        ).get(
            "name",
            source["category"],
        )

        status = (

            "🟢 فعال"

            if source["enabled"]

            else "🔴 غیرفعال"

        )

        source_type = (

            "RSS"

            if source["source_type"] == "rss"

            else "تلگرام"

        )

        lines.append(

            f"🆔 شناسه: {source['record_id']}\n"

            f"📌 نام: {source['name']}\n"

            f"🔎 نوع: {source_type}\n"

            f"📂 دسته: {category_name}\n"

            f"📊 وضعیت: {status}\n"

            "--------------------"

        )

    return "\n".join(lines)


@require_authorized_access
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


@require_authorized_access
async def addsource_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    user = update.effective_user

    chat = update.effective_chat

    message = update.effective_message

    if not user or not chat or not message:
        return

    if chat.type != "private" or not is_owner(user.id):

        await message.reply_text(
            "⛔ فقط ادمین اصلی اجازه افزودن منبع دارد."
        )

        return

    parts = [

        item.strip()

        for item in " ".join(
            context.args
        ).split("|")

    ]

    if len(parts) != 4:

        await message.reply_text(

            "فرمت افزودن RSS:\n\n"

            "/addsource rss | نام | آدرس RSS | دسته\n\n"

            "فرمت افزودن کانال:\n\n"

            "/addsource telegram | نام | username | دسته"

        )

        return

    source_type, name, locator, category = parts

    success, result = add_source(

        source_type=source_type,

        name=name,

        locator=locator,

        category=category,

    )

    if success:

        await message.reply_text(

            "✅ منبع با موفقیت ثبت شد.\n\n"

            f"🆔 شناسه: {result}\n"

            f"📌 نام: {name}"

        )

    else:

        await message.reply_text(
            f"❌ {result}"
        )


async def source_status_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    enabled: bool,
):

    user = update.effective_user

    chat = update.effective_chat

    message = update.effective_message

    if not user or not chat or not message:
        return

    if chat.type != "private" or not is_owner(user.id):

        await message.reply_text(
            "⛔ فقط ادمین اصلی اجازه تغییر منابع را دارد."
        )

        return

    if not context.args:

        await message.reply_text(
            "شناسه منبع را وارد کن."
        )

        return

    try:

        source_id = int(
            context.args[0]
        )

    except ValueError:

        await message.reply_text(
            "شناسه باید عددی باشد."
        )

        return

    source = get_source(
        source_id
    )

    if not source:

        await message.reply_text(
            "منبع پیدا نشد."
        )

        return

    changed = set_source_enabled(
        source_id,
        enabled,
    )

    if not changed:

        await message.reply_text(
            "تغییر وضعیت ناموفق بود."
        )

        return

    status = (
        "فعال"
        if enabled
        else "غیرفعال"
    )

    await message.reply_text(
        f"✅ منبع {source['name']} اکنون {status} است."
    )


@require_authorized_access
async def sourceenable_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    await source_status_command(
        update,
        context,
        True,
    )


@require_authorized_access
async def sourcedisable_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    await source_status_command(
        update,
        context,
        False,
    )


@require_authorized_access
async def sourcedelete_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    user = update.effective_user

    chat = update.effective_chat

    message = update.effective_message

    if not user or not chat or not message:
        return

    if chat.type != "private" or not is_owner(user.id):

        await message.reply_text(
            "⛔ فقط ادمین اصلی اجازه حذف منابع را دارد."
        )

        return

    if not context.args:

        await message.reply_text(
            "شناسه منبع را وارد کن."
        )

        return

    try:

        source_id = int(
            context.args[0]
        )

    except ValueError:

        await message.reply_text(
            "شناسه نامعتبر است."
        )

        return

    source = get_source(
        source_id
    )

    if not source:

        await message.reply_text(
            "منبع پیدا نشد."
        )

        return

    if source["is_builtin"]:

        await message.reply_text(
            "منابع پیش‌فرض حذف نمی‌شوند؛ آن‌ها را غیرفعال کن."
        )

        return

    deleted = delete_source(
        source_id
    )

    if deleted:

        await message.reply_text(
            f"✅ منبع {source['name']} حذف شد."
        )

    else:

        await message.reply_text(
            "حذف منبع انجام نشد."
        )


# =========================================================
# 22. NEWS COLLECTION COMMAND
# =========================================================

@require_authorized_access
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

    status_message = await message.reply_text(
        "🔎 در حال بررسی منابع خبری فارسی..."
    )

    try:

        result = await run_rss_collection(
            context.bot
        )

        await status_message.edit_text(
            format_collection_report(result)
        )

    except Exception:

        logger.exception(
            "Manual collection failed."
        )

        await status_message.edit_text(
            "❌ جمع‌آوری اخبار ناموفق بود. لاگ PyCharm را بررسی کن."
        )


# =========================================================
# 23. SCHEDULED COLLECTION
# =========================================================

async def scheduled_rss_fetch(
    context: ContextTypes.DEFAULT_TYPE,
):

    logger.info(
        "Scheduled collection started."
    )

    try:

        result = await run_rss_collection(
            context.bot
        )

        if (
            result["created"]
            or result["errors"]
            or result["notifications_failed"]
        ):

            await context.bot.send_message(

                chat_id=OWNER_ID,

                text=(

                    "⏰ گزارش جمع‌آوری خودکار\n\n"

                    + format_collection_report(result)

                ),

            )

        logger.info(
            "Scheduled collection finished: %s",
            result,
        )

    except Exception:

        logger.exception(
            "Scheduled collection failed."
        )


# =========================================================
# 24. EVENT REPORT COMMAND
# =========================================================

@require_authorized_access
async def events_command(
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

    events = search_events(
        limit=10
    )

    if not events:

        await message.reply_text(
            "هنوز اطلاعات ساختاریافته رویدادی ثبت نشده است."
        )

        return

    for draft in events:

        report = format_event_report(
            draft
        )

        await message.reply_text(
            report[:3900]
        )


# =========================================================
# 25. QUALITY REPORT COMMAND
# =========================================================

@require_authorized_access
async def quality_report_command(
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

    result = get_quality_summary()

    await message.reply_text(

        "🧪 گزارش کلی کیفیت محتوا\n\n"

        f"📊 کل محتوای ارزیابی‌شده: "
        f"{result['total'] or 0}\n"

        f"⭐ میانگین امتیاز: "
        f"{result['average_score'] or 0}\n\n"

        f"🟢 کیفیت خوب: "
        f"{result['good_count'] or 0}\n"

        f"🟡 نیازمند بررسی: "
        f"{result['review_count'] or 0}\n"

        f"🔴 نیازمند اصلاح: "
        f"{result['weak_count'] or 0}\n\n"

        "امتیاز کیفیت، صحت خبر را تضمین نمی‌کند."

    )


# =========================================================
# 26. CHECK CHANNEL COMMAND
# =========================================================

@require_authorized_access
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

    await message.reply_text(
        await get_channel_report(
            context.bot
        )
    )


# =========================================================
# 27. DRAFT REVIEW CALLBACK
# =========================================================

@require_authorized_access
async def draft_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):

    query = update.callback_query

    user = update.effective_user

    chat = update.effective_chat

    if not query or not user:
        return

    # Only the main administrator can review.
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

    try:

        action = parts[1]

        draft_id = int(
            parts[2]
        )

    except (IndexError, ValueError):

        await query.answer(
            "درخواست نامعتبر است.",
            show_alert=True,
        )

        return

    draft = get_draft(
        draft_id
    )

    if not draft:

        await query.answer(
            "پیش‌نویس پیدا نشد.",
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

            "نسخه اصلاح‌شده متن یا پوستر همراه توضیحات را ارسال کن.\n\n"

            "برای حذف پوستر، فقط متن را بفرست.\n"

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
                "تأیید محتوا ناموفق بود.",
                show_alert=True,
            )

            return

        draft = get_draft(
            draft_id
        )

        await query.answer(
            "محتوا تأیید شد. در حال انتشار..."
        )

        await query.edit_message_text(
            f"در حال انتشار محتوای شماره {draft_id}..."
        )

        success, result, can_retry = (
            await publish_approved_draft(
                draft,
                context,
            )
        )

        if success:

            await query.edit_message_text(

                f"✅ محتوای شماره {draft_id} منتشر شد.\n\n"

                f"🆔 شناسه پیام کانال: {result}"

            )

            await safe_notify(

                context.bot,

                draft["author_id"],

                f"✅ محتوای شماره {draft_id} تأیید و منتشر شد."

            )

        else:

            await query.edit_message_text(

                f"⚠️ انتشار ناموفق بود.\n\n{result}\n\n"

                "در صورت بروز خطای ارتباطی، ابتدا کانال را بررسی کن؛ "
                "ممکن است تلگرام پیام را دریافت کرده باشد.",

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
                "این محتوا قبلاً تأیید نشده است.",
                show_alert=True,
            )

            return

        await query.answer(
            "در حال بررسی و تلاش مجدد..."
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

                f"🆔 شناسه پیام: {result}"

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
            f"❌ محتوای شماره {draft_id} توسط ادمین اصلی رد شد."
        )

        await safe_notify(

            context.bot,

            draft["author_id"],

            f"❌ محتوای شماره {draft_id} رد شد."

        )


# =========================================================
# 28. ADMIN CALLBACK
# =========================================================

@require_authorized_access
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

    # -------------------------------------------------
    # HOME
    # -------------------------------------------------

    if query.data == "admin:home":

        await query.edit_message_text(

            "🛡 پنل مدیریت انجمن علمی کامپیوتر",

            reply_markup=admin_keyboard(),

        )

    # -------------------------------------------------
    # NEW CONTENT
    # -------------------------------------------------

    elif query.data == "admin:new":

        context.user_data["content_state"] = "awaiting_content"

        context.user_data.pop(
            "editing_draft_id",
            None,
        )

        await query.edit_message_text(

            "📝 ثبت محتوای جدید\n\n"

            "متن فارسی یا پوستر همراه توضیحات را ارسال کن.\n\n"

            "برای لغو /cancel را ارسال کن."

        )

    # -------------------------------------------------
    # FETCH NEWS
    # -------------------------------------------------

    elif query.data == "admin:fetch":

        await query.edit_message_text(
            "🔎 در حال جمع‌آوری اخبار و رویدادها..."
        )

        result = await run_rss_collection(
            context.bot
        )

        await query.edit_message_text(

            format_collection_report(result),

            reply_markup=admin_keyboard(),

        )

    # -------------------------------------------------
    # SOURCES
    # -------------------------------------------------

    elif query.data == "admin:sources":

        await query.edit_message_text(

            get_sources_text(),

            reply_markup=admin_keyboard(),

        )

    # -------------------------------------------------
    # QUALITY
    # -------------------------------------------------

    elif query.data == "admin:quality":

        result = get_quality_summary()

        await query.edit_message_text(

            "🧪 گزارش کیفیت محتوا\n\n"

            f"کل محتوا: {result['total'] or 0}\n"

            f"میانگین امتیاز: "
            f"{result['average_score'] or 0}\n\n"

            f"🟢 کیفیت خوب: "
            f"{result['good_count'] or 0}\n"

            f"🟡 نیازمند بررسی: "
            f"{result['review_count'] or 0}\n"

            f"🔴 نیازمند اصلاح: "
            f"{result['weak_count'] or 0}\n\n"

            "این ارزیابی جایگزین راستی‌آزمایی انسانی نیست.",

            reply_markup=admin_keyboard(),

        )

    # -------------------------------------------------
    # EVENTS
    # -------------------------------------------------

    elif query.data == "admin:events":

        events = search_events(
            limit=8
        )

        if not events:

            text = (
                "هنوز اطلاعات ساختاریافته رویدادی ثبت نشده است."
            )

        else:

            text = "📅 آخرین رویدادهای ثبت‌شده\n\n"

            for draft in events:

                details = draft.get(
                    "event_data",
                    {},
                )

                event_date = details.get(
                    "date"
                ) or "نامشخص"

                text += (

                    f"🆔 {draft['id']}\n"

                    f"📌 {draft['title']}\n"

                    f"📅 {event_date}\n"

                    f"📊 وضعیت: {draft['status']}\n"

                    "--------------------\n"

                )

        await query.edit_message_text(

            text[:3900],

            reply_markup=admin_keyboard(),

        )

    # -------------------------------------------------
    # STATUS
    # -------------------------------------------------

    elif query.data == "admin:status":

        bot_info = await context.bot.get_me()

        all_sources = get_all_sources()

        active_sources = get_enabled_sources()

        await query.edit_message_text(

            "📊 وضعیت سیستم\n\n"

            "🟢 ربات آنلاین است.\n"

            f"🤖 نام ربات: @{bot_info.username}\n"

            f"🆔 شناسه ربات: {bot_info.id}\n"

            f"👮 تعداد مدیران: {len(ADMIN_IDS)}\n"

            f"👑 ادمین اصلی: "
            f"{'تنظیم شده' if OWNER_ID else 'تنظیم نشده'}\n"

            f"🌐 کل منابع: {len(all_sources)}\n"

            f"🟢 منابع فعال: {len(active_sources)}\n"

            f"📢 کانال آزمایشی: "
            f"{TEST_CHANNEL or 'تنظیم نشده'}",

            reply_markup=admin_keyboard(),

        )

    # -------------------------------------------------
    # CHANNEL
    # -------------------------------------------------

    elif query.data == "admin:channel":

        report = await get_channel_report(
            context.bot
        )

        await query.edit_message_text(

            report,

            reply_markup=admin_keyboard(),

        )

    # -------------------------------------------------
    # HISTORY
    # -------------------------------------------------

    elif query.data == "admin:history":

        if not is_owner(user.id):

            await query.edit_message_text(

                "⛔ مشاهده سوابق فقط برای ادمین اصلی مجاز است.",

                reply_markup=admin_keyboard(),

            )

            return

        drafts = get_recent_drafts(
            10
        )

        if not drafts:

            history = "هنوز محتوایی ثبت نشده است."

        else:

            history = "📚 آخرین محتواها\n\n"

            for draft in drafts:

                category_name = CATEGORIES.get(
                    draft["category"],
                    {},
                ).get(
                    "name",
                    draft["category"],
                )

                source_name = (
                    draft.get("source_name")
                    or "ارسال دستی"
                )

                quality_score = (
                    draft.get("quality_score")
                    if draft.get("quality_score") is not None
                    else "ارزیابی نشده"
                )

                history += (

                    f"🆔 {draft['id']}\n"

                    f"📌 {draft['title']}\n"

                    f"📂 {category_name}\n"

                    f"📊 وضعیت: {draft['status']}\n"

                    f"⭐ امتیاز کیفیت: {quality_score}\n"

                    f"🌐 منبع: {source_name}\n"

                    "--------------------\n"

                )

        await query.edit_message_text(

            history[:3900],

            reply_markup=admin_keyboard(),

        )

    # -------------------------------------------------
    # MY ID
    # -------------------------------------------------

    elif query.data == "admin:myid":

        await query.edit_message_text(

            f"🆔 شناسه عددی شما:\n\n{user.id}",

            reply_markup=admin_keyboard(),

        )


# =========================================================
# 29. TELEGRAM COMMAND MENU
# =========================================================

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

        BotCommand("new", "ثبت محتوای دستی"),

        BotCommand("cancel", "لغو عملیات"),

        BotCommand("sources", "منابع خبری"),

        BotCommand("fetchnews", "جمع‌آوری اخبار"),

        BotCommand("events", "رویدادها"),

        BotCommand("qualityreport", "گزارش کیفیت"),

        BotCommand("addsource", "افزودن منبع"),

        BotCommand("sourceenable", "فعال‌سازی منبع"),

        BotCommand("sourcedisable", "غیرفعال‌سازی منبع"),

        BotCommand("sourcedelete", "حذف منبع"),

        BotCommand("checkchannel", "بررسی کانال"),

    ]

    await application.bot.set_my_commands(
        commands
    )

    # Schedule automatic collection only when
    # the main admin is configured.
    if (
        application.job_queue is not None
        and OWNER_ID is not None
    ):

        application.job_queue.run_repeating(

            scheduled_rss_fetch,

            interval=COLLECTION_INTERVAL_SECONDS,

            first=COLLECTION_INTERVAL_SECONDS,

            name="rss_collector",

        )

        logger.info(
            "Automatic RSS scheduler enabled."
        )

    else:

        logger.warning(
            "Automatic scheduler unavailable or OWNER_ID missing."
        )

    logger.info(
        "Bot connected successfully: @%s",
        bot_info.username,
    )

    logger.info(
        "Bot ID: %s",
        bot_info.id,
    )

    logger.info(
        "Registered admins: %s",
        len(ADMIN_IDS),
    )

    logger.info(
        "Main administrator configured: %s",
        OWNER_ID is not None,
    )

    logger.info(
        "Initial sources: %s",
        len(get_all_sources()),
    )

    logger.info(
        "Active sources: %s",
        len(get_enabled_sources()),
    )


# =========================================================
# 30. ERROR HANDLER
# =========================================================

async def error_handler(
    update: object,
    context: ContextTypes.DEFAULT_TYPE,
):

    logger.error(

        "An error occurred while processing an update.",

        exc_info=context.error,

    )


# =========================================================
# 31. MAIN APPLICATION
# =========================================================

def main():

    # Validate configuration.
    validate_config()

    # Create/load the file-based user allowlist.
    initialize_access_file()

    # Initialize content database.
    init_db()

    # Initialize source registry.
    init_source_manager(
        RSS_SOURCES
    )

    logger.info(
        "Databases initialized successfully."
    )

    # Build Telegram application.
    application = (

        Application.builder()

        .token(BOT_TOKEN)

        .post_init(post_init)

        .build()

    )

    # -----------------------------------------------------
    # BASIC COMMANDS
    # -----------------------------------------------------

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

    # -----------------------------------------------------
    # ADMIN PANEL
    # -----------------------------------------------------

    application.add_handler(
        CommandHandler("admin", admin_command)
    )

    # -----------------------------------------------------
    # MANUAL CONTENT
    # -----------------------------------------------------

    application.add_handler(
        CommandHandler("new", start_new_content)
    )

    application.add_handler(
        CommandHandler("cancel", cancel_command)
    )

    # -----------------------------------------------------
    # NEWS COLLECTION
    # -----------------------------------------------------

    application.add_handler(
        CommandHandler("fetchnews", fetchnews_command)
    )

    # -----------------------------------------------------
    # SOURCE MANAGEMENT
    # -----------------------------------------------------

    application.add_handler(
        CommandHandler("sources", sources_command)
    )

    application.add_handler(
        CommandHandler("addsource", addsource_command)
    )

    application.add_handler(
        CommandHandler("sourceenable", sourceenable_command)
    )

    application.add_handler(
        CommandHandler("sourcedisable", sourcedisable_command)
    )

    application.add_handler(
        CommandHandler("sourcedelete", sourcedelete_command)
    )

    # -----------------------------------------------------
    # EVENTS
    # -----------------------------------------------------

    application.add_handler(
        CommandHandler("events", events_command)
    )

    # -----------------------------------------------------
    # QUALITY REPORT
    # -----------------------------------------------------

    application.add_handler(
        CommandHandler("qualityreport", quality_report_command)
    )

    # -----------------------------------------------------
    # CHANNEL DIAGNOSTICS
    # -----------------------------------------------------

    application.add_handler(
        CommandHandler("checkchannel", check_channel_command)
    )

    # -----------------------------------------------------
    # PHOTO MESSAGES
    # -----------------------------------------------------

    application.add_handler(
        MessageHandler(
            filters.PHOTO,
            receive_content,
        )
    )

    # -----------------------------------------------------
    # TEXT MESSAGES
    # -----------------------------------------------------

    application.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            receive_content,
        )
    )

    # -----------------------------------------------------
    # ADMIN CALLBACKS
    # -----------------------------------------------------

    application.add_handler(
        CallbackQueryHandler(
            admin_callback,
            pattern=r"^admin:",
        )
    )

    # -----------------------------------------------------
    # CATEGORY CALLBACKS
    # -----------------------------------------------------

    application.add_handler(
        CallbackQueryHandler(
            category_callback,
            pattern=r"^content:category:",
        )
    )

    # -----------------------------------------------------
    # DRAFT CALLBACKS
    # -----------------------------------------------------

    application.add_handler(
        CallbackQueryHandler(
            draft_callback,
            pattern=r"^draft:(edit|approve|reject|publish):\d+$",
        )
    )

    # -----------------------------------------------------
    # ERROR HANDLER
    # -----------------------------------------------------

    application.add_error_handler(
        error_handler
    )

    # -----------------------------------------------------
    # START POLLING
    # -----------------------------------------------------

    logger.info(
        "Starting CS Society Bot v1.1.0..."
    )

    application.run_polling(

        allowed_updates=Update.ALL_TYPES,

        drop_pending_updates=False,

    )


# =========================================================
# 32. ENTRY POINT
# =========================================================

if __name__ == "__main__":

    main()

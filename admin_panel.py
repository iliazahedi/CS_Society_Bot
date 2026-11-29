
import logging

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.ext import ContextTypes

from config import ADMIN_IDS, TEST_CHANNEL


logger = logging.getLogger(__name__)


# بررسی دسترسی ادمین
def is_admin(user_id: int | None) -> bool:
    return user_id is not None and user_id in ADMIN_IDS


# ساخت صفحه اصلی پنل
def admin_keyboard() -> InlineKeyboardMarkup:

    keyboard = [
        [
            InlineKeyboardButton(
                "📊 وضعیت ربات",
                callback_data="admin:status",
            )
        ],
        [
            InlineKeyboardButton(
                "🆔 شناسه من",
                callback_data="admin:myid",
            )
        ],
        [
            InlineKeyboardButton(
                "🔄 بازگشت به پنل",
                callback_data="admin:home",
            )
        ],
    ]

    return InlineKeyboardMarkup(keyboard)


# دستور ورود به پنل مدیریت
async def admin_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:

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

    if not ADMIN_IDS:
        await message.reply_text(
            "هیچ ادمینی در تنظیمات ربات تعریف نشده است."
        )
        return

    if not is_admin(user.id):
        await message.reply_text(
            "⛔ شما اجازه دسترسی به پنل مدیریت را ندارید."
        )
        logger.warning(
            "Unauthorized admin panel access attempt: %s",
            user.id,
        )
        return

    await message.reply_text(
        "🛡 پنل مدیریت انجمن علمی کامپیوتر\n\n"
        "به بخش مدیریت ربات خوش آمدید.\n"
        "یکی از گزینه‌های زیر را انتخاب کنید:",
        reply_markup=admin_keyboard(),
    )


# مدیریت دکمه‌های پنل
async def admin_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
) -> None:

    query = update.callback_query
    user = update.effective_user
    chat = update.effective_chat

    if not query or not user:
        return

    # بررسی مجدد دسترسی در هر Callback
    if not is_admin(user.id):
        await query.answer(
            "⛔ دسترسی غیرمجاز است.",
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

    # صفحه اصلی
    if query.data == "admin:home":

        await query.edit_message_text(
            "🛡 پنل مدیریت انجمن علمی کامپیوتر\n\n"
            "یکی از گزینه‌های زیر را انتخاب کنید:",
            reply_markup=admin_keyboard(),
        )

    # نمایش وضعیت ربات
    elif query.data == "admin:status":

        bot_info = await context.bot.get_me()

        channel_status = (
            TEST_CHANNEL if TEST_CHANNEL
            else "هنوز تنظیم نشده"
        )

        status_text = (
            "📊 وضعیت سیستم\n\n"
            "🟢 وضعیت ربات: آنلاین\n"
            f"🤖 نام ربات: @{bot_info.username}\n"
            f"🆔 شناسه ربات: {bot_info.id}\n"
            f"👮 تعداد ادمین‌ها: {len(ADMIN_IDS)}\n"
            f"📢 کانال آزمایشی: {channel_status}\n\n"
            "سیستم در حال اجرا است."
        )

        await query.edit_message_text(
            status_text,
            reply_markup=admin_keyboard(),
        )

    # نمایش شناسه ادمین
    elif query.data == "admin:myid":

        await query.edit_message_text(
            f"🆔 شناسه عددی شما:\n\n{user.id}",
            reply_markup=admin_keyboard(),
        )

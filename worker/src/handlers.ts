/**
 * Telegram handlers (port of bot.py v1.1.0 command / message / callback logic).
 */

import { getConfig, isAdmin, isOwner, type Config, type Env } from "./env.ts";
import {
  approveDraft,
  clearState,
  getDraft,
  getState,
  rejectDraft,
  setState,
  updatePendingDraft,
  type UserState,
} from "./db.ts";
import {
  DuplicateContentError,
  adminKeyboard,
  categoryKeyboard,
  classifyArticle,
  createQualityCheckedDraft,
  draftKeyboard,
  evaluateAndStoreQuality,
  extractManualSourceUrl,
  formatEventReport,
  getEventData,
  publishApprovedDraft,
  safeNotify,
  sendReview,
  channelReference,
} from "./content.ts";
import {
  addSource,
  deleteSource,
  getAllSources,
  getEnabledSources,
  getSource,
  setSourceEnabled,
} from "./sources.ts";
import {
  formatCollectionReport,
  runRssCollection,
  MANUAL_BATCH_SIZE,
} from "./collection.ts";
import { getQualitySummary, searchEvents, getRecentDrafts } from "./db.ts";
import { CATEGORIES, MAX_CONTENT_LENGTH, formatContent } from "./templates.ts";
import { TelegramAPI, TelegramError } from "./telegram.ts";
import { isPersian } from "./util.ts";
import { allowUser, denyUser, isAuthorizedUser, listUsers } from "./auth.ts";
import type {
  TgInlineKeyboardMarkup,
  TgMessage,
  TgUpdate,
  TgUser,
} from "./tg-types.ts";

interface Ctx {
  env: Env;
  config: Config;
  api: TelegramAPI;
}

// ------------------------------------------------------------
// Reply helpers
// ------------------------------------------------------------

async function reply(
  ctx: Ctx,
  message: TgMessage,
  text: string,
  replyMarkup?: TgInlineKeyboardMarkup,
): Promise<void> {
  try {
    await ctx.api.sendMessage(message.chat.id, text, { replyMarkup });
  } catch (error) {
    console.error("sendMessage failed", error);
  }
}

async function safeEdit(
  ctx: Ctx,
  chatId: number,
  messageId: number,
  text: string,
  replyMarkup?: TgInlineKeyboardMarkup | null,
): Promise<void> {
  try {
    await ctx.api.editMessageText(chatId, messageId, text, { replyMarkup });
  } catch (error) {
    const message = (error as Error).message || "";
    if (message.includes("message is not modified")) return;
    console.error("editMessageText failed", error);
  }
}

async function answer(
  ctx: Ctx,
  queryId: string,
  text?: string,
  showAlert = false,
): Promise<void> {
  try {
    await ctx.api.answerCallbackQuery(queryId, text, showAlert);
  } catch (error) {
    console.error("answerCallbackQuery failed", error);
  }
}

// ------------------------------------------------------------
// Access control
// ------------------------------------------------------------

function accessIdentityMessage(user: TgUser): string {
  const username = user.username ? `@${user.username}` : "تنظیم نشده";
  return (
    "🔐 بررسی دسترسی ربات\n\n" +
    `🆔 شناسه عددی تلگرام: ${user.id}\n` +
    `👤 نام کاربری: ${username}\n` +
    `📛 نام نمایشی: ${user.first_name}\n\n` +
    "⛔ دسترسی شما هنوز فعال نشده است.\n\n" +
    "برای فعال‌سازی، شناسه عددی بالا را برای مدیر اصلی ربات ارسال کن.\n" +
    "پس از ثبت شناسه در فهرست کاربران مجاز، دسترسی شما فعال می‌شود.\n" +
    "نام کاربری صرفاً جهت شناسایی است و ملاک دسترسی نیست. " +
    "پس از تغییر نام کاربری نیز دسترسی شما حفظ می‌شود. "
  );
}

async function denyUnauthorized(
  ctx: Ctx,
  update: TgUpdate,
  user: TgUser,
): Promise<void> {
  const query = update.callback_query;
  const message = update.message || update.edited_message;

  if (query) {
    await answer(
      ctx,
      query.id,
      "⛔ دسترسی شما فعال نیست. برای دریافت راهنما به گفت‌وگوی خصوصی ربات مراجعه کن.",
      true,
    );
    return;
  }

  const chat = message?.chat;
  if (!chat || chat.type !== "private") {
    if (message && !query) {
      await reply(
        ctx,
        message,
        "⛔ دسترسی فعال نیست. برای دریافت شناسه و راهنمای فعال‌سازی، " +
          "در گفت‌وگوی خصوصی ربات دستور /start را ارسال کن.",
      );
    }
    return;
  }

  if (message) {
    await reply(ctx, message, accessIdentityMessage(user));
  }
}

// ------------------------------------------------------------
// Channel diagnostics
// ------------------------------------------------------------

async function getChannelReport(ctx: Ctx): Promise<string> {
  const channel = channelReference(ctx.config.channel);
  if (channel === null) {
    return "⚠️ کانال آزمایشی تنظیم نشده است.";
  }
  try {
    const channelInfo = await ctx.api.getChat(channel);
    if (channelInfo.type !== "channel") {
      return "❌ مقصد انتخاب‌شده کانال تلگرامی نیست.";
    }
    const botInfo = await ctx.api.getMe();
    const member = await ctx.api.getChatMember(channelInfo.id, botInfo.id);

    let channelAdmin = false;
    let canPost = false;
    if (member.status === "creator") {
      channelAdmin = true;
      canPost = true;
    } else if (member.status === "administrator") {
      channelAdmin = true;
      canPost = Boolean(member.can_post_messages);
    }

    return (
      "📢 گزارش اتصال کانال\n\n" +
      `🏷 نام کانال: ${channelInfo.title || ""}\n` +
      `🆔 شناسه کانال: ${channelInfo.id}\n` +
      `🤖 ربات: @${botInfo.username || ""}\n\n` +
      `👮 مدیر کانال: ${channelAdmin ? "✅ بله" : "❌ خیر"}\n` +
      `📤 مجوز ارسال پیام: ${canPost ? "✅ فعال" : "❌ غیرفعال"}\n\n` +
      (channelAdmin && canPost
        ? "🟢 کانال آماده انتشار است."
        : "🔴 دسترسی ربات را اصلاح کن.")
    );
  } catch (error) {
    console.error("Channel diagnostics failed", error);
    return (
      "❌ بررسی کانال ناموفق بود.\n\n" +
      `نوع خطا: ${(error as Error).name}`
    );
  }
}

// ------------------------------------------------------------
// Sources text
// ------------------------------------------------------------

function getSourcesText(sources: Awaited<ReturnType<typeof getAllSources>>): string {
  if (!sources.length) return "هنوز هیچ منبعی ثبت نشده است.";
  const lines = ["🌐 فهرست منابع خبری", ""];
  for (const source of sources.slice(0, 18)) {
    const categoryInfo = CATEGORIES[source.category];
    const categoryName = categoryInfo ? categoryInfo.name : source.category;
    const status = source.enabled ? "🟢 فعال" : "🔴 غیرفعال";
    const sourceType = source.source_type === "rss" ? "RSS" : "تلگرام";
    lines.push(
      `🆔 شناسه: ${source.id}\n` +
        `📌 نام: ${source.name}\n` +
        `🔎 نوع: ${sourceType}\n` +
        `📂 دسته: ${categoryName}\n` +
        `📊 وضعیت: ${status}\n` +
        "--------------------",
    );
  }
  return lines.join("\n");
}

// ------------------------------------------------------------
// Basic commands
// ------------------------------------------------------------

async function cmdStart(ctx: Ctx, message: TgMessage, user: TgUser): Promise<void> {
  const username = user.username ? `@${user.username}` : "تنظیم نشده";
  await reply(
    ctx,
    message,
    `سلام ${user.first_name} 👋\n\n` +
      "✅ دسترسی حساب شما تأیید شد.\n\n" +
      `🆔 شناسه شما: ${user.id}\n` +
      `👤 نام کاربری: ${username}\n\n` +
      "به دستیار رسانه‌ای انجمن علمی کامپیوتر خوش آمدی.\n\n" +
      "📰 اخبار فناوری\n" +
      "🤖 هوش مصنوعی\n" +
      "🔐 امنیت سایبری\n" +
      "🎓 رویدادهای دانشگاهی\n" +
      "🏆 مسابقات علمی\n" +
      "💻 کارگاه‌ها و دوره‌های آموزشی\n" +
      "📣 فراخوان‌های علمی\n\n" +
      "برای ارسال محتوا به صف بررسی مدیر، دستور /new را بفرست.\n" +
      "برای مشاهده سایر دستورات /help را ارسال کن.",
  );
}

async function cmdHelp(ctx: Ctx, message: TgMessage, user: TgUser): Promise<void> {
  let helpText: string;
  if (isAdmin(ctx.config, user.id)) {
    helpText =
      "📌 راهنمای دستورات مدیریتی ربات\n\n" +
      "/start - شروع کار\n" +
      "/help - راهنما\n" +
      "/myid - شناسه تلگرام\n" +
      "/ping - وضعیت ربات\n" +
      "/admin - پنل مدیریت\n" +
      "/new - ثبت محتوای دستی\n" +
      "/cancel - لغو عملیات\n" +
      "/sources - فهرست منابع\n" +
      "/fetchnews - جمع‌آوری اخبار\n" +
      "/events - رویدادهای ثبت‌شده\n" +
      "/qualityreport - گزارش کیفیت\n" +
      "/checkchannel - بررسی کانال\n\n" +
      "مدیریت منابع:\n" +
      "/addsource\n" +
      "/sourceenable ID\n" +
      "/sourcedisable ID\n" +
      "/sourcedelete ID";
  } else {
    helpText =
      "📌 راهنمای استفاده از ربات\n\n" +
      "/start - نمایش وضعیت دسترسی\n" +
      "/help - راهنما\n" +
      "/myid - نمایش شناسه تلگرام\n" +
      "/ping - بررسی آنلاین بودن ربات\n" +
      "/new - ارسال خبر، رویداد یا پوستر برای بررسی مدیر\n" +
      "/cancel - لغو ثبت محتوا\n\n" +
      "محتوای ارسالی پس از بررسی مدیر اصلی و تأیید او امکان انتشار در کانال را دارد.";
  }
  await reply(ctx, message, helpText);
}

async function cmdMyId(ctx: Ctx, message: TgMessage, user: TgUser): Promise<void> {
  if (message.chat.type !== "private") {
    await reply(ctx, message, "این دستور را در گفت‌وگوی خصوصی اجرا کن.");
    return;
  }
  await reply(ctx, message, `🆔 شناسه عددی تلگرام شما:\n\n${user.id}`);
}

async function cmdPing(ctx: Ctx, message: TgMessage): Promise<void> {
  await reply(
    ctx,
    message,
    "✅ ربات آنلاین است.\nارتباط با تلگرام برقرار است.",
  );
}

async function cmdAdmin(ctx: Ctx, message: TgMessage, user: TgUser): Promise<void> {
  if (message.chat.type !== "private") {
    await reply(ctx, message, "پنل مدیریت فقط در گفت‌وگوی خصوصی قابل استفاده است.");
    return;
  }
  if (!isAdmin(ctx.config, user.id)) {
    await reply(ctx, message, "⛔ شما اجازه ورود به پنل مدیریت را ندارید.");
    return;
  }
  await reply(
    ctx,
    message,
    "🛡 پنل مدیریت انجمن علمی کامپیوتر\n\n" +
      "یکی از امکانات مدیریتی را انتخاب کن:",
    adminKeyboard(),
  );
}

async function cmdNew(ctx: Ctx, message: TgMessage, user: TgUser): Promise<void> {
  if (message.chat.type !== "private") {
    await reply(ctx, message, "⛔ اجازه ثبت محتوا را نداری.");
    return;
  }
  const state: UserState = { content_state: "awaiting_content" };
  await setState(ctx.env.DB, user.id, state);
  await reply(
    ctx,
    message,
    "📝 ثبت محتوای جدید\n\n" +
      "متن فارسی یا پوستر همراه توضیحات را ارسال کن.\n\n" +
      "برای ثبت منبع از این قالب استفاده کن:\n" +
      "منبع: https://example.com\n\n" +
      "برای رویدادها اطلاعاتی مثل تاریخ، ساعت، محل و مهلت ثبت‌نام را بنویس.\n\n" +
      "برای لغو /cancel را ارسال کن.",
  );
}

async function cmdCancel(ctx: Ctx, message: TgMessage, user: TgUser): Promise<void> {
  await clearState(ctx.env.DB, user.id);
  await reply(ctx, message, "✅ عملیات لغو شد.");
}

// ------------------------------------------------------------
// Manual content receive
// ------------------------------------------------------------

async function receiveContent(
  ctx: Ctx,
  message: TgMessage,
  user: TgUser,
): Promise<void> {
  if (message.chat.type !== "private") return;

  const state = (await getState(ctx.env.DB, user.id)) || {};
  const editingId = state.editing_draft_id;
  if (!editingId && state.content_state !== "awaiting_content") return;

  let rawText: string;
  let mediaFileId: string | null = null;
  let mediaType: string | null = null;

  if (message.photo && message.photo.length) {
    rawText = (message.caption || "").trim();
    mediaFileId = message.photo[message.photo.length - 1].file_id;
    mediaType = "photo";
    if (!rawText) {
      await reply(ctx, message, "لطفاً توضیحات فارسی را در Caption عکس بنویس.");
      return;
    }
  } else {
    rawText = (message.text || "").trim();
  }

  if (!rawText) {
    await reply(ctx, message, "متن محتوا خالی است.");
    return;
  }

  if (Array.from(rawText).length > MAX_CONTENT_LENGTH) {
    await reply(
      ctx,
      message,
      `حداکثر طول محتوا ${MAX_CONTENT_LENGTH} کاراکتر است.`,
    );
    return;
  }

  if (!isPersian(rawText)) {
    await reply(
      ctx,
      message,
      "⛔ فقط محتوای فارسی پذیرفته می‌شود.\n\nمتن انگلیسی را ارسال نکن.",
    );
    return;
  }

  // ---------------------------------------------
  // EDIT EXISTING DRAFT
  // ---------------------------------------------
  if (editingId) {
    const draft = await getDraft(ctx.env.DB, editingId);
    if (!draft || draft.status !== "pending") {
      await clearState(ctx.env.DB, user.id);
      await reply(ctx, message, "این پیش‌نویس دیگر قابل ویرایش نیست.");
      return;
    }

    const category = draft.category;
    let title: string;
    let formattedText: string;
    let eventData: Record<string, unknown> | null;
    try {
      [title, formattedText] = formatContent(
        category,
        rawText,
        Boolean(mediaFileId),
      );
      eventData = getEventData(category, rawText);
      const updated = await updatePendingDraft(ctx.env.DB, {
        draftId: editingId,
        title,
        rawText,
        formattedText,
        mediaFileId,
        mediaType,
        eventData,
      });
      if (!updated) {
        await reply(ctx, message, "ویرایش پیش‌نویس انجام نشد.");
        return;
      }
    } catch (error) {
      if (
        error instanceof Error &&
        (error instanceof DuplicateContentError || error.message)
      ) {
        await reply(ctx, message, `⚠️ ${error.message}`);
      } else {
        await reply(ctx, message, "⚠️ خطا در ویرایش پیش‌نویس.");
      }
      return;
    }

    await clearState(ctx.env.DB, user.id);

    await evaluateAndStoreQuality(ctx.env.DB, editingId, {
      category,
      title,
      rawText,
      sourceUrl: draft.source_url || "",
      publishedAt: draft.source_published_at || "",
      eventData,
    });

    const updatedDraft = await getDraft(ctx.env.DB, editingId);
    if (!updatedDraft) return;

    try {
      await sendReview(ctx.api, ctx.env, updatedDraft);
      await reply(ctx, message, "✅ نسخه اصلاح‌شده برای بررسی مجدد ارسال شد.");
    } catch (error) {
      console.error("Updated draft notification failed", error);
      await reply(
        ctx,
        message,
        "پیش‌نویس ذخیره شد ولی ارسال پیش‌نمایش ناموفق بود.",
      );
    }
    return;
  }

  // ---------------------------------------------
  // NEW DRAFT
  // ---------------------------------------------
  const newState: UserState = {
    content_state: "awaiting_category",
    draft_text: rawText,
    draft_media_file_id: mediaFileId,
    draft_media_type: mediaType,
  };
  await setState(ctx.env.DB, user.id, newState);
  await reply(
    ctx,
    message,
    "📂 دسته‌بندی محتوا را انتخاب کن:",
    categoryKeyboard(),
  );
}

// ------------------------------------------------------------
// Category callback
// ------------------------------------------------------------

async function categoryCallback(
  ctx: Ctx,
  update: TgUpdate,
  user: TgUser,
): Promise<void> {
  const query = update.callback_query!;
  const message = query.message;

  if (!message || message.chat.type !== "private") {
    await answer(ctx, query.id, "⛔ دسترسی غیرمجاز.", true);
    return;
  }

  const state = (await getState(ctx.env.DB, user.id)) || {};
  if (state.content_state !== "awaiting_category") {
    await answer(ctx, query.id, "فرایند ثبت محتوا منقضی شده است.", true);
    return;
  }

  const category = (query.data || "").split(":").pop() || "";
  const rawText = state.draft_text;
  if (!Object.prototype.hasOwnProperty.call(CATEGORIES, category) || !rawText) {
    await answer(ctx, query.id, "دسته‌بندی یا متن معتبر نیست.", true);
    return;
  }

  const mediaFileId = state.draft_media_file_id ?? null;
  const mediaType = state.draft_media_type ?? null;
  const sourceUrl = extractManualSourceUrl(rawText);

  let draftId: number;
  try {
    draftId = await createQualityCheckedDraft(ctx.env.DB, {
      authorId: user.id,
      category,
      rawText,
      sourceUrl,
      mediaFileId,
      mediaType,
    });
  } catch (error) {
    if (error instanceof DuplicateContentError) {
      await answer(
        ctx,
        query.id,
        `محتوای مشابه با شناسه ${error.existingId} وجود دارد.`,
        true,
      );
      return;
    }
    if (error instanceof Error && error.message) {
      await answer(ctx, query.id, error.message.slice(0, 180), true);
      return;
    }
    console.error("Manual draft creation failed", error);
    await answer(ctx, query.id, "خطا در ثبت محتوا.", true);
    return;
  }

  await clearState(ctx.env.DB, user.id);
  await answer(ctx, query.id);
  await safeEdit(ctx, message.chat.id, message.message_id, `✅ پیش‌نویس شماره ${draftId} ذخیره شد.`);

  const draft = await getDraft(ctx.env.DB, draftId);
  if (!draft) return;
  try {
    await sendReview(ctx.api, ctx.env, draft);
  } catch (error) {
    console.error("Admin review notification failed", error);
    await safeNotify(
      ctx.api,
      user.id,
      "⚠️ پیش‌نویس ذخیره شد اما ارسال آن برای ادمین اصلی ناموفق بود.",
    );
  }
}

// ------------------------------------------------------------
// Draft review callback (owner only)
// ------------------------------------------------------------

async function draftCallback(
  ctx: Ctx,
  update: TgUpdate,
  user: TgUser,
): Promise<void> {
  const query = update.callback_query!;
  const message = query.message;

  if (!isOwner(ctx.config, user.id)) {
    await answer(
      ctx,
      query.id,
      "⛔ فقط ادمین اصلی اجازه این عملیات را دارد.",
      true,
    );
    return;
  }
  if (!message || message.chat.type !== "private") {
    await answer(ctx, query.id, "این عملیات فقط در گفت‌وگوی خصوصی مجاز است.", true);
    return;
  }

  const parts = (query.data || "").split(":");
  const action = parts[1];
  const draftId = parseInt(parts[2], 10);
  if (!action || !Number.isFinite(draftId)) {
    await answer(ctx, query.id, "درخواست نامعتبر است.", true);
    return;
  }

  const draft = await getDraft(ctx.env.DB, draftId);
  if (!draft) {
    await answer(ctx, query.id, "پیش‌نویس پیدا نشد.", true);
    return;
  }

  if (action === "edit") {
    if (draft.status !== "pending") {
      await answer(
        ctx,
        query.id,
        "فقط پیش‌نویس در انتظار تأیید قابل ویرایش است.",
        true,
      );
      return;
    }
    await setState(ctx.env.DB, user.id, { editing_draft_id: draftId });
    await answer(ctx, query.id);
    await safeEdit(
      ctx,
      message.chat.id,
      message.message_id,
      `✏️ ویرایش پیش‌نویس شماره ${draftId}\n\n` +
        "نسخه اصلاح‌شده متن یا پوستر همراه توضیحات را ارسال کن.\n\n" +
        "برای حذف پوستر، فقط متن را بفرست.\n" +
        "برای لغو /cancel را ارسال کن.",
    );
    return;
  }

  if (action === "approve") {
    if (draft.status !== "pending") {
      await answer(ctx, query.id, "این محتوا قبلاً بررسی شده است.", true);
      return;
    }
    const updated = await approveDraft(ctx.env.DB, draftId, user.id);
    if (!updated) {
      await answer(ctx, query.id, "تأیید محتوا ناموفق بود.", true);
      return;
    }
    const freshDraft = await getDraft(ctx.env.DB, draftId);
    if (!freshDraft) return;

    await answer(ctx, query.id, "محتوا تأیید شد. در حال انتشار...");
    await safeEdit(
      ctx,
      message.chat.id,
      message.message_id,
      `در حال انتشار محتوای شماره ${draftId}...`,
    );

    const publishResult = await publishApprovedDraft(
      ctx.env.DB,
      ctx.api,
      ctx.env,
      freshDraft,
    );

    if (publishResult.ok) {
      await safeEdit(
        ctx,
        message.chat.id,
        message.message_id,
        `✅ محتوای شماره ${draftId} منتشر شد.\n\n` +
          `🆔 شناسه پیام کانال: ${publishResult.result}`,
      );
      await safeNotify(
        ctx.api,
        freshDraft.author_id,
        `✅ محتوای شماره ${draftId} تأیید و منتشر شد.`,
      );
    } else {
      await safeEdit(
        ctx,
        message.chat.id,
        message.message_id,
        `⚠️ انتشار ناموفق بود.\n\n${publishResult.result}\n\n` +
          "در صورت بروز خطای ارتباطی، ابتدا کانال را بررسی کن؛ " +
          "ممکن است تلگرام پیام را دریافت کرده باشد.",
        publishResult.canRetry ? draftKeyboard(draftId, true) : null,
      );
    }
    return;
  }

  if (action === "publish") {
    if (draft.status === "published") {
      await answer(ctx, query.id, "این محتوا قبلاً منتشر شده است.", true);
      return;
    }
    if (draft.status !== "approved") {
      await answer(ctx, query.id, "این محتوا قبلاً تأیید نشده است.", true);
      return;
    }
    await answer(ctx, query.id, "در حال بررسی و تلاش مجدد...");
    const publishResult = await publishApprovedDraft(
      ctx.env.DB,
      ctx.api,
      ctx.env,
      draft,
    );
    if (publishResult.ok) {
      await safeEdit(
        ctx,
        message.chat.id,
        message.message_id,
        `✅ محتوا منتشر شد.\n🆔 شناسه پیام: ${publishResult.result}`,
      );
    } else {
      await safeEdit(
        ctx,
        message.chat.id,
        message.message_id,
        `⚠️ انتشار ناموفق بود.\n\n${publishResult.result}`,
        publishResult.canRetry ? draftKeyboard(draftId, true) : null,
      );
    }
    return;
  }

  if (action === "reject") {
    if (draft.status !== "pending") {
      await answer(ctx, query.id, "این محتوا قبلاً بررسی شده است.", true);
      return;
    }
    const updated = await rejectDraft(ctx.env.DB, draftId, user.id);
    if (!updated) {
      await answer(ctx, query.id, "رد محتوا ناموفق بود.", true);
      return;
    }
    await answer(ctx, query.id, "محتوا رد شد.");
    await safeEdit(
      ctx,
      message.chat.id,
      message.message_id,
      `❌ محتوای شماره ${draftId} توسط ادمین اصلی رد شد.`,
    );
    await safeNotify(
      ctx.api,
      draft.author_id,
      `❌ محتوای شماره ${draftId} رد شد.`,
    );
    return;
  }

  await answer(ctx, query.id, "درخواست نامعتبر است.", true);
}

// ------------------------------------------------------------
// Admin panel callback
// ------------------------------------------------------------

async function adminCallback(
  ctx: Ctx,
  update: TgUpdate,
  user: TgUser,
): Promise<void> {
  const query = update.callback_query!;
  const message = query.message;
  const data = query.data || "";

  if (!isAdmin(ctx.config, user.id)) {
    await answer(ctx, query.id, "⛔ دسترسی غیرمجاز.", true);
    return;
  }
  if (!message || message.chat.type !== "private") {
    await answer(
      ctx,
      query.id,
      "این پنل فقط در گفت‌وگوی خصوصی قابل استفاده است.",
      true,
    );
    return;
  }

  await answer(ctx, query.id);
  const chatId = message.chat.id;
  const messageId = message.message_id;

  if (data === "admin:home") {
    await safeEdit(
      ctx,
      chatId,
      messageId,
      "🛡 پنل مدیریت انجمن علمی کامپیوتر",
      adminKeyboard(),
    );
    return;
  }

  if (data === "admin:new") {
    await setState(ctx.env.DB, user.id, { content_state: "awaiting_content" });
    await safeEdit(
      ctx,
      chatId,
      messageId,
      "📝 ثبت محتوای جدید\n\n" +
        "متن فارسی یا پوستر همراه توضیحات را ارسال کن.\n\n" +
        "برای لغو /cancel را ارسال کن.",
    );
    return;
  }

  if (data === "admin:fetch") {
    await safeEdit(ctx, chatId, messageId, "🔎 در حال جمع‌آوری اخبار و رویدادها...");
    try {
      const result = await runRssCollection(ctx.env, MANUAL_BATCH_SIZE);
      await safeEdit(
        ctx,
        chatId,
        messageId,
        formatCollectionReport(result),
        adminKeyboard(),
      );
    } catch (error) {
      console.error("Manual collection failed", error);
      await safeEdit(
        ctx,
        chatId,
        messageId,
        "❌ جمع‌آوری اخبار ناموفق بود.",
        adminKeyboard(),
      );
    }
    return;
  }

  if (data === "admin:sources") {
    const sources = await getAllSources(ctx.env.DB);
    await safeEdit(ctx, chatId, messageId, getSourcesText(sources), adminKeyboard());
    return;
  }

  if (data === "admin:quality") {
    const result = await getQualitySummary(ctx.env.DB);
    await safeEdit(
      ctx,
      chatId,
      messageId,
      "🧪 گزارش کیفیت محتوا\n\n" +
        `کل محتوا: ${result.total || 0}\n` +
        `میانگین امتیاز: ${result.average_score || 0}\n\n` +
        `🟢 کیفیت خوب: ${result.good_count || 0}\n` +
        `🟡 نیازمند بررسی: ${result.review_count || 0}\n` +
        `🔴 نیازمند اصلاح: ${result.weak_count || 0}\n\n` +
        "این ارزیابی جایگزین راستی‌آزمایی انسانی نیست.",
      adminKeyboard(),
    );
    return;
  }

  if (data === "admin:events") {
    const events = await searchEvents(ctx.env.DB, null, 8);
    let text: string;
    if (!events.length) {
      text = "هنوز اطلاعات ساختاریافته رویدادی ثبت نشده است.";
    } else {
      text = "📅 آخرین رویدادهای ثبت‌شده\n\n";
      for (const draft of events) {
        const details = draft.event_data as Record<string, string>;
        const eventDate = (details && details["date"]) || "نامشخص";
        text +=
          `🆔 ${draft.id}\n` +
          `📌 ${draft.title}\n` +
          `📅 ${eventDate}\n` +
          `📊 وضعیت: ${draft.status}\n` +
          "--------------------\n";
      }
    }
    await safeEdit(ctx, chatId, messageId, text.slice(0, 3900), adminKeyboard());
    return;
  }

  if (data === "admin:status") {
    const botInfo = await ctx.api.getMe();
    const allSources = await getAllSources(ctx.env.DB);
    const activeSources = await getEnabledSources(ctx.env.DB);
    await safeEdit(
      ctx,
      chatId,
      messageId,
      "📊 وضعیت سیستم\n\n" +
        "🟢 ربات آنلاین است.\n" +
        `🤖 نام ربات: @${botInfo.username || ""}\n` +
        `🆔 شناسه ربات: ${botInfo.id}\n` +
        `👮 تعداد مدیران: ${ctx.config.adminIds.size}\n` +
        `👑 ادمین اصلی: ${ctx.config.ownerId ? "تنظیم شده" : "تنظیم نشده"}\n` +
        `🌐 کل منابع: ${allSources.length}\n` +
        `🟢 منابع فعال: ${activeSources.length}\n` +
        `📢 کانال آزمایشی: ${ctx.config.channel || "تنظیم نشده"}`,
      adminKeyboard(),
    );
    return;
  }

  if (data === "admin:channel") {
    const report = await getChannelReport(ctx);
    await safeEdit(ctx, chatId, messageId, report, adminKeyboard());
    return;
  }

  if (data === "admin:history") {
    if (!isOwner(ctx.config, user.id)) {
      await safeEdit(
        ctx,
        chatId,
        messageId,
        "⛔ مشاهده سوابق فقط برای ادمین اصلی مجاز است.",
        adminKeyboard(),
      );
      return;
    }
    const drafts = await getRecentDrafts(ctx.env.DB, 10);
    let history: string;
    if (!drafts.length) {
      history = "هنوز محتوایی ثبت نشده است.";
    } else {
      history = "📚 آخرین محتواها\n\n";
      for (const draft of drafts) {
        const categoryInfo = CATEGORIES[draft.category];
        const categoryName = categoryInfo ? categoryInfo.name : draft.category;
        const sourceName = draft.source_name || "ارسال دستی";
        const qualityScore =
          draft.quality_score != null ? draft.quality_score : "ارزیابی نشده";
        history +=
          `🆔 ${draft.id}\n` +
          `📌 ${draft.title}\n` +
          `📂 ${categoryName}\n` +
          `📊 وضعیت: ${draft.status}\n` +
          `⭐ امتیاز کیفیت: ${qualityScore}\n` +
          `🌐 منبع: ${sourceName}\n` +
          "--------------------\n";
      }
    }
    await safeEdit(
      ctx,
      chatId,
      messageId,
      history.slice(0, 3900),
      adminKeyboard(),
    );
    return;
  }

  if (data === "admin:myid") {
    await safeEdit(
      ctx,
      chatId,
      messageId,
      `🆔 شناسه عددی شما:\n\n${user.id}`,
      adminKeyboard(),
    );
    return;
  }
}

// ------------------------------------------------------------
// Source management commands
// ------------------------------------------------------------

async function cmdSources(ctx: Ctx, message: TgMessage, user: TgUser): Promise<void> {
  if (message.chat.type !== "private" || !isAdmin(ctx.config, user.id)) {
    await reply(ctx, message, "⛔ دسترسی غیرمجاز.");
    return;
  }
  const sources = await getAllSources(ctx.env.DB);
  await reply(ctx, message, getSourcesText(sources));
}

async function cmdAddSource(
  ctx: Ctx,
  message: TgMessage,
  user: TgUser,
  args: string,
): Promise<void> {
  if (message.chat.type !== "private" || !isOwner(ctx.config, user.id)) {
    await reply(ctx, message, "⛔ فقط ادمین اصلی اجازه افزودن منبع دارد.");
    return;
  }

  const parts = args.split("|").map((item) => item.trim());
  if (parts.length !== 4) {
    await reply(
      ctx,
      message,
      "فرمت افزودن RSS:\n\n" +
        "/addsource rss | نام | آدرس RSS | دسته\n\n" +
        "فرمت افزودن کانال:\n\n" +
        "/addsource telegram | نام | username | دسته",
    );
    return;
  }

  const [sourceType, name, locator, category] = parts;
  const [success, result] = await addSource(ctx.env.DB, {
    sourceType,
    name,
    locator,
    category,
  });

  if (success) {
    await reply(
      ctx,
      message,
      "✅ منبع با موفقیت ثبت شد.\n\n" +
        `🆔 شناسه: ${result}\n` +
        `📌 نام: ${name}`,
    );
  } else {
    await reply(ctx, message, `❌ ${result}`);
  }
}

async function sourceStatusCommand(
  ctx: Ctx,
  message: TgMessage,
  user: TgUser,
  args: string,
  enabled: boolean,
): Promise<void> {
  if (message.chat.type !== "private" || !isOwner(ctx.config, user.id)) {
    await reply(ctx, message, "⛔ فقط ادمین اصلی اجازه تغییر منابع را دارد.");
    return;
  }
  const arg = args.split(/\s+/).filter(Boolean)[0];
  if (!arg) {
    await reply(ctx, message, "شناسه منبع را وارد کن.");
    return;
  }
  const sourceId = parseInt(arg, 10);
  if (!Number.isFinite(sourceId)) {
    await reply(ctx, message, "شناسه باید عددی باشد.");
    return;
  }
  const source = await getSource(ctx.env.DB, sourceId);
  if (!source) {
    await reply(ctx, message, "منبع پیدا نشد.");
    return;
  }
  const changed = await setSourceEnabled(ctx.env.DB, sourceId, enabled);
  if (!changed) {
    await reply(ctx, message, "تغییر وضعیت ناموفق بود.");
    return;
  }
  await reply(
    ctx,
    message,
    `✅ منبع ${source.name} اکنون ${enabled ? "فعال" : "غیرفعال"} است.`,
  );
}

async function cmdSourceDelete(
  ctx: Ctx,
  message: TgMessage,
  user: TgUser,
  args: string,
): Promise<void> {
  if (message.chat.type !== "private" || !isOwner(ctx.config, user.id)) {
    await reply(ctx, message, "⛔ فقط ادمین اصلی اجازه حذف منابع را دارد.");
    return;
  }
  const arg = args.split(/\s+/).filter(Boolean)[0];
  if (!arg) {
    await reply(ctx, message, "شناسه منبع را وارد کن.");
    return;
  }
  const sourceId = parseInt(arg, 10);
  if (!Number.isFinite(sourceId)) {
    await reply(ctx, message, "شناسه نامعتبر است.");
    return;
  }
  const source = await getSource(ctx.env.DB, sourceId);
  if (!source) {
    await reply(ctx, message, "منبع پیدا نشد.");
    return;
  }
  if (source.is_builtin) {
    await reply(
      ctx,
      message,
      "منابع پیش‌فرض حذف نمی‌شوند؛ آن‌ها را غیرفعال کن.",
    );
    return;
  }
  const deleted = await deleteSource(ctx.env.DB, sourceId);
  if (deleted) {
    await reply(ctx, message, `✅ منبع ${source.name} حذف شد.`);
  } else {
    await reply(ctx, message, "حذف منبع انجام نشد.");
  }
}

// ------------------------------------------------------------
// Collection / report commands
// ------------------------------------------------------------

async function cmdFetchNews(
  ctx: Ctx,
  message: TgMessage,
  user: TgUser,
): Promise<void> {
  if (message.chat.type !== "private" || !isAdmin(ctx.config, user.id)) {
    await reply(ctx, message, "⛔ دسترسی غیرمجاز.");
    return;
  }
  const statusMessage = await ctx.api.sendMessage(
    message.chat.id,
    "🔎 در حال بررسی منابع خبری فارسی...",
  );
  try {
    const result = await runRssCollection(ctx.env, MANUAL_BATCH_SIZE);
    await safeEdit(
      ctx,
      message.chat.id,
      statusMessage.message_id,
      formatCollectionReport(result),
    );
  } catch (error) {
    console.error("Manual collection failed", error);
    await safeEdit(
      ctx,
      message.chat.id,
      statusMessage.message_id,
      "❌ جمع‌آوری اخبار ناموفق بود. لاگ‌ها را بررسی کن.",
    );
  }
}

async function cmdEvents(ctx: Ctx, message: TgMessage, user: TgUser): Promise<void> {
  if (message.chat.type !== "private" || !isAdmin(ctx.config, user.id)) {
    await reply(ctx, message, "⛔ دسترسی غیرمجاز.");
    return;
  }
  const events = await searchEvents(ctx.env.DB, null, 10);
  if (!events.length) {
    await reply(
      ctx,
      message,
      "هنوز اطلاعات ساختاریافته رویدادی ثبت نشده است.",
    );
    return;
  }
  for (const draft of events) {
    await reply(ctx, message, formatEventReport(draft).slice(0, 3900));
  }
}

async function cmdQualityReport(
  ctx: Ctx,
  message: TgMessage,
  user: TgUser,
): Promise<void> {
  if (message.chat.type !== "private" || !isAdmin(ctx.config, user.id)) {
    await reply(ctx, message, "⛔ دسترسی غیرمجاز.");
    return;
  }
  const result = await getQualitySummary(ctx.env.DB);
  await reply(
    ctx,
    message,
    "🧪 گزارش کلی کیفیت محتوا\n\n" +
      `📊 کل محتوای ارزیابی‌شده: ${result.total || 0}\n` +
      `⭐ میانگین امتیاز: ${result.average_score || 0}\n\n` +
      `🟢 کیفیت خوب: ${result.good_count || 0}\n` +
      `🟡 نیازمند بررسی: ${result.review_count || 0}\n` +
      `🔴 نیازمند اصلاح: ${result.weak_count || 0}\n\n` +
      "امتیاز کیفیت، صحت خبر را تضمین نمی‌کند.",
  );
}

async function cmdCheckChannel(
  ctx: Ctx,
  message: TgMessage,
  user: TgUser,
): Promise<void> {
  if (message.chat.type !== "private" || !isAdmin(ctx.config, user.id)) {
    await reply(ctx, message, "⛔ دسترسی غیرمجاز.");
    return;
  }
  await reply(ctx, message, await getChannelReport(ctx));
}

// ------------------------------------------------------------
// Allowlist management (owner) — KV replacement for the JSON file
// ------------------------------------------------------------

async function cmdAllow(
  ctx: Ctx,
  message: TgMessage,
  user: TgUser,
  args: string,
): Promise<void> {
  if (message.chat.type !== "private" || !isOwner(ctx.config, user.id)) {
    await reply(ctx, message, "⛔ فقط ادمین اصلی اجازه این عملیات را دارد.");
    return;
  }
  const arg = args.split(/\s+/).filter(Boolean)[0];
  const target = arg ? parseInt(arg, 10) : NaN;
  if (!Number.isFinite(target) || target <= 0) {
    await reply(
      ctx,
      message,
      "فرمت: /allow 123456789\n\nشناسه عددی کاربر را وارد کن.",
    );
    return;
  }
  const added = await allowUser(ctx.env.AUTH, target);
  await reply(
    ctx,
    message,
    added
      ? `✅ کاربر ${target} به فهرست مجاز اضافه شد.`
      : `ℹ️ کاربر ${target} قبلاً در فهرست بود.`,
  );
}

async function cmdDeny(
  ctx: Ctx,
  message: TgMessage,
  user: TgUser,
  args: string,
): Promise<void> {
  if (message.chat.type !== "private" || !isOwner(ctx.config, user.id)) {
    await reply(ctx, message, "⛔ فقط ادمین اصلی اجازه این عملیات را دارد.");
    return;
  }
  const arg = args.split(/\s+/).filter(Boolean)[0];
  const target = arg ? parseInt(arg, 10) : NaN;
  if (!Number.isFinite(target) || target <= 0) {
    await reply(
      ctx,
      message,
      "فرمت: /deny 123456789\n\nشناسه عددی کاربر را وارد کن.",
    );
    return;
  }
  const removed = await denyUser(ctx.env.AUTH, target);
  await reply(
    ctx,
    message,
    removed
      ? `✅ کاربر ${target} از فهرست مجاز حذف شد.`
      : `ℹ️ کاربر ${target} در فهرست نبود.`,
  );
}

async function cmdUsers(ctx: Ctx, message: TgMessage, user: TgUser): Promise<void> {
  if (message.chat.type !== "private" || !isOwner(ctx.config, user.id)) {
    await reply(ctx, message, "⛔ فقط ادمین اصلی اجازه این عملیات را دارد.");
    return;
  }
  const ids = await listUsers(ctx.env.AUTH);
  const text = ids.length
    ? `👥 کاربران مجاز (${ids.length}):\n\n` + ids.join("\n")
    : "👥 فهرست کاربران مجاز خالی است.";
  await reply(ctx, message, text);
}

// ------------------------------------------------------------
// Dispatch
// ------------------------------------------------------------

function parseCommand(text: string): { command: string; args: string } | null {
  if (!text || !text.startsWith("/")) return null;
  const withoutSlash = text.slice(1);
  const firstNewline = withoutSlash.search(/[\s\n]/);
  const head = firstNewline === -1 ? withoutSlash : withoutSlash.slice(0, firstNewline);
  const command = "/" + head.split("@")[0].toLowerCase();
  const args =
    firstNewline === -1 ? "" : withoutSlash.slice(firstNewline).trim();
  return { command, args };
}

export async function handleUpdate(update: TgUpdate, env: Env): Promise<void> {
  const config = getConfig(env);
  const api = new TelegramAPI(config.botToken);
  const ctx: Ctx = { env, config, api };

  const user =
    update.callback_query?.from || update.message?.from || update.edited_message?.from;
  if (!user) return;

  const authorized = await isAuthorizedUser(config, env.AUTH, user.id);
  if (!authorized) {
    await denyUnauthorized(ctx, update, user);
    return;
  }

  const query = update.callback_query;
  if (query) {
    const data = query.data || "";
    if (data.startsWith("content:category:")) {
      await categoryCallback(ctx, update, user);
    } else if (data.startsWith("draft:")) {
      await draftCallback(ctx, update, user);
    } else if (data.startsWith("admin:")) {
      await adminCallback(ctx, update, user);
    }
    return;
  }

  const message = update.message || update.edited_message;
  if (!message) return;

  const parsed = parseCommand(message.text || "");
  if (parsed) {
    const { command, args } = parsed;
    switch (command) {
      case "/start":
        await cmdStart(ctx, message, user);
        return;
      case "/help":
        await cmdHelp(ctx, message, user);
        return;
      case "/myid":
        await cmdMyId(ctx, message, user);
        return;
      case "/ping":
        await cmdPing(ctx, message);
        return;
      case "/admin":
        await cmdAdmin(ctx, message, user);
        return;
      case "/new":
        await cmdNew(ctx, message, user);
        return;
      case "/cancel":
        await cmdCancel(ctx, message, user);
        return;
      case "/sources":
        await cmdSources(ctx, message, user);
        return;
      case "/addsource":
        await cmdAddSource(ctx, message, user, args);
        return;
      case "/sourceenable":
        await sourceStatusCommand(ctx, message, user, args, true);
        return;
      case "/sourcedisable":
        await sourceStatusCommand(ctx, message, user, args, false);
        return;
      case "/sourcedelete":
        await cmdSourceDelete(ctx, message, user, args);
        return;
      case "/fetchnews":
        await cmdFetchNews(ctx, message, user);
        return;
      case "/events":
        await cmdEvents(ctx, message, user);
        return;
      case "/qualityreport":
        await cmdQualityReport(ctx, message, user);
        return;
      case "/checkchannel":
        await cmdCheckChannel(ctx, message, user);
        return;
      case "/allow":
        await cmdAllow(ctx, message, user, args);
        return;
      case "/deny":
        await cmdDeny(ctx, message, user, args);
        return;
      case "/users":
        await cmdUsers(ctx, message, user);
        return;
      default:
        // Unknown command — ignore (parity with PTB: unmatched commands fall
        // through to no handler).
        return;
    }
  }

  // Regular text / photo message.
  if (message.text || (message.photo && message.photo.length) || message.caption) {
    await receiveContent(ctx, message, user);
  }
}

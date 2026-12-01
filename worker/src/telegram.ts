/**
 * Thin Telegram Bot API client using fetch (no external dependencies).
 */

import type {
  TgBotInfo,
  TgChatFullInfo,
  TgChatMember,
  TgCommand,
  TgInlineKeyboardMarkup,
  TgMessage,
} from "./tg-types.ts";

export class TelegramError extends Error {
  method: string;
  constructor(method: string, description: string) {
    super(`Telegram ${method} failed: ${description}`);
    this.method = method;
  }
}

export class TelegramAPI {
  private token: string;

  constructor(token: string) {
    this.token = token;
  }

  private async call<T>(
    method: string,
    params: Record<string, unknown>,
  ): Promise<T> {
    const response = await fetch(`https://api.telegram.org/bot${this.token}/${method}`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(params),
      signal: AbortSignal.timeout(30_000),
    });
    let data: { ok: boolean; result?: T; description?: string };
    try {
      data = (await response.json()) as typeof data;
    } catch {
      throw new TelegramError(method, `HTTP ${response.status}`);
    }
    if (!data.ok) {
      throw new TelegramError(method, data.description || `HTTP ${response.status}`);
    }
    return data.result as T;
  }

  getMe(): Promise<TgBotInfo> {
    return this.call<TgBotInfo>("getMe", {});
  }

  sendMessage(
    chatId: number | string,
    text: string,
    options: {
      replyMarkup?: TgInlineKeyboardMarkup;
      disableWebPagePreview?: boolean;
    } = {},
  ): Promise<TgMessage> {
    const params: Record<string, unknown> = {
      chat_id: chatId,
      text,
    };
    if (options.replyMarkup) params.reply_markup = options.replyMarkup;
    if (options.disableWebPagePreview !== undefined) {
      params.disable_web_page_preview = options.disableWebPagePreview;
    }
    return this.call<TgMessage>("sendMessage", params);
  }

  sendPhoto(
    chatId: number | string,
    photo: string,
    caption: string,
    options: { replyMarkup?: TgInlineKeyboardMarkup } = {},
  ): Promise<TgMessage> {
    const params: Record<string, unknown> = {
      chat_id: chatId,
      photo,
      caption,
    };
    if (options.replyMarkup) params.reply_markup = options.replyMarkup;
    return this.call<TgMessage>("sendPhoto", params);
  }

  answerCallbackQuery(
    callbackQueryId: string,
    text?: string,
    showAlert = false,
  ): Promise<boolean> {
    const params: Record<string, unknown> = { callback_query_id: callbackQueryId };
    if (text) {
      params.text = text;
      params.show_alert = showAlert;
    }
    return this.call<boolean>("answerCallbackQuery", params);
  }

  editMessageText(
    chatId: number | string,
    messageId: number,
    text: string,
    options: { replyMarkup?: TgInlineKeyboardMarkup | null } = {},
  ): Promise<TgMessage | boolean> {
    const params: Record<string, unknown> = {
      chat_id: chatId,
      message_id: messageId,
      text,
    };
    if (options.replyMarkup !== undefined) {
      if (options.replyMarkup) params.reply_markup = options.replyMarkup;
      else params.reply_markup = JSON.stringify({ inline_keyboard: [] });
    }
    return this.call<TgMessage | boolean>("editMessageText", params);
  }

  getChat(chatId: number | string): Promise<TgChatFullInfo> {
    return this.call<TgChatFullInfo>("getChat", { chat_id: chatId });
  }

  getChatMember(chatId: number | string, userId: number): Promise<TgChatMember> {
    return this.call<TgChatMember>("getChatMember", {
      chat_id: chatId,
      user_id: userId,
    });
  }

  setMyCommands(commands: TgCommand[]): Promise<boolean> {
    return this.call<boolean>("setMyCommands", { commands });
  }

  setWebhook(url: string, secretToken: string): Promise<boolean> {
    return this.call<boolean>("setWebhook", {
      url,
      secret_token: secretToken,
      allowed_updates: ["message", "callback_query"],
      drop_pending_updates: false,
    });
  }

  deleteWebhook(): Promise<boolean> {
    return this.call<boolean>("deleteWebhook", {});
  }
}

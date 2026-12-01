/**
 * D1 data layer (port of database.py v1.0.0).
 */

import { contentFingerprint, nowUtc } from "./util.ts";
import type { Assessment, PreviousDraft } from "./quality.ts";

export class DuplicateContentError extends Error {
  existingId: number;
  constructor(existingId: number) {
    super(`Duplicate content. Existing ID: ${existingId}`);
    this.existingId = existingId;
  }
}

export interface DraftRow {
  id: number;
  author_id: number;
  category: string;
  title: string;
  raw_text: string;
  formatted_text: string;
  status: string;
  reviewer_id: number | null;
  created_at: string;
  reviewed_at: string | null;
  published_at: string | null;
  channel_message_id: number | null;
  media_file_id: string | null;
  media_type: string | null;
  content_hash: string | null;
  source_id: string | null;
  source_name: string | null;
  source_url: string | null;
  source_published_at: string | null;
  event_data: string | null;
  quality_score: number | null;
  quality_status: string | null;
  quality_report: string | null;
  duplicate_of: number | null;
}

export interface DecodedDraft extends Omit<DraftRow, "event_data" | "quality_report"> {
  event_data: Record<string, unknown>;
  quality_report: Record<string, unknown>;
}

function decodeJson(value: string | null): Record<string, unknown> {
  if (!value) return {};
  try {
    const parsed = JSON.parse(value);
    return parsed && typeof parsed === "object" ? parsed : {};
  } catch {
    return {};
  }
}

function decodeDraft(row: DraftRow | null): DecodedDraft | null {
  if (!row) return null;
  return {
    ...row,
    event_data: decodeJson(row.event_data),
    quality_report: decodeJson(row.quality_report),
  };
}

async function findDuplicateRow(
  db: D1Database,
  fingerprint: string,
  sourceUrl: string | null,
): Promise<number | null> {
  let row: { id: number } | null;
  if (sourceUrl) {
    row = await db
      .prepare(
        `SELECT id FROM drafts
         WHERE status IN ('pending','approved','published')
           AND (content_hash = ? OR source_url = ?)
         LIMIT 1`,
      )
      .bind(fingerprint, sourceUrl)
      .first<{ id: number }>();
  } else {
    row = await db
      .prepare(
        `SELECT id FROM drafts
         WHERE content_hash = ?
           AND status IN ('pending','approved','published')
         LIMIT 1`,
      )
      .bind(fingerprint)
      .first<{ id: number }>();
  }
  return row ? row.id : null;
}

export async function findDuplicate(
  db: D1Database,
  rawText: string,
  sourceUrl: string | null = null,
): Promise<number | null> {
  const fingerprint = await contentFingerprint(rawText);
  return findDuplicateRow(db, fingerprint, sourceUrl);
}

export async function createDraft(
  db: D1Database,
  params: {
    authorId: number;
    category: string;
    title: string;
    rawText: string;
    formattedText: string;
    mediaFileId?: string | null;
    mediaType?: string | null;
    sourceId?: string | null;
    sourceName?: string | null;
    sourceUrl?: string | null;
    sourcePublishedAt?: string | null;
    eventData?: Record<string, unknown> | null;
  },
): Promise<number> {
  const fingerprint = await contentFingerprint(params.rawText);
  const duplicateId = await findDuplicateRow(
    db,
    fingerprint,
    params.sourceUrl ?? null,
  );
  if (duplicateId != null) {
    throw new DuplicateContentError(duplicateId);
  }

  const serializedEvent =
    params.eventData != null ? JSON.stringify(params.eventData) : null;

  const inserted = await db
    .prepare(
      `INSERT INTO drafts (
         author_id, category, title, raw_text, formatted_text, status,
         created_at, media_file_id, media_type, content_hash,
         source_id, source_name, source_url, source_published_at, event_data
       ) VALUES (?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?, ?, ?)
       RETURNING id`,
    )
    .bind(
      params.authorId,
      params.category,
      params.title,
      params.rawText,
      params.formattedText,
      nowUtc(),
      params.mediaFileId ?? null,
      params.mediaType ?? null,
      fingerprint,
      params.sourceId ?? null,
      params.sourceName ?? null,
      params.sourceUrl ?? null,
      params.sourcePublishedAt ?? null,
      serializedEvent,
    )
    .first<{ id: number }>();

  if (!inserted) throw new Error("Failed to insert draft.");
  return inserted.id;
}

export async function updateQualityAssessment(
  db: D1Database,
  draftId: number,
  assessment: Assessment,
): Promise<boolean> {
  const result = await db
    .prepare(
      `UPDATE drafts
       SET quality_score = ?, quality_status = ?, quality_report = ?, duplicate_of = ?
       WHERE id = ?`,
    )
    .bind(
      assessment.score,
      assessment.status,
      JSON.stringify(assessment),
      assessment.duplicate_of,
      draftId,
    )
    .run();
  return result.meta.changes === 1;
}

export async function updatePendingDraft(
  db: D1Database,
  params: {
    draftId: number;
    title: string;
    rawText: string;
    formattedText: string;
    mediaFileId?: string | null;
    mediaType?: string | null;
    eventData?: Record<string, unknown> | null;
  },
): Promise<boolean> {
  const fingerprint = await contentFingerprint(params.rawText);
  const duplicateId = await db
    .prepare(
      `SELECT id FROM drafts
       WHERE content_hash = ? AND id != ?
         AND status IN ('pending','approved','published')
       LIMIT 1`,
    )
    .bind(fingerprint, params.draftId)
    .first<{ id: number }>();
  if (duplicateId) {
    throw new DuplicateContentError(duplicateId.id);
  }

  const serializedEvent =
    params.eventData != null ? JSON.stringify(params.eventData) : null;

  const result = await db
    .prepare(
      `UPDATE drafts
       SET title = ?, raw_text = ?, formatted_text = ?,
           media_file_id = ?, media_type = ?, content_hash = ?, event_data = ?,
           quality_score = NULL, quality_status = NULL,
           quality_report = NULL, duplicate_of = NULL
       WHERE id = ? AND status = 'pending'`,
    )
    .bind(
      params.title,
      params.rawText,
      params.formattedText,
      params.mediaFileId ?? null,
      params.mediaType ?? null,
      fingerprint,
      serializedEvent,
      params.draftId,
    )
    .run();
  return result.meta.changes === 1;
}

export async function getDraft(
  db: D1Database,
  draftId: number,
): Promise<DecodedDraft | null> {
  const row = await db
    .prepare("SELECT * FROM drafts WHERE id = ?")
    .bind(draftId)
    .first<DraftRow>();
  return decodeDraft(row);
}

export async function approveDraft(
  db: D1Database,
  draftId: number,
  reviewerId: number,
): Promise<boolean> {
  const result = await db
    .prepare(
      `UPDATE drafts
       SET status = 'approved', reviewer_id = ?, reviewed_at = ?
       WHERE id = ? AND status = 'pending'`,
    )
    .bind(reviewerId, nowUtc(), draftId)
    .run();
  return result.meta.changes === 1;
}

export async function rejectDraft(
  db: D1Database,
  draftId: number,
  reviewerId: number,
): Promise<boolean> {
  const result = await db
    .prepare(
      `UPDATE drafts
       SET status = 'rejected', reviewer_id = ?, reviewed_at = ?
       WHERE id = ? AND status = 'pending'`,
    )
    .bind(reviewerId, nowUtc(), draftId)
    .run();
  return result.meta.changes === 1;
}

export async function markPublished(
  db: D1Database,
  draftId: number,
  channelMessageId: number,
): Promise<boolean> {
  const result = await db
    .prepare(
      `UPDATE drafts
       SET status = 'published', published_at = ?, channel_message_id = ?
       WHERE id = ? AND status = 'approved'`,
    )
    .bind(nowUtc(), channelMessageId, draftId)
    .run();
  return result.meta.changes === 1;
}

export async function getRecentDrafts(
  db: D1Database,
  limit = 10,
): Promise<DecodedDraft[]> {
  const rows = await db
    .prepare("SELECT * FROM drafts ORDER BY id DESC LIMIT ?")
    .bind(limit)
    .all<DraftRow>();
  return rows.results.map((row) => decodeDraft(row)!);
}

/** Previous drafts for near-duplicate checks (PreferedDraft shape for quality module). */
export async function getPreviousDraftsForQuality(
  db: D1Database,
  limit = 100,
): Promise<PreviousDraft[]> {
  const rows = await db
    .prepare(
      `SELECT id, status, title, raw_text FROM drafts
       WHERE status IN ('pending','approved','published')
       ORDER BY id DESC LIMIT ?`,
    )
    .bind(limit)
    .all<{ id: number; status: string; title: string; raw_text: string }>();
  return rows.results;
}

export async function searchEvents(
  db: D1Database,
  category: string | null = null,
  limit = 20,
): Promise<DecodedDraft[]> {
  let rows;
  if (category) {
    rows = await db
      .prepare(
        `SELECT * FROM drafts
         WHERE category = ? AND event_data IS NOT NULL
         ORDER BY id DESC LIMIT ?`,
      )
      .bind(category, limit)
      .all<DraftRow>();
  } else {
    rows = await db
      .prepare(
        `SELECT * FROM drafts
         WHERE event_data IS NOT NULL
         ORDER BY id DESC LIMIT ?`,
      )
      .bind(limit)
      .all<DraftRow>();
  }
  return rows.results.map((row) => decodeDraft(row)!);
}

export interface QualitySummary {
  total: number;
  average_score: number | null;
  good_count: number;
  review_count: number;
  weak_count: number;
}

export async function getQualitySummary(db: D1Database): Promise<QualitySummary> {
  const row = await db
    .prepare(
      `SELECT
         COUNT(*) AS total,
         ROUND(AVG(quality_score), 1) AS average_score,
         SUM(CASE WHEN quality_status = 'good' THEN 1 ELSE 0 END) AS good_count,
         SUM(CASE WHEN quality_status = 'review' THEN 1 ELSE 0 END) AS review_count,
         SUM(CASE WHEN quality_status = 'weak' THEN 1 ELSE 0 END) AS weak_count
       FROM drafts
       WHERE quality_score IS NOT NULL`,
    )
    .first<QualitySummary>();
  return (
    row || {
      total: 0,
      average_score: null,
      good_count: 0,
      review_count: 0,
      weak_count: 0,
    }
  );
}

// ------------------------------------------------------------
// Conversation state (replaces PTB's in-memory context.user_data)
// ------------------------------------------------------------

export interface UserState {
  content_state?: "awaiting_content" | "awaiting_category";
  draft_text?: string;
  draft_media_file_id?: string | null;
  draft_media_type?: string | null;
  editing_draft_id?: number;
}

export async function getState(
  db: D1Database,
  userId: number,
): Promise<UserState | null> {
  const row = await db
    .prepare("SELECT data FROM user_state WHERE user_id = ?")
    .bind(userId)
    .first<{ data: string }>();
  if (!row) return null;
  try {
    const parsed = JSON.parse(row.data);
    return parsed && typeof parsed === "object" ? (parsed as UserState) : null;
  } catch {
    return null;
  }
}

export async function setState(
  db: D1Database,
  userId: number,
  state: UserState,
): Promise<void> {
  await db
    .prepare(
      `INSERT INTO user_state (user_id, data, updated_at)
       VALUES (?, ?, ?)
       ON CONFLICT(user_id) DO UPDATE SET
         data = excluded.data,
         updated_at = excluded.updated_at`,
    )
    .bind(userId, JSON.stringify(state), nowUtc())
    .run();
}

export async function clearState(
  db: D1Database,
  userId: number,
): Promise<void> {
  await db
    .prepare("DELETE FROM user_state WHERE user_id = ?")
    .bind(userId)
    .run();
}

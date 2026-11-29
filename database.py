
"""
CS Society Bot
Database
Version: 1.0.0
"""

import sqlite3
import hashlib
import json
import re

from contextlib import contextmanager
from datetime import datetime, timezone

from config import BASE_DIR


DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "bot.db"


class DuplicateContentError(Exception):

    def __init__(self, existing_id: int):

        self.existing_id = existing_id

        super().__init__(
            f"Duplicate content. Existing ID: {existing_id}"
        )


def now_utc():

    return datetime.now(
        timezone.utc
    ).isoformat(timespec="seconds")


def content_fingerprint(raw_text: str):

    normalized = re.sub(
        r"\s+",
        " ",
        raw_text.casefold(),
    ).strip()

    return hashlib.sha256(
        normalized.encode("utf-8")
    ).hexdigest()


def encode_json(data):

    if data is None:
        return None

    return json.dumps(
        data,
        ensure_ascii=False,
    )


def decode_draft(row):

    if not row:
        return None

    result = dict(row)

    for field in (
        "event_data",
        "quality_report",
    ):

        value = result.get(field)

        try:

            result[field] = (
                json.loads(value)
                if value
                else {}
            )

        except (ValueError, TypeError):

            result[field] = {}

    return result


@contextmanager
def database_connection():

    DATA_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    conn = sqlite3.connect(
        DB_PATH,
        timeout=15,
    )

    conn.row_factory = sqlite3.Row

    try:

        yield conn

        conn.commit()

    except Exception:

        conn.rollback()
        raise

    finally:

        conn.close()


# =====================================================
# INITIALIZATION AND MIGRATION
# =====================================================

def init_db():

    with database_connection() as conn:

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS drafts (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                author_id INTEGER NOT NULL,

                category TEXT NOT NULL,

                title TEXT NOT NULL,

                raw_text TEXT NOT NULL,

                formatted_text TEXT NOT NULL,

                status TEXT NOT NULL DEFAULT 'pending',

                reviewer_id INTEGER,

                created_at TEXT NOT NULL,

                reviewed_at TEXT,

                published_at TEXT,

                channel_message_id INTEGER,

                media_file_id TEXT,

                media_type TEXT,

                content_hash TEXT,

                source_id TEXT,

                source_name TEXT,

                source_url TEXT,

                source_published_at TEXT,

                event_data TEXT,

                quality_score INTEGER,

                quality_status TEXT,

                quality_report TEXT,

                duplicate_of INTEGER

            )
            """
        )

        existing_columns = {

            row["name"]

            for row in conn.execute(
                "PRAGMA table_info(drafts)"
            ).fetchall()

        }

        migrations = {

            "media_file_id": "TEXT",

            "media_type": "TEXT",

            "content_hash": "TEXT",

            "source_id": "TEXT",

            "source_name": "TEXT",

            "source_url": "TEXT",

            "source_published_at": "TEXT",

            "event_data": "TEXT",

            "quality_score": "INTEGER",

            "quality_status": "TEXT",

            "quality_report": "TEXT",

            "duplicate_of": "INTEGER",

        }

        for column, data_type in migrations.items():

            if column not in existing_columns:

                conn.execute(
                    f"ALTER TABLE drafts ADD COLUMN "
                    f"{column} {data_type}"
                )

        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_drafts_status
            ON drafts(status)
            """
        )

        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_drafts_content_hash
            ON drafts(content_hash)
            """
        )

        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_drafts_quality
            ON drafts(quality_status)
            """
        )

        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_drafts_source_url
            ON drafts(source_url)
            """
        )

    print(
        "Database initialized successfully."
    )


# =====================================================
# DUPLICATE CHECK
# =====================================================

def find_duplicate(
    raw_text: str,
    source_url: str | None = None,
):

    fingerprint = content_fingerprint(
        raw_text
    )

    with database_connection() as conn:

        if source_url:

            row = conn.execute(
                """
                SELECT id
                FROM drafts

                WHERE
                    status IN (
                        'pending',
                        'approved',
                        'published'
                    )

                    AND (
                        content_hash = ?
                        OR source_url = ?
                    )

                LIMIT 1
                """,
                (
                    fingerprint,
                    source_url,
                ),
            ).fetchone()

        else:

            row = conn.execute(
                """
                SELECT id
                FROM drafts

                WHERE
                    content_hash = ?

                    AND status IN (
                        'pending',
                        'approved',
                        'published'
                    )

                LIMIT 1
                """,
                (fingerprint,),
            ).fetchone()

        return dict(row) if row else None


# =====================================================
# CREATE DRAFT
# =====================================================

def create_draft(
    author_id: int,
    category: str,
    title: str,
    raw_text: str,
    formatted_text: str,
    media_file_id: str | None = None,
    media_type: str | None = None,
    source_id: str | None = None,
    source_name: str | None = None,
    source_url: str | None = None,
    source_published_at: str | None = None,
    event_data: dict | None = None,
) -> int:

    fingerprint = content_fingerprint(
        raw_text
    )

    serialized_event = encode_json(
        event_data
    )

    with database_connection() as conn:

        if source_url:

            duplicate = conn.execute(
                """
                SELECT id
                FROM drafts

                WHERE
                    status IN (
                        'pending',
                        'approved',
                        'published'
                    )

                    AND (
                        content_hash = ?
                        OR source_url = ?
                    )

                LIMIT 1
                """,
                (
                    fingerprint,
                    source_url,
                ),
            ).fetchone()

        else:

            duplicate = conn.execute(
                """
                SELECT id
                FROM drafts

                WHERE
                    content_hash = ?

                    AND status IN (
                        'pending',
                        'approved',
                        'published'
                    )

                LIMIT 1
                """,
                (fingerprint,),
            ).fetchone()

        if duplicate:

            raise DuplicateContentError(
                duplicate["id"]
            )

        cursor = conn.execute(
            """
            INSERT INTO drafts (

                author_id,
                category,
                title,
                raw_text,
                formatted_text,
                status,
                created_at,
                media_file_id,
                media_type,
                content_hash,
                source_id,
                source_name,
                source_url,
                source_published_at,
                event_data

            )

            VALUES (
                ?, ?, ?, ?, ?, 'pending', ?,
                ?, ?, ?, ?, ?, ?, ?, ?
            )
            """,
            (
                author_id,
                category,
                title,
                raw_text,
                formatted_text,
                now_utc(),
                media_file_id,
                media_type,
                fingerprint,
                source_id,
                source_name,
                source_url,
                source_published_at,
                serialized_event,
            ),
        )

        return cursor.lastrowid


# =====================================================
# UPDATE QUALITY ASSESSMENT
# =====================================================

def update_quality_assessment(
    draft_id: int,
    assessment: dict,
) -> bool:

    serialized_report = encode_json(
        assessment
    )

    with database_connection() as conn:

        cursor = conn.execute(
            """
            UPDATE drafts

            SET

                quality_score = ?,

                quality_status = ?,

                quality_report = ?,

                duplicate_of = ?

            WHERE id = ?
            """,
            (
                assessment["score"],
                assessment["status"],
                serialized_report,
                assessment.get("duplicate_of"),
                draft_id,
            ),
        )

        return cursor.rowcount == 1


# =====================================================
# UPDATE PENDING DRAFT
# =====================================================

def update_pending_draft(
    draft_id: int,
    title: str,
    raw_text: str,
    formatted_text: str,
    media_file_id: str | None = None,
    media_type: str | None = None,
    event_data: dict | None = None,
) -> bool:

    fingerprint = content_fingerprint(
        raw_text
    )

    serialized_event = encode_json(
        event_data
    )

    with database_connection() as conn:

        duplicate = conn.execute(
            """
            SELECT id
            FROM drafts

            WHERE
                content_hash = ?
                AND id != ?

                AND status IN (
                    'pending',
                    'approved',
                    'published'
                )

            LIMIT 1
            """,
            (
                fingerprint,
                draft_id,
            ),
        ).fetchone()

        if duplicate:

            raise DuplicateContentError(
                duplicate["id"]
            )

        cursor = conn.execute(
            """
            UPDATE drafts

            SET

                title = ?,

                raw_text = ?,

                formatted_text = ?,

                media_file_id = ?,

                media_type = ?,

                content_hash = ?,

                event_data = ?,

                quality_score = NULL,

                quality_status = NULL,

                quality_report = NULL,

                duplicate_of = NULL

            WHERE

                id = ?

                AND status = 'pending'

            """,
            (
                title,
                raw_text,
                formatted_text,
                media_file_id,
                media_type,
                fingerprint,
                serialized_event,
                draft_id,
            ),
        )

        return cursor.rowcount == 1


# =====================================================
# GET DRAFT
# =====================================================

def get_draft(draft_id: int):

    with database_connection() as conn:

        row = conn.execute(
            """
            SELECT *
            FROM drafts
            WHERE id = ?
            """,
            (draft_id,),
        ).fetchone()

        return decode_draft(
            row
        )


# =====================================================
# APPROVE DRAFT
# =====================================================

def approve_draft(
    draft_id: int,
    reviewer_id: int,
) -> bool:

    with database_connection() as conn:

        cursor = conn.execute(
            """
            UPDATE drafts

            SET

                status = 'approved',

                reviewer_id = ?,

                reviewed_at = ?

            WHERE

                id = ?

                AND status = 'pending'

            """,
            (
                reviewer_id,
                now_utc(),
                draft_id,
            ),
        )

        return cursor.rowcount == 1


# =====================================================
# REJECT DRAFT
# =====================================================

def reject_draft(
    draft_id: int,
    reviewer_id: int,
) -> bool:

    with database_connection() as conn:

        cursor = conn.execute(
            """
            UPDATE drafts

            SET

                status = 'rejected',

                reviewer_id = ?,

                reviewed_at = ?

            WHERE

                id = ?

                AND status = 'pending'

            """,
            (
                reviewer_id,
                now_utc(),
                draft_id,
            ),
        )

        return cursor.rowcount == 1


# =====================================================
# MARK PUBLISHED
# =====================================================

def mark_published(
    draft_id: int,
    channel_message_id: int,
) -> bool:

    with database_connection() as conn:

        cursor = conn.execute(
            """
            UPDATE drafts

            SET

                status = 'published',

                published_at = ?,

                channel_message_id = ?

            WHERE

                id = ?

                AND status = 'approved'

            """,
            (
                now_utc(),
                channel_message_id,
                draft_id,
            ),
        )

        return cursor.rowcount == 1


# =====================================================
# RECENT DRAFTS
# =====================================================

def get_recent_drafts(
    limit: int = 10,
):

    with database_connection() as conn:

        rows = conn.execute(
            """
            SELECT *

            FROM drafts

            ORDER BY id DESC

            LIMIT ?
            """,
            (limit,),
        ).fetchall()

        return [
            decode_draft(row)
            for row in rows
        ]


# =====================================================
# EVENT SEARCH
# =====================================================

def search_events(
    category: str | None = None,
    limit: int = 20,
):

    with database_connection() as conn:

        if category:

            rows = conn.execute(
                """
                SELECT *

                FROM drafts

                WHERE
                    category = ?
                    AND event_data IS NOT NULL

                ORDER BY id DESC

                LIMIT ?
                """,
                (
                    category,
                    limit,
                ),
            ).fetchall()

        else:

            rows = conn.execute(
                """
                SELECT *

                FROM drafts

                WHERE event_data IS NOT NULL

                ORDER BY id DESC

                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        return [
            decode_draft(row)
            for row in rows
        ]


# =====================================================
# QUALITY SUMMARY
# =====================================================

def get_quality_summary():

    with database_connection() as conn:

        row = conn.execute(
            """
            SELECT

                COUNT(*) AS total,

                ROUND(AVG(quality_score), 1) AS average_score,

                SUM(
                    CASE
                        WHEN quality_status = 'good'
                        THEN 1 ELSE 0
                    END
                ) AS good_count,

                SUM(
                    CASE
                        WHEN quality_status = 'review'
                        THEN 1 ELSE 0
                    END
                ) AS review_count,

                SUM(
                    CASE
                        WHEN quality_status = 'weak'
                        THEN 1 ELSE 0
                    END
                ) AS weak_count

            FROM drafts

            WHERE quality_score IS NOT NULL
            """
        ).fetchone()

        return dict(row)

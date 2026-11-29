
"""
CS Society Bot
Database
Version: 0.6.0
"""

import sqlite3
import hashlib
import re

from pathlib import Path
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
# DATABASE INITIALIZATION AND MIGRATION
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

                source_published_at TEXT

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

        # Prevent the same active source article
        # from being registered twice.
        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_active_source_url
            ON drafts(source_url)
            WHERE
                source_url IS NOT NULL
                AND status IN (
                    'pending',
                    'approved',
                    'published'
                )
            """
        )

    print("Database initialized successfully.")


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
                (fingerprint, source_url),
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
) -> int:

    fingerprint = content_fingerprint(
        raw_text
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
                (fingerprint, source_url),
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
                source_published_at

            )
            VALUES (
                ?, ?, ?, ?, ?, 'pending', ?,
                ?, ?, ?, ?, ?, ?, ?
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
            ),
        )

        return cursor.lastrowid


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

        return dict(row) if row else None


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
) -> bool:

    fingerprint = content_fingerprint(
        raw_text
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
            (fingerprint, draft_id),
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
                content_hash = ?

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
                draft_id,
            ),
        )

        return cursor.rowcount == 1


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
# MARK AS PUBLISHED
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

def get_recent_drafts(limit: int = 10):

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
            dict(row)
            for row in rows
        ]


"""
CS Society Bot
Source Management
Version: 0.8.0
"""

import sqlite3
import hashlib
import ipaddress
import re

from datetime import datetime, timezone
from urllib.parse import urlsplit

from database import DB_PATH
from templates import CATEGORIES


# =====================================================
# DATABASE CONNECTION
# =====================================================

def get_connection():

    DB_PATH.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    conn = sqlite3.connect(
        DB_PATH,
        timeout=15,
    )

    conn.row_factory = sqlite3.Row

    return conn


def now_utc():

    return datetime.now(
        timezone.utc
    ).isoformat(timespec="seconds")


# =====================================================
# INITIALIZATION
# =====================================================

def init_source_manager(default_sources=None):

    with get_connection() as conn:

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS source_registry (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                source_key TEXT NOT NULL UNIQUE,

                name TEXT NOT NULL,

                url TEXT NOT NULL UNIQUE,

                source_type TEXT NOT NULL,

                category TEXT NOT NULL,

                language TEXT NOT NULL DEFAULT 'fa',

                enabled INTEGER NOT NULL DEFAULT 1,

                is_builtin INTEGER NOT NULL DEFAULT 0,

                created_at TEXT NOT NULL

            )
            """
        )

        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS
            idx_source_registry_enabled

            ON source_registry(enabled)
            """
        )

        # Register built-in sources without overwriting
        # existing administrator changes.
        for source in default_sources or []:

            if source.get("language") != "fa":
                continue

            conn.execute(
                """
                INSERT OR IGNORE INTO source_registry (

                    source_key,
                    name,
                    url,
                    source_type,
                    category,
                    language,
                    enabled,
                    is_builtin,
                    created_at

                )
                VALUES (?, ?, ?, ?, ?, 'fa', ?, 1, ?)
                """,
                (
                    source["id"],
                    source["name"],
                    source["url"],
                    source.get("source_type", "rss"),
                    source["category"],
                    int(source.get("enabled", True)),
                    now_utc(),
                )
            )

        conn.commit()


# =====================================================
# URL VALIDATION
# =====================================================

def validate_public_https_url(url: str):

    url = url.strip()

    if len(url) > 1000:
        raise ValueError("آدرس بیش از حد طولانی است.")

    try:

        parsed = urlsplit(url)

        if parsed.scheme.lower() != "https":
            raise ValueError(
                "فقط آدرس‌های HTTPS مجاز هستند."
            )

        if not parsed.hostname:
            raise ValueError("دامنه آدرس معتبر نیست.")

        if parsed.username or parsed.password:
            raise ValueError(
                "آدرس دارای اطلاعات ورود مجاز نیست."
            )

        if parsed.port not in (None, 443):
            raise ValueError(
                "فقط پورت استاندارد HTTPS مجاز است."
            )

        host = parsed.hostname.lower()

        if (
            host == "localhost"
            or host.endswith(".local")
            or "." not in host
        ):
            raise ValueError(
                "دامنه محلی یا نامعتبر مجاز نیست."
            )

        try:

            ip = ipaddress.ip_address(host)

            if not ip.is_global:
                raise ValueError(
                    "آدرس IP خصوصی مجاز نیست."
                )

        except ValueError as error:

            if str(error) == "آدرس IP خصوصی مجاز نیست.":
                raise

        return url

    except ValueError:
        raise

    except Exception as error:

        raise ValueError(
            "آدرس واردشده معتبر نیست."
        ) from error


# =====================================================
# ADD SOURCE
# =====================================================

def add_source(
    source_type: str,
    name: str,
    locator: str,
    category: str,
):

    source_type = source_type.lower().strip()

    name = name.strip()

    locator = locator.strip()

    category = category.strip().lower()

    if source_type not in ("rss", "telegram"):

        return False, "نوع منبع باید rss یا telegram باشد."

    if not name or len(name) > 80:

        return False, "نام منبع باید بین ۱ تا ۸۰ کاراکتر باشد."

    if category not in CATEGORIES:

        return False, (
            "دسته‌بندی نامعتبر است.\n"
            "دسته‌های مجاز: "
            + ", ".join(CATEGORIES.keys())
        )

    # Telegram public channel
    if source_type == "telegram":

        username = locator.lstrip("@").strip()

        if not re.fullmatch(
            r"[A-Za-z][A-Za-z0-9_]{4,31}",
            username,
        ):

            return False, "نام کاربری کانال تلگرام معتبر نیست."

        url = f"https://t.me/s/{username}"

    # RSS source
    else:

        try:

            url = validate_public_https_url(
                locator
            )

        except ValueError as error:

            return False, str(error)

    source_key = (
        "custom_"
        + hashlib.sha256(
            url.encode("utf-8")
        ).hexdigest()[:20]
    )

    try:

        with get_connection() as conn:

            cursor = conn.execute(
                """
                INSERT INTO source_registry (

                    source_key,
                    name,
                    url,
                    source_type,
                    category,
                    language,
                    enabled,
                    is_builtin,
                    created_at

                )
                VALUES (?, ?, ?, ?, ?, 'fa', 1, 0, ?)
                """,
                (
                    source_key,
                    name,
                    url,
                    source_type,
                    category,
                    now_utc(),
                )
            )

            conn.commit()

            return True, cursor.lastrowid

    except sqlite3.IntegrityError:

        return False, "این منبع قبلاً در سیستم ثبت شده است."


# =====================================================
# GET SOURCES
# =====================================================

def get_all_sources():

    with get_connection() as conn:

        rows = conn.execute(
            """
            SELECT
                id AS record_id,
                source_key,
                name,
                url,
                source_type,
                category,
                language,
                enabled,
                is_builtin,
                created_at

            FROM source_registry

            ORDER BY is_builtin DESC, id ASC
            """
        ).fetchall()

        return [
            dict(row)
            for row in rows
        ]


def get_enabled_sources():

    with get_connection() as conn:

        rows = conn.execute(
            """
            SELECT
                source_key AS id,
                name,
                url,
                source_type,
                category,
                language,
                enabled

            FROM source_registry

            WHERE
                enabled = 1
                AND language = 'fa'

            ORDER BY id ASC
            """
        ).fetchall()

        return [
            dict(row)
            for row in rows
        ]


def get_source(source_id: int):

    with get_connection() as conn:

        row = conn.execute(
            """
            SELECT *
            FROM source_registry
            WHERE id = ?
            """,
            (source_id,)
        ).fetchone()

        return dict(row) if row else None


# =====================================================
# ENABLE / DISABLE
# =====================================================

def set_source_enabled(
    source_id: int,
    enabled: bool,
) -> bool:

    with get_connection() as conn:

        cursor = conn.execute(
            """
            UPDATE source_registry

            SET enabled = ?

            WHERE id = ?
            """,
            (
                int(enabled),
                source_id,
            )
        )

        conn.commit()

        return cursor.rowcount == 1


# =====================================================
# DELETE CUSTOM SOURCE
# =====================================================

def delete_source(source_id: int) -> bool:

    with get_connection() as conn:

        cursor = conn.execute(
            """
            DELETE FROM source_registry

            WHERE
                id = ?
                AND is_builtin = 0
            """,
            (source_id,)
        )

        conn.commit()

        return cursor.rowcount == 1

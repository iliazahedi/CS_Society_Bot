"""File-based access control for CS Society Bot.

Normal users are authorized by numeric Telegram user ID in
`authorized_users.json`. Configured administrators remain authorized and
retain their existing administrative roles.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from config import ADMIN_IDS, BASE_DIR

logger = logging.getLogger(__name__)

ACCESS_FILE = BASE_DIR / "authorized_users.json"


def initialize_access_file() -> None:
    """Create an empty access list when it does not exist."""
    if ACCESS_FILE.exists():
        return

    default_data = {"authorized_users": []}
    try:
        ACCESS_FILE.write_text(
            json.dumps(default_data, ensure_ascii=False, indent=4) + "\n",
            encoding="utf-8",
        )
        logger.info("Access-control file created: %s", ACCESS_FILE.name)
    except OSError:
        logger.exception("Could not create the access-control file.")


def _read_entries() -> list[Any]:
    """Read access-list entries. Invalid files fail closed."""
    initialize_access_file()

    try:
        raw_data = ACCESS_FILE.read_text(encoding="utf-8-sig")
        data = json.loads(raw_data)
    except FileNotFoundError:
        logger.error("Access-control file is missing.")
        return []
    except (OSError, json.JSONDecodeError):
        logger.exception("Could not read/parse the access-control file.")
        return []

    if isinstance(data, dict):
        entries = data.get("authorized_users", [])
    elif isinstance(data, list):
        # Also accept a plain list of IDs for easier manual maintenance.
        entries = data
    else:
        logger.error("Invalid access-control file structure; access denied by default.")
        return []

    if not isinstance(entries, list):
        logger.error("'authorized_users' must be a list; access denied by default.")
        return []

    return entries


def get_authorized_user_ids() -> set[int]:
    """Return numeric Telegram user IDs from the JSON allowlist.

    Accepted entries:
      - 123456789
      - "123456789"
      - {"user_id": 123456789, "username": "name", "name": "Name"}

    Usernames are metadata only and are never used for authorization.
    """
    authorized_ids: set[int] = set()

    for entry in _read_entries():
        value: Any = None

        if isinstance(entry, dict):
            value = entry.get("user_id")
        else:
            value = entry

        if isinstance(value, bool):
            continue

        if isinstance(value, int):
            if value > 0:
                authorized_ids.add(value)
            continue

        if isinstance(value, str):
            normalized = value.strip()
            if normalized.isdigit() and int(normalized) > 0:
                authorized_ids.add(int(normalized))

    return authorized_ids


def is_authorized_user(user_id: int | None) -> bool:
    """Configured admins and explicitly allowlisted users can use the bot."""
    if user_id is None:
        return False

    # Preserve existing admin/owner access even if they are not duplicated
    # in the ordinary-user allowlist.
    if user_id in ADMIN_IDS:
        return True

    return user_id in get_authorized_user_ids()

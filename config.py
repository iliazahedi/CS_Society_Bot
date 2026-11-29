
import os
from pathlib import Path

from dotenv import load_dotenv


# Project directory
BASE_DIR = Path(__file__).resolve().parent

# Load environment variables
load_dotenv(BASE_DIR / ".env")


# Bot settings
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()

TEST_CHANNEL = os.getenv("TEST_CHANNEL", "").strip()

ADMIN_IDS_RAW = os.getenv("ADMIN_IDS", "").strip()

OWNER_ID_RAW = os.getenv("OWNER_ID", "").strip()


def parse_admin_ids(raw_value: str) -> set[int]:

    admin_ids = set()

    for item in raw_value.split(","):

        item = item.strip()

        if not item:
            continue

        if not item.isdigit():
            raise ValueError(
                "ADMIN_IDS must contain numeric Telegram IDs."
            )

        admin_ids.add(int(item))

    return admin_ids


ADMIN_IDS = parse_admin_ids(ADMIN_IDS_RAW)


# Main administrator
if OWNER_ID_RAW:

    if not OWNER_ID_RAW.isdigit():
        raise ValueError(
            "OWNER_ID must be a numeric Telegram ID."
        )

    OWNER_ID = int(OWNER_ID_RAW)

elif len(ADMIN_IDS) == 1:

    # Automatic fallback when there is only one admin
    OWNER_ID = next(iter(ADMIN_IDS))

else:

    OWNER_ID = None


def validate_config():

    if not BOT_TOKEN:
        raise RuntimeError(
            "BOT_TOKEN is missing from .env"
        )

    if ":" not in BOT_TOKEN:
        raise RuntimeError(
            "BOT_TOKEN format is invalid."
        )

    if ADMIN_IDS and OWNER_ID is None:

        raise RuntimeError(
            "Set OWNER_ID in .env to identify the main administrator."
        )

    if OWNER_ID is not None and OWNER_ID not in ADMIN_IDS:

        raise RuntimeError(
            "OWNER_ID must also exist in ADMIN_IDS."
        )


"""
CS Society Bot
Event Information Extractor
Version: 0.9.0

Extracts explicitly stated event details.
Never invents missing information.
"""

import re


# =====================================================
# LABEL NORMALIZATION
# =====================================================

def normalize_label(value: str) -> str:

    value = value.strip().casefold()

    value = value.replace("ي", "ی")
    value = value.replace("ك", "ک")
    value = value.replace("\u200c", "")

    value = re.sub(r"\s+", "", value)

    return value.strip("؛،,:：-— ")


# =====================================================
# FIELD LABELS
# =====================================================

FIELD_LABELS = {

    "date": [
        "تاریخ",
        "تاریخ برگزاری",
        "تاریخ شروع",
        "تاریخ اجرا",
        "روز برگزاری",
    ],

    "time": [
        "ساعت",
        "ساعت برگزاری",
        "زمان برگزاری",
    ],

    "deadline": [
        "مهلت ثبت نام",
        "آخرین مهلت ثبت نام",
        "مهلت نام نویسی",
        "مهلت ارسال آثار",
        "مهلت ارسال",
    ],

    "venue": [
        "محل برگزاری",
        "مکان برگزاری",
        "محل اجرا",
        "نشانی",
        "آدرس",
    ],

    "organizer": [
        "برگزارکننده",
        "برگزار کنندگان",
        "میزبان",
        "مجری",
    ],

    "audience": [
        "مخاطبان",
        "مخاطبین",
        "ویژه",
        "مناسب برای",
    ],

    "fee": [
        "هزینه",
        "هزینه شرکت",
        "هزینه ثبت نام",
        "شهریه",
        "مبلغ",
    ],

    "format": [
        "نحوه برگزاری",
        "شیوه برگزاری",
        "نوع برگزاری",
    ],

    "instructor": [
        "مدرس",
        "سخنران",
        "استاد",
    ],

    "registration_url": [
        "لینک ثبت نام",
        "آدرس ثبت نام",
        "پیوند ثبت نام",
    ],

    "contact": [
        "راه ارتباطی",
        "اطلاعات تماس",
        "پشتیبانی",
    ],

    "prize": [
        "جوایز",
        "جایزه",
        "مبلغ جایزه",
    ],

}


# Build lookup dictionary
LABEL_LOOKUP = {

    normalize_label(label): field

    for field, labels in FIELD_LABELS.items()

    for label in labels

}


# =====================================================
# DATE AND TIME PATTERNS
# =====================================================

DIGIT = r"[0-9۰-۹٠-٩]"

MONTH = (
    r"(?:فروردین|اردیبهشت|خرداد|تیر|مرداد|شهریور|"
    r"مهر|آبان|آذر|دی|بهمن|اسفند)"
)

DATE_PATTERN = re.compile(
    rf"{DIGIT}{{1,2}}\s+{MONTH}\s+{DIGIT}{{4}}"
    rf"|{DIGIT}{{4}}[/-]{DIGIT}{{1,2}}[/-]{DIGIT}{{1,2}}"
)

TIME_PATTERN = re.compile(
    rf"{DIGIT}{{1,2}}"
    rf"(?::[۰-۹0-9]{{2}})?"
    rf"\s*(?:صبح|بعدازظهر|عصر|شب)?"
)


# =====================================================
# EXTRACT LABELED VALUES
# =====================================================

def extract_labeled_values(text: str) -> dict:

    result = {}

    for line in text.splitlines():

        line = line.strip()

        if not line:
            continue

        # Remove common decorative prefixes.
        line = re.sub(
            r"^[📅🕒📍👤💰🎓📣📞🔗🏆✅▪️•\-\s]+",
            "",
            line,
        )

        # Support Persian and English colon characters.
        separator = None

        for char in ("：", ":"):

            if char in line:

                separator = char
                break

        if separator is None:
            continue

        label, value = line.split(
            separator,
            1,
        )

        normalized = normalize_label(
            label
        )

        field = LABEL_LOOKUP.get(
            normalized
        )

        if not field:
            continue

        value = value.strip()

        if value and field not in result:

            result[field] = value

    return result


# =====================================================
# INLINE EXTRACTION
# =====================================================

def extract_inline_date(text: str) -> str:

    match = DATE_PATTERN.search(text)

    return match.group(0) if match else ""


def extract_inline_time(text: str) -> str:

    match = re.search(
        rf"(?:ساعت|در ساعت)\s*({TIME_PATTERN.pattern})",
        text,
    )

    return match.group(1).strip() if match else ""


# =====================================================
# FORMAT DETECTION
# =====================================================

def detect_format(text: str) -> str:

    normalized = text.casefold()

    if "حضوری و آنلاین" in normalized:
        return "حضوری و آنلاین"

    if "حضوری" in normalized:
        return "حضوری"

    if any(
        item in normalized
        for item in ("آنلاین", "مجازی", "برخط")
    ):

        return "آنلاین / مجازی"

    return ""


# =====================================================
# EXTRACT LINKS
# =====================================================

def extract_links(text: str) -> list[str]:

    links = re.findall(
        r"https?://[^\s<>\"'،؛]+",
        text,
        flags=re.IGNORECASE,
    )

    cleaned = []

    for link in links:

        link = link.rstrip(
            ".,؛،؟!)]}"
        )

        if link not in cleaned:

            cleaned.append(link)

    return cleaned[:10]


# =====================================================
# MAIN EVENT EXTRACTION
# =====================================================

def extract_event_details(
    raw_text: str,
) -> dict:

    result = extract_labeled_values(
        raw_text
    )

    # Search for date when no labeled date exists.
    if not result.get("date"):

        result["date"] = extract_inline_date(
            raw_text
        )

    # Search for time when no labeled time exists.
    if not result.get("time"):

        result["time"] = extract_inline_time(
            raw_text
        )

    # Detect online / in-person format.
    if not result.get("format"):

        result["format"] = detect_format(
            raw_text
        )

    # Extract registration URL only from an
    # explicitly labeled registration line.
    if not result.get("registration_url"):

        for line in raw_text.splitlines():

            normalized = normalize_label(
                line.split(":", 1)[0]
                if ":" in line
                else ""
            )

            if normalized in {
                "ثبتنام",
                "لینکثبتنام",
                "آدرسثبتنام",
            }:

                links = extract_links(line)

                if links:

                    result["registration_url"] = links[0]

                    break

    # Keep non-registration links separate.
    result["other_links"] = extract_links(
        raw_text
    )

    return result


# =====================================================
# DISPLAY FORMAT
# =====================================================

def format_event_details(
    details: dict,
) -> list[str]:

    fields = [

        ("date", "📅 تاریخ برگزاری"),

        ("time", "🕒 ساعت"),

        ("deadline", "⏳ مهلت ثبت‌نام"),

        ("venue", "📍 محل برگزاری"),

        ("format", "🌐 نحوه برگزاری"),

        ("organizer", "🏛 برگزارکننده"),

        ("instructor", "👨‍🏫 مدرس / سخنران"),

        ("audience", "👥 مخاطبان"),

        ("fee", "💰 هزینه شرکت"),

        ("prize", "🏆 جوایز"),

        ("registration_url", "🔗 ثبت‌نام"),

        ("contact", "📞 اطلاعات تماس"),

    ]

    lines = []

    for key, label in fields:

        value = details.get(key)

        if value:

            lines.append(
                f"{label}: {value}"
            )

    return lines

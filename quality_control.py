
"""
CS Society Bot
Content Quality Control
Version: 1.0.0
"""

import re

from difflib import SequenceMatcher
from urllib.parse import urlsplit
from datetime import datetime, timezone


# =====================================================
# 1. KEYWORDS
# =====================================================

COMPUTER_KEYWORDS = [

    "کامپیوتر",
    "رایانه",
    "علوم کامپیوتر",
    "مهندسی کامپیوتر",
    "مهندسی نرم افزار",
    "برنامه نویسی",
    "برنامه‌نویسی",
    "هوش مصنوعی",
    "یادگیری ماشین",
    "یادگیری عمیق",
    "امنیت سایبری",
    "امنیت شبکه",
    "الگوریتم",
    "علم داده",
    "داده کاوی",
    "پردازش تصویر",
    "پردازش زبان",
    "رباتیک",
    "شبکه کامپیوتری",
    "نرم افزار",
    "سخت افزار",
    "فناوری اطلاعات",
    "اینترنت اشیا",
    "پایگاه داده",
    "سیستم عامل",
    "توسعه وب",
    "مسابقه برنامه نویسی",
    "هکاتون",
    "پایتون",
    "سی پلاس پلاس",
    "انجمن علمی کامپیوتر",
    "انجمن علمی علوم کامپیوتر",
    "python",
    "programming",
    "computer science",
    "artificial intelligence",
    "machine learning",
    "cybersecurity",
    "software",
    "database",
    "algorithm",
    "icpc",
    "hackathon",
    "data science",
    "robotics",
    "github",
    "linux",
    "javascript",
    "react",
    "java",
    "ctf",

]


# =====================================================
# 2. TEXT NORMALIZATION
# =====================================================

def normalize_text(text: str) -> str:

    text = str(text or "").casefold()

    text = text.replace("ي", "ی")
    text = text.replace("ك", "ک")
    text = text.replace("\u200c", " ")

    text = re.sub(
        r"[\u064B-\u065F\u0670]",
        "",
        text,
    )

    text = re.sub(
        r"[^\w\s]",
        " ",
        text,
    )

    text = re.sub(
        r"\s+",
        " ",
        text,
    )

    return text.strip()


# =====================================================
# 3. LANGUAGE CHECK
# =====================================================

PERSIAN_PATTERN = re.compile(
    r"[\u0600-\u06FF\uFB50-\uFDFF\uFE70-\uFEFF]"
)


def is_persian_content(text: str) -> bool:

    if not text:
        return False

    persian_characters = PERSIAN_PATTERN.findall(
        text
    )

    return len(persian_characters) >= 5


# =====================================================
# 4. TOPIC RELEVANCE
# =====================================================

def calculate_relevance(text: str):

    normalized = normalize_text(text)

    matched_keywords = []

    for keyword in COMPUTER_KEYWORDS:

        normalized_keyword = normalize_text(
            keyword
        )

        if (
            normalized_keyword
            and normalized_keyword in normalized
        ):

            matched_keywords.append(
                keyword
            )

    count = len(
        matched_keywords
    )

    if count >= 3:
        score = 25

    elif count == 2:
        score = 20

    elif count == 1:
        score = 15

    else:
        score = 0

    return score, matched_keywords


# =====================================================
# 5. SOURCE VALIDATION
# =====================================================

def validate_source_url(source_url: str):

    if not source_url:
        return False

    try:

        parsed = urlsplit(
            source_url.strip()
        )

        if parsed.scheme.lower() != "https":
            return False

        if not parsed.hostname:
            return False

        if parsed.username or parsed.password:
            return False

        if parsed.port not in (None, 443):
            return False

        if any(
            character.isspace()
            for character in source_url
        ):
            return False

        return True

    except (ValueError, AttributeError):

        return False


# =====================================================
# 6. DATE FRESHNESS
# =====================================================

def calculate_freshness(
    published_at: str,
):

    if not published_at:

        return 4, "تاریخ انتشار مشخص نیست."

    try:

        value = datetime.fromisoformat(
            published_at.replace(
                "Z",
                "+00:00",
            )
        )

        if value.tzinfo is None:

            value = value.replace(
                tzinfo=timezone.utc
            )

        now = datetime.now(
            timezone.utc
        )

        age_days = (
            now - value.astimezone(timezone.utc)
        ).total_seconds() / 86400

        if age_days < -1:

            return 3, "تاریخ انتشار در آینده ثبت شده است."

        if age_days <= 7:
            return 10, None

        if age_days <= 30:
            return 7, "خبر بیش از یک هفته قدمت دارد."

        if age_days <= 45:
            return 4, "خبر نسبتاً قدیمی است."

        return 0, "خبر قدیمی است و باید بررسی شود."

    except (ValueError, TypeError, OverflowError):

        return 4, "تاریخ انتشار قابل تشخیص نیست."


# =====================================================
# 7. TITLE QUALITY
# =====================================================

def calculate_title_quality(title: str):

    title = str(title or "").strip()

    length = len(title)

    if 15 <= length <= 120:
        return 10, None

    if 8 <= length < 15:
        return 6, "عنوان کوتاه است."

    if 120 < length <= 180:
        return 6, "عنوان طولانی است."

    return 2, "عنوان نیاز به بازنویسی دارد."


# =====================================================
# 8. BODY QUALITY
# =====================================================

def calculate_body_quality(raw_text: str):

    lines = raw_text.splitlines()

    title = lines[0] if lines else ""

    body = "\n".join(
        lines[1:]
    ).strip()

    meaningful_length = len(
        re.sub(
            r"https?://\S+",
            "",
            body,
        ).strip()
    )

    if meaningful_length >= 250:
        return 10, None

    if meaningful_length >= 100:
        return 8, None

    if meaningful_length >= 50:
        return 5, "توضیحات کوتاه است."

    return 2, "توضیحات کافی برای ارزیابی وجود ندارد."


# =====================================================
# 9. EVENT COMPLETENESS
# =====================================================

def calculate_event_completeness(
    category: str,
    event_data: dict | None,
):

    event_categories = {
        "event",
        "competition",
        "workshop",
        "opportunity",
    }

    if category not in event_categories:

        return 10, []

    details = event_data or {}

    required_fields = {

        "date": "تاریخ برگزاری",

        "organizer": "برگزارکننده",

        "registration_url": "لینک ثبت‌نام",

        "venue": "محل برگزاری",

        "deadline": "مهلت ثبت‌نام",

    }

    completed = 0
    missing = []

    for key, label in required_fields.items():

        value = details.get(key)

        if value and str(value).strip():

            completed += 1

        else:

            missing.append(label)

    score = completed * 2

    return score, missing


# =====================================================
# 10. SIMILARITY
# =====================================================

def token_similarity(
    text_a: str,
    text_b: str,
) -> float:

    words_a = set(
        normalize_text(text_a).split()
    )

    words_b = set(
        normalize_text(text_b).split()
    )

    if not words_a or not words_b:
        return 0.0

    union = words_a | words_b
    intersection = words_a & words_b

    return len(intersection) / len(union)


def find_near_duplicate(
    title: str,
    raw_text: str,
    previous_drafts: list[dict],
    exclude_id: int | None = None,
):

    best_match = None
    best_score = 0.0

    new_title = normalize_text(
        title
    )

    new_text = normalize_text(
        raw_text
    )

    for draft in previous_drafts:

        if exclude_id is not None and draft["id"] == exclude_id:
            continue

        if draft.get("status") not in (
            "pending",
            "approved",
            "published",
        ):
            continue

        old_title = normalize_text(
            draft.get("title", "")
        )

        old_text = normalize_text(
            draft.get("raw_text", "")
        )

        title_score = SequenceMatcher(
            None,
            new_title,
            old_title,
        ).ratio()

        body_score = token_similarity(
            new_text,
            old_text,
        )

        total_score = (
            title_score * 0.55
            + body_score * 0.45
        )

        possible_duplicate = (

            (
                title_score >= 0.92
                and body_score >= 0.20
            )

            or total_score >= 0.86

        )

        if (
            possible_duplicate
            and total_score > best_score
        ):

            best_score = total_score

            best_match = {

                "draft_id": draft["id"],

                "similarity": round(
                    total_score * 100,
                    1,
                ),

            }

    return best_match


# =====================================================
# 11. MAIN QUALITY ASSESSMENT
# =====================================================

def assess_quality(
    title: str,
    raw_text: str,
    category: str,
    source_url: str = "",
    published_at: str = "",
    event_data: dict | None = None,
    previous_drafts: list[dict] | None = None,
    exclude_id: int | None = None,
):

    warnings = []

    checks = {}

    score = 0

    # Persian language
    language_ok = is_persian_content(
        raw_text
    )

    checks["persian"] = language_ok

    if language_ok:
        score += 20
    else:
        warnings.append(
            "متن فارسی کافی ندارد."
        )

    # Topic relevance
    relevance_score, matched = calculate_relevance(
        f"{title} {raw_text}"
    )

    score += relevance_score

    checks["relevance_score"] = relevance_score
    checks["matched_keywords"] = matched

    if relevance_score == 0:

        warnings.append(
            "ارتباط محتوا با علوم کامپیوتر مشخص نیست."
        )

    # Title
    title_score, title_warning = calculate_title_quality(
        title
    )

    score += title_score

    checks["title_score"] = title_score

    if title_warning:
        warnings.append(title_warning)

    # Body
    body_score, body_warning = calculate_body_quality(
        raw_text
    )

    score += body_score

    checks["body_score"] = body_score

    if body_warning:
        warnings.append(body_warning)

    # Source
    source_ok = validate_source_url(
        source_url
    )

    checks["source_available"] = source_ok

    if source_ok:

        score += 15

    else:

        warnings.append(
            "لینک منبع معتبر از نظر ساختار HTTPS ثبت نشده است."
        )

    # Freshness
    freshness_score, freshness_warning = calculate_freshness(
        published_at
    )

    score += freshness_score

    checks["freshness_score"] = freshness_score

    if freshness_warning:
        warnings.append(freshness_warning)

    # Event completeness
    event_score, missing_event_fields = calculate_event_completeness(
        category,
        event_data,
    )

    score += event_score

    checks["event_score"] = event_score

    checks["missing_event_fields"] = (
        missing_event_fields
    )

    if missing_event_fields:

        warnings.append(
            "اطلاعات رویداد ناقص است: "
            + "، ".join(missing_event_fields)
        )

    # Similarity detection
    similar = find_near_duplicate(

        title,

        raw_text,

        previous_drafts or [],

        exclude_id=exclude_id,

    )

    checks["possible_duplicate"] = similar

    if similar:

        warnings.append(
            "احتمال محتوای مشابه با پیش‌نویس شماره "
            f"{similar['draft_id']} وجود دارد "
            f"({similar['similarity']}٪ شباهت متنی)."
        )

    # Quality status
    score = min(
        100,
        max(0, score),
    )

    if score >= 80:

        status = "good"
        status_label = "کیفیت خوب"

    elif score >= 60:

        status = "review"
        status_label = "نیازمند بررسی"

    else:

        status = "weak"
        status_label = "نیازمند اصلاح"

    return {

        "score": score,

        "status": status,

        "status_label": status_label,

        "warnings": warnings,

        "checks": checks,

        "duplicate_of": (
            similar["draft_id"]
            if similar
            else None
        ),

    }


# =====================================================
# 12. FORMAT ADMIN REPORT
# =====================================================

def format_quality_report(
    assessment: dict,
) -> str:

    score = assessment["score"]

    status = assessment["status_label"]

    warnings = assessment["warnings"]

    result = [

        "🧪 ارزیابی کیفیت محتوا",

        "",

        f"امتیاز: {score}/100",

        f"وضعیت: {status}",

        "",

    ]

    if warnings:

        result.append(
            "⚠️ موارد قابل بررسی:"
        )

        for warning in warnings[:6]:

            result.append(
                f"• {warning}"
            )

    else:

        result.append(
            "✅ مشکل مهمی در بررسی اولیه مشاهده نشد."
        )

    result.append("")

    result.append(
        "این امتیاز جایگزین بررسی انسانی و راستی‌آزمایی خبر نیست."
    )

    return "\n".join(result)


"""
CS Society Bot
Content Templates
Version: 0.9.0
"""

from event_parser import (
    extract_event_details,
    format_event_details,
)


MAX_CONTENT_LENGTH = 2800

EVENT_CATEGORIES = {
    "event",
    "competition",
    "workshop",
    "opportunity",
}


CATEGORIES = {

    "news": {
        "name": "اخبار فناوری",
        "emoji": "📰",
        "tag": "#اخبار",
    },

    "event": {
        "name": "رویدادهای دانشگاهی",
        "emoji": "🎓",
        "tag": "#رویداد",
    },

    "competition": {
        "name": "مسابقات علمی",
        "emoji": "🏆",
        "tag": "#مسابقات",
    },

    "workshop": {
        "name": "کارگاه و دوره آموزشی",
        "emoji": "💻",
        "tag": "#کارگاه",
    },

    "opportunity": {
        "name": "فراخوان و فرصت علمی",
        "emoji": "📣",
        "tag": "#فراخوان",
    },

    "announcement": {
        "name": "اطلاعیه انجمن",
        "emoji": "📌",
        "tag": "#اطلاعیه",
    },

}


def parse_content(raw_text: str):

    raw_text = raw_text.strip()

    if not raw_text:
        raise ValueError(
            "متن محتوا خالی است."
        )

    if len(raw_text) > MAX_CONTENT_LENGTH:

        raise ValueError(
            f"حداکثر طول متن {MAX_CONTENT_LENGTH} کاراکتر است."
        )

    lines = raw_text.splitlines()

    title = lines[0].strip()[:160]

    body = "\n".join(
        lines[1:]
    ).strip()

    return title, body


def format_content(
    category: str,
    raw_text: str,
    has_media: bool = False,
):

    if category not in CATEGORIES:

        raise ValueError(
            "دسته‌بندی معتبر نیست."
        )

    title, body = parse_content(
        raw_text
    )

    category_info = CATEGORIES[category]

    parts = [

        f"{category_info['emoji']} {category_info['name']}",

        "",

        f"📍 عنوان: {title}",

    ]

    # Event-specific information.
    if category in EVENT_CATEGORIES:

        details = extract_event_details(
            raw_text
        )

        detail_lines = format_event_details(
            details
        )

        if detail_lines:

            parts.extend([

                "",

                "📋 اطلاعات رویداد:",

                *detail_lines,

            ])

    if body:

        parts.extend([

            "",

            "📝 توضیحات تکمیلی:",

            body,

        ])

    parts.extend([

        "",

        category_info["tag"],

        "#انجمن_علمی_کامپیوتر",

    ])

    formatted_text = "\n".join(parts)

    if has_media and len(formatted_text) > 1024:

        raise ValueError(
            "متن پست تصویری باید حداکثر ۱۰۲۴ کاراکتر باشد. "
            "متن را کوتاه‌تر کن یا پست را بدون تصویر ارسال کن."
        )

    if len(formatted_text) > 3900:

        raise ValueError(
            "متن نهایی بیش از حد مجاز است."
        )

    return title, formatted_text


def get_category_keyboard_data():

    return [

        ("news", "📰 اخبار"),

        ("event", "🎓 رویداد"),

        ("competition", "🏆 مسابقات"),

        ("workshop", "💻 کارگاه"),

        ("opportunity", "📣 فراخوان"),

        ("announcement", "📌 اطلاعیه"),

    ]

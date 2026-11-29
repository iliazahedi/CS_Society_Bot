
"""
CS Society Bot
Multi-Source Persian Collector
Version: 0.7.0

Supported source types:
- RSS
- Atom
- Public Telegram channels

Rules:
- Persian language only
- Computer science relevance only
- Preserve original source links
"""

import asyncio
import calendar
import logging
import re

from html import unescape
from html.parser import HTMLParser

from datetime import (
    datetime,
    timedelta,
    timezone,
)

from urllib.request import Request, urlopen
from urllib.parse import (
    urlsplit,
    urlunsplit,
    parse_qsl,
    urlencode,
)

import feedparser

from sources import (
    RSS_SOURCES,
    MAX_ITEMS_TO_SCAN_PER_SOURCE,
    MAX_TELEGRAM_POSTS_TO_SCAN_PER_SOURCE,
    MAX_ARTICLE_AGE_DAYS,
)


logger = logging.getLogger(__name__)

MAX_RESPONSE_SIZE = 5 * 1024 * 1024
REQUEST_TIMEOUT = 25


# =====================================================
# 1. LANGUAGE DETECTION
# =====================================================

PERSIAN_PATTERN = re.compile(
    r"[\u0600-\u06FF\uFB50-\uFDFF\uFE70-\uFEFF]"
)


def is_persian(text: str) -> bool:

    if not text:
        return False

    characters = PERSIAN_PATTERN.findall(
        text
    )

    return len(characters) >= 5


# =====================================================
# 2. COMPUTER SCIENCE RELEVANCE
# =====================================================

COMPUTER_KEYWORDS = [

    # Persian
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
    "امنیت اطلاعات",
    "امنیت شبکه",
    "الگوریتم",
    "داده کاوی",
    "داده‌کاوی",
    "علم داده",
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
    "مسابقات برنامه‌نویسی",
    "هکاتون",
    "پایتون",
    "سی پلاس پلاس",
    "سی‌پلاس‌پلاس",
    "انجمن علمی کامپیوتر",
    "انجمن علمی علوم کامپیوتر",

    # English technical terms inside Persian posts
    "python",
    "programming",
    "computer science",
    "artificial intelligence",
    "machine learning",
    "deep learning",
    "cybersecurity",
    "cyber security",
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
    "c++",
    "iot",
    "ctf",

]


def normalize_search_text(text: str) -> str:

    text = text.casefold()

    text = text.replace("ي", "ی")
    text = text.replace("ك", "ک")

    text = text.replace("\u200c", " ")

    text = re.sub(
        r"\s+",
        " ",
        text,
    )

    return text.strip()


def is_computer_relevant(text: str) -> bool:

    normalized = normalize_search_text(
        text
    )

    return any(
        normalize_search_text(keyword) in normalized
        for keyword in COMPUTER_KEYWORDS
    )


# =====================================================
# 3. HTML CLEANER
# =====================================================

class HTMLTextExtractor(HTMLParser):

    def __init__(self):

        super().__init__()

        self.parts = []

    def handle_data(self, data):

        self.parts.append(data)

    def get_text(self):

        return " ".join(
            self.parts
        )


def clean_html(value: str) -> str:

    if not value:
        return ""

    parser = HTMLTextExtractor()

    try:

        parser.feed(value)

        text = parser.get_text()

    except Exception:

        text = value

    text = unescape(text)

    text = re.sub(
        r"\s+",
        " ",
        text,
    )

    return text.strip()


# =====================================================
# 4. URL NORMALIZATION
# =====================================================

def normalize_url(url: str) -> str:

    if not url:
        return ""

    parts = urlsplit(
        url.strip()
    )

    ignored_parameters = {
        "fbclid",
        "gclid",
        "ref",
    }

    query = [

        (key, value)

        for key, value in parse_qsl(parts.query)

        if not key.lower().startswith("utm_")
        and key.lower() not in ignored_parameters

    ]

    return urlunsplit((

        parts.scheme.lower(),

        parts.netloc.lower(),

        parts.path,

        urlencode(query),

        "",

    ))


# =====================================================
# 5. DATE HANDLING
# =====================================================

def extract_published_date(entry):

    parsed_date = (

        entry.get("published_parsed")

        or entry.get("updated_parsed")

    )

    if parsed_date is None:
        return ""

    try:

        timestamp = calendar.timegm(
            parsed_date
        )

        date = datetime.fromtimestamp(
            timestamp,
            tz=timezone.utc,
        )

        return date.isoformat(
            timespec="seconds"
        )

    except (
        ValueError,
        OverflowError,
        TypeError,
    ):

        return ""


def normalize_datetime(value: str) -> str:

    if not value:
        return ""

    try:

        date = datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )

        if date.tzinfo is None:

            date = date.replace(
                tzinfo=timezone.utc
            )

        return date.astimezone(
            timezone.utc
        ).isoformat(
            timespec="seconds"
        )

    except ValueError:

        return ""


def get_timestamp(value: str) -> float:

    normalized = normalize_datetime(
        value
    )

    if not normalized:
        return 0.0

    return datetime.fromisoformat(
        normalized
    ).timestamp()


def is_recent(published_at: str) -> bool:

    timestamp = get_timestamp(
        published_at
    )

    if not timestamp:
        return True

    cutoff = datetime.now(
        timezone.utc
    ) - timedelta(
        days=MAX_ARTICLE_AGE_DAYS
    )

    article_date = datetime.fromtimestamp(
        timestamp,
        tz=timezone.utc,
    )

    return article_date >= cutoff


# =====================================================
# 6. HTTP FETCH
# =====================================================

def download_page(url: str) -> bytes:

    request = Request(

        url,

        headers={

            "User-Agent": (
                "Mozilla/5.0 "
                "(compatible; CSSocietyBot/0.7)"
            ),

            "Accept-Language": "fa-IR,fa;q=0.9",

        },

    )

    with urlopen(
        request,
        timeout=REQUEST_TIMEOUT,
    ) as response:

        payload = response.read(
            MAX_RESPONSE_SIZE + 1
        )

    if len(payload) > MAX_RESPONSE_SIZE:

        raise ValueError(
            "Response exceeds maximum permitted size."
        )

    return payload


# =====================================================
# 7. RSS / ATOM COLLECTOR
# =====================================================

def fetch_rss_sync(source: dict) -> list[dict]:

    if source.get("language") != "fa":

        raise ValueError(
            "Only Persian sources are allowed."
        )

    payload = download_page(
        source["url"]
    )

    parsed_feed = feedparser.parse(
        payload
    )

    if parsed_feed.bozo and not parsed_feed.entries:

        raise ValueError(
            "Invalid RSS or Atom response."
        )

    articles = []

    for entry in parsed_feed.entries:

        title = clean_html(
            entry.get("title", "")
        )

        link = normalize_url(
            entry.get("link", "")
        )

        if not title or not link:
            continue

        # Persian headline required.
        if not is_persian(title):
            continue

        summary_raw = entry.get(
            "summary",
            "",
        )

        if (
            not summary_raw
            and entry.get("content")
        ):

            summary_raw = entry["content"][0].get(
                "value",
                "",
            )

        summary = clean_html(
            summary_raw
        )

        if not is_persian(summary):

            summary = (
                "خلاصه فارسی در فید موجود نیست. "
                "برای مطالعه جزئیات به منبع اصلی مراجعه کنید."
            )

        if not is_computer_relevant(
            f"{title} {summary}"
        ):

            continue

        published_at = extract_published_date(
            entry
        )

        if not is_recent(published_at):
            continue

        articles.append({

            "source_id": source["id"],

            "source_name": source["name"],

            "source_url": link,

            "guid": str(
                entry.get("id")
                or entry.get("guid")
                or link
            ),

            "title": title[:250],

            "summary": summary[:1500],

            "published_at": published_at,

            "default_category": source["category"],

        })

    articles.sort(

        key=lambda item: get_timestamp(
            item["published_at"]
        ),

        reverse=True,

    )

    return articles[
        :MAX_ITEMS_TO_SCAN_PER_SOURCE
    ]


# =====================================================
# 8. TELEGRAM PUBLIC PAGE PARSER
# =====================================================

class TelegramPageParser(HTMLParser):

    VOID_TAGS = {

        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",

    }

    def __init__(self):

        super().__init__(
            convert_charrefs=True
        )

        self.posts = []

        self.current = None

        self.message_depth = 0

        self.text_depth = 0

    def finish_current(self):

        if self.current:

            self.posts.append(
                self.current
            )

        self.current = None

        self.message_depth = 0

        self.text_depth = 0

    def handle_starttag(
        self,
        tag,
        attrs,
    ):

        attrs = dict(attrs)

        classes = set(
            attrs.get("class", "").split()
        )

        # Start of a Telegram message.
        if (

            self.current is None

            and tag == "div"

            and "tgme_widget_message" in classes

            and attrs.get("data-post")

        ):

            self.current = {

                "post_ref": attrs["data-post"],

                "text_parts": [],

                "links": [],

                "published_at": "",

                "permalink": "",

            }

            self.message_depth = 1

            return

        if self.current is None:
            return

        if tag not in self.VOID_TAGS:

            self.message_depth += 1

        # Message text container.
        if "tgme_widget_message_text" in classes:

            self.text_depth = 1

        elif (
            self.text_depth > 0
            and tag not in self.VOID_TAGS
        ):

            self.text_depth += 1

        # Preserve some paragraph breaks.
        if (
            self.text_depth > 0
            and tag in {"br", "p"}
        ):

            self.current["text_parts"].append(
                "\n"
            )

        # Message date.
        if tag == "time":

            self.current["published_at"] = (
                attrs.get("datetime", "")
            )

        # Telegram message permalink.
        if "tgme_widget_message_date" in classes:

            self.current["permalink"] = (
                attrs.get("href", "")
            )

        # External links inside message text.
        if (
            self.text_depth > 0
            and tag == "a"
            and attrs.get("href")
        ):

            self.current["links"].append(
                attrs["href"]
            )

    def handle_endtag(self, tag):

        if self.current is None:
            return

        if self.text_depth > 0:

            self.text_depth -= 1

        if tag not in self.VOID_TAGS:

            self.message_depth -= 1

        if self.message_depth <= 0:

            self.finish_current()

    def handle_data(self, data):

        if (
            self.current is not None
            and self.text_depth > 0
        ):

            self.current["text_parts"].append(
                data
            )

    def close(self):

        super().close()

        if self.current:

            self.finish_current()


# =====================================================
# 9. TELEGRAM MESSAGE CLEANER
# =====================================================

def clean_telegram_message(parts: list[str]) -> str:

    raw_text = "".join(parts)

    raw_text = unescape(
        raw_text
    )

    lines = raw_text.splitlines()

    cleaned_lines = []

    for line in lines:

        line = re.sub(
            r"[ \t]+",
            " ",
            line,
        ).strip()

        if line:

            cleaned_lines.append(
                line
            )

    return "\n".join(
        cleaned_lines
    ).strip()


# =====================================================
# 10. TELEGRAM CHANNEL COLLECTOR
# =====================================================

def fetch_telegram_sync(source: dict) -> list[dict]:

    if source.get("language") != "fa":

        raise ValueError(
            "Only Persian-language channels are allowed."
        )

    payload = download_page(
        source["url"]
    )

    encoding = "utf-8"

    html = payload.decode(
        encoding,
        errors="replace",
    )

    parser = TelegramPageParser()

    parser.feed(html)

    parser.close()

    if not parser.posts:

        raise ValueError(
            "No Telegram posts found. "
            "The public page layout may have changed."
        )

    articles = []

    for post in parser.posts:

        text = clean_telegram_message(
            post["text_parts"]
        )

        if not text:
            continue

        # The post itself must be Persian.
        if not is_persian(text):

            logger.info(
                "Skipped non-Persian Telegram post: %s",
                source["username"],
            )

            continue

        # University posts must be related to
        # computer science and technology.
        if not is_computer_relevant(text):

            continue

        if not is_recent(
            post["published_at"]
        ):

            continue

        lines = [

            line.strip()

            for line in text.splitlines()

            if line.strip()

        ]

        if not lines:
            continue

        title = lines[0][:250]

        summary = "\n".join(
            lines[1:]
        ).strip()

        # Collect external URLs from the post.
        related_links = []

        for link in post["links"]:

            if not link.startswith(
                ("http://", "https://")
            ):

                continue

            if "t.me/" in link.lower():

                continue

            if link not in related_links:

                related_links.append(
                    link
                )

        if related_links:

            summary += (

                "\n\nپیوندهای مرتبط:\n"

                + "\n".join(
                    related_links[:5]
                )

            )

        # Keep content inside the standard
        # content formatter limit.
        summary = summary[:1500]

        message_reference = post["post_ref"]

        permalink = (
            post["permalink"]
            or f"https://t.me/{message_reference}"
        )

        permalink = normalize_url(
            permalink
        )

        if not permalink:
            continue

        articles.append({

            "source_id": source["id"],

            "source_name": source["name"],

            "source_url": permalink,

            "guid": message_reference,

            "title": title,

            "summary": summary,

            "published_at": normalize_datetime(
                post["published_at"]
            ),

            "default_category": source["category"],

        })

    articles.sort(

        key=lambda item: get_timestamp(
            item["published_at"]
        ),

        reverse=True,

    )

    return articles[
        :MAX_TELEGRAM_POSTS_TO_SCAN_PER_SOURCE
    ]


# =====================================================
# 11. SOURCE DISPATCHER
# =====================================================

def fetch_source_sync(source: dict) -> list[dict]:

    source_type = source.get(
        "source_type",
        "rss",
    )

    if source.get("language") != "fa":

        raise ValueError(
            "Source is not configured for Persian."
        )

    if source_type == "telegram":

        return fetch_telegram_sync(
            source
        )

    if source_type == "rss":

        return fetch_rss_sync(
            source
        )

    raise ValueError(
        f"Unsupported source type: {source_type}"
    )


# =====================================================
# 12. ASYNC FETCH
# =====================================================

async def fetch_source(source: dict) -> dict:

    try:

        articles = await asyncio.to_thread(
            fetch_source_sync,
            source,
        )

        return {

            "source": source["name"],

            "items": articles,

            "error": None,

        }

    except Exception as error:

        logger.exception(
            "Source failed: %s",
            source["name"],
        )

        return {

            "source": source["name"],

            "items": [],

            "error": type(error).__name__,

        }


# =====================================================
# 13. COLLECT ALL SOURCES
# =====================================================

async def collect_all_sources() -> list[dict]:

    enabled_sources = [

        source

        for source in RSS_SOURCES

        if (

            source.get("enabled", False)

            and source.get("language") == "fa"

        )

    ]

    tasks = [

        fetch_source(source)

        for source in enabled_sources

    ]

    return await asyncio.gather(
        *tasks
    )

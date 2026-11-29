
"""
CS Society Bot
Persian Content Sources
Version: 0.7.0
"""

# =====================================================
# RSS SOURCES
# =====================================================

RSS_NEWS_SOURCES = [

    {
        "id": "zoomit",
        "name": "زومیت",
        "url": "https://www.zoomit.ir/feed/",
        "source_type": "rss",
        "category": "news",
        "language": "fa",
        "enabled": True,
    },

    {
        "id": "digiato",
        "name": "دیجیاتو",
        "url": "https://digiato.com/feed/",
        "source_type": "rss",
        "category": "news",
        "language": "fa",
        "enabled": True,
    },

    {
        "id": "digiato_ai",
        "name": "دیجیاتو - هوش مصنوعی",
        "url": "https://digiato.com/topic/tech/artificial-intelligence/feed",
        "source_type": "rss",
        "category": "news",
        "language": "fa",
        "enabled": True,
    },

    {
        "id": "gadgetnews",
        "name": "گجت نیوز",
        "url": "https://gadgetnews.net/feed/",
        "source_type": "rss",
        "category": "news",
        "language": "fa",
        "enabled": True,
    },

]


# =====================================================
# OFFICIAL UNIVERSITY TELEGRAM CHANNELS
# =====================================================

UNIVERSITY_SOURCES = [

    {
        "id": "sharif_prm",
        "name": "دانشگاه صنعتی شریف",
        "username": "sharif_prm",
        "url": "https://t.me/s/sharif_prm",
        "source_type": "telegram",
        "category": "news",
        "language": "fa",
        "enabled": True,
    },

    {
        "id": "iust_official",
        "name": "دانشگاه علم و صنعت ایران",
        "username": "iust_official",
        "url": "https://t.me/s/iust_official",
        "source_type": "telegram",
        "category": "news",
        "language": "fa",
        "enabled": True,
    },

    {
        "id": "fumpr",
        "name": "دانشگاه فردوسی مشهد",
        "username": "fumpr",
        "url": "https://t.me/s/fumpr",
        "source_type": "telegram",
        "category": "news",
        "language": "fa",
        "enabled": True,
    },

]


# =====================================================
# ALL SOURCES
# =====================================================

ALL_SOURCES = (
    RSS_NEWS_SOURCES
    + UNIVERSITY_SOURCES
)

# Backward compatibility with bot.py
RSS_SOURCES = ALL_SOURCES


# =====================================================
# COLLECTION SETTINGS
# =====================================================

COLLECTION_INTERVAL_SECONDS = 60 * 60

# Max new drafts from each source per run
MAX_NEW_ITEMS_PER_SOURCE = 2

# Maximum RSS posts to scan per source
MAX_ITEMS_TO_SCAN_PER_SOURCE = 15

# Maximum public Telegram posts to scan
MAX_TELEGRAM_POSTS_TO_SCAN_PER_SOURCE = 25

# Ignore old content
MAX_ARTICLE_AGE_DAYS = 45

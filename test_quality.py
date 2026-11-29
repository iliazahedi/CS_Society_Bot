
from event_parser import extract_event_details

from quality_control import (
    assess_quality,
    format_quality_report,
    is_persian_content,
)


sample = """
کارگاه برنامه‌نویسی پایتون

تاریخ برگزاری: ۲۵ آذر ۱۴۰۵
ساعت: ۱۰ صبح
برگزارکننده: انجمن علمی کامپیوتر
محل برگزاری: دانشکده کامپیوتر
مهلت ثبت نام: ۲۰ آذر ۱۴۰۵
هزینه: رایگان

در این کارگاه مفاهیم مقدماتی برنامه‌نویسی
با زبان پایتون آموزش داده می‌شود.

منبع: https://example.com
"""

title = sample.strip().splitlines()[0]

event_data = extract_event_details(
    sample
)

assessment = assess_quality(

    title=title,

    raw_text=sample,

    category="workshop",

    source_url="https://example.com",

    published_at=None,

    event_data=event_data,

    previous_drafts=[],

)

print("PERSIAN:", is_persian_content(sample))

print("\nEVENT DATA:")
print(event_data)

print("\nQUALITY:")
print(format_quality_report(assessment))

print("\nSCORE:", assessment["score"])
print("STATUS:", assessment["status"])

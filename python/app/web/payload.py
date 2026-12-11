import re
from datetime import timedelta
from typing import Dict, List

from app.cache.database import now
from app.cache.stats import UserSummary
from app.digest.digest import Digest
from app.models.article import Article

SNIPPET = 180
READING = 8000
FULL_TEXT = 700
CUT_MARKS = ("[…]", "[...]", "[&hellip;]", "…", "...")
FOOTER = re.compile(
    r"(read (the )?(full|whole) (article|story|post)|read more|continue reading|keep reading"
    r"|(\d+ )?comments?|view comments|discuss( this)?( on \S+( \S+)?)?|source|via \S+( \S+)?"
    r"|the post .+ appeared first on .+|this (article|post) (was )?(originally )?(appeared|published) .+"
    r"|читати (далі|повністю|більше|на сайті)|коментарі)[\s.:…»>→-]*",
    re.IGNORECASE,
)


def short(text: str, limit: int = SNIPPET) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def without_footer(text: str) -> str:
    paragraphs = text.split("\n\n")
    while len(paragraphs) > 1 and len(paragraphs[-1]) <= 160 and FOOTER.fullmatch(paragraphs[-1].strip()):
        paragraphs.pop()
    return "\n\n".join(paragraphs)


def reading(article: Article) -> str:
    text = without_footer((article.content or article.text).strip())
    if len(text) <= READING:
        return text
    return text[:READING].rsplit("\n\n", 1)[0] + "\n\n…"


def is_partial(text: str) -> bool:
    return len(text) < FULL_TEXT or text.endswith(CUT_MARKS)


def with_ellipsis(text: str) -> str:
    for mark in CUT_MARKS:
        if text.endswith(mark):
            text = text[:-len(mark)]
            break
    text = text.rstrip(" ,;:—-.")
    return text + "…" if text else ""


def safe_link(url: str) -> str:
    return url if url.startswith(("https://", "http://")) else ""


def article_payload(article: Article, number: int) -> Dict:
    return {
        "number": number,
        "title": article.title,
        "link": safe_link(article.link),
        "source": article.source or "Без назви сайту",
        "published": article.published.isoformat() if article.published else None,
        "image": article.image if article.image.startswith("https://") else "",
        "tags": article.tags[:3],
        "also_in": article.also_in,
        "snippet": short(article.text),
        **reading_payload(article),
    }


def reading_payload(article: Article) -> Dict:
    text = reading(article)
    partial = is_partial(text)
    return {"content": with_ellipsis(text) if partial else text, "partial": partial}


def digest_payload(digest: Digest) -> Dict:
    groups: List[Dict] = []
    number = 0
    for title, articles in digest.groups().items():
        items = []
        for article in articles:
            number += 1
            items.append(article_payload(article, number))
        groups.append({"title": title, "articles": items})
    return {
        "period": digest.period,
        "rule": digest.rule,
        "group_by": digest.group_by,
        "total": digest.total,
        "shown": len(digest.articles),
        "duplicates": digest.duplicates,
        "per_source": [[source, count] for source, count in digest.per_source.items()],
        "words": [[word, count] for word, count in digest.words],
        "groups": groups,
    }


def summary_payload(summary: UserSummary) -> Dict:
    today = now().astimezone().date()
    days = [today - timedelta(days=len(summary.daily) - 1 - index) for index in range(len(summary.daily))]
    word = summary.rising_word
    return {
        "digests": summary.digests,
        "considered": summary.considered,
        "articles": summary.articles,
        "duplicates": summary.duplicates,
        "minutes_saved": summary.minutes_saved,
        "filtered_share": summary.filtered_share,
        "daily": [{"date": day.isoformat(), "articles": count} for day, count in zip(days, summary.daily)],
        "rising_word": word,
        "rising_count": dict(summary.words).get(word, 0),
        "rising_before": summary.previous_words.get(word, 0),
        "words": [list(item) for item in summary.words],
        "per_source": [list(item) for item in summary.per_source],
        "first_sources": [list(item) for item in summary.first_sources],
    }

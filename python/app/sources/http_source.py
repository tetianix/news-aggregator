import hashlib
import html
import http.client
import re
import time
import zlib
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from abc import abstractmethod
from datetime import datetime, timedelta, timezone
from typing import List
from urllib.parse import urljoin, urlparse

from app.models.article import Article
from app.sources.base import FeedSource, SourceError


HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Accept": "application/rss+xml, application/atom+xml, application/feed+json, application/xml, text/xml, */*",
}
MAX_BYTES = 10 * 1024 * 1024
MAX_TITLE = 300
MAX_CONTENT = 20000
BLOCK_END = re.compile(r"</(p|div|li|h[1-6]|blockquote|figure|tr)>|<br\s*/?>", re.IGNORECASE)
HIDDEN = re.compile(r"<(script|style|figcaption)[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
ENTITY = re.compile(r"&(#\d+|#x[0-9a-fA-F]+|[a-zA-Z]+);")
SIMPLE_TAG = re.compile(r"</?(b|i|em|strong|span|br|p|a|code|font|sup|sub)(\s[^>]*)?/?>", re.IGNORECASE)


class HttpFeedSource(FeedSource):
    def __init__(self, url: str, name: str, timeout: int = 15):
        self._url = url
        self._name = name
        self._timeout = timeout

    @property
    def name(self) -> str:
        return self._name

    def fetch(self) -> List[Article]:
        data = self._download().lstrip()
        if not data:
            raise SourceError("сайт повернув порожню відповідь, можливо, він блокує запити з серверів")
        try:
            articles = self._parse(data)
        except (ET.ParseError, ValueError, TypeError, KeyError, AttributeError, RecursionError) as error:
            raise SourceError(f"сайт повернув не ту стрічку, яку очікували ({type(error).__name__})") from None
        return [self._tidy(article) for article in articles]

    def _tidy(self, article: Article) -> Article:
        for name in ("title", "text", "content", "author", "link", "image", "comments", "id"):
            setattr(article, name, self._valid_text(getattr(article, name)))
        article.tags = [self._valid_text(tag) for tag in article.tags]
        article.title = self._clean_title(article.title)
        relative_id = article.id == article.link
        article.link = self._absolute(article.link)
        article.image = self._absolute(article.image)
        article.comments = self._absolute(article.comments)
        if relative_id:
            article.id = article.link
        if article.published is not None:
            if article.published.tzinfo is None:
                article.published = article.published.replace(tzinfo=timezone.utc)
            if article.published.year < 1970 or article.published > datetime.now(timezone.utc) + timedelta(days=1):
                article.published = None
        if not article.id:
            article.id = article.link or hashlib.sha1(f"{article.title}|{article.published}".encode()).hexdigest()
        return article

    def _absolute(self, url: str) -> str:
        if not url or urlparse(url).scheme:
            return url
        return urljoin(self._url, url)

    @staticmethod
    def _valid_text(value: str) -> str:
        return (value or "").encode("utf-8", "replace").decode("utf-8")

    @staticmethod
    def _clean_title(title: str) -> str:
        if ENTITY.search(title):
            title = html.unescape(title)
        title = re.sub(r"\s+", " ", SIMPLE_TAG.sub("", title)).strip() or "(без назви)"
        return title if len(title) <= MAX_TITLE else title[:MAX_TITLE - 1].rstrip() + "…"

    def _download(self) -> bytes:
        try:
            request = urllib.request.Request(self._url, headers=HEADERS)
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                data = self._read(response)
                if response.headers.get("Content-Encoding", "").lower() == "gzip":
                    data = self._gunzip(data)
        except http.client.HTTPException:
            raise SourceError("сайт обірвав відповідь") from None
        except urllib.error.HTTPError as error:
            error.close()
            raise SourceError(f"сайт відповів помилкою {error.code}") from None
        except urllib.error.URLError as error:
            if "timed out" in str(error.reason):
                raise SourceError("сайт не відповів вчасно") from None
            raise SourceError(f"немає з'єднання ({error.reason})") from None
        except TimeoutError:
            raise SourceError("сайт не відповів вчасно") from None
        except ValueError:
            raise SourceError(f"неправильна адреса «{self._url}»") from None
        except OSError as error:
            raise SourceError(f"помилка мережі ({error})") from None
        return data

    def _read(self, response) -> bytes:
        deadline = time.monotonic() + self._timeout * 4
        chunks = []
        size = 0
        while True:
            chunk = getattr(response, "read1", response.read)(64 * 1024)
            if not chunk:
                return b"".join(chunks)
            chunks.append(chunk)
            size += len(chunk)
            if size > MAX_BYTES:
                raise SourceError("стрічка завелика, більше 10 МБ")
            if time.monotonic() > deadline:
                raise SourceError("сайт віддає стрічку надто повільно")

    @staticmethod
    def _gunzip(data: bytes) -> bytes:
        try:
            unpacker = zlib.decompressobj(16 + zlib.MAX_WBITS)
            result = unpacker.decompress(data, MAX_BYTES + 1)
        except zlib.error:
            raise SourceError("сайт надіслав пошкоджений архів") from None
        if len(result) > MAX_BYTES:
            raise SourceError("стрічка завелика, більше 10 МБ")
        return result

    @abstractmethod
    def _parse(self, data: bytes) -> List[Article]:
        pass

    @staticmethod
    def _clean_html(value: str) -> str:
        text = re.sub(r"<[^>]+>", " ", value or "")
        return re.sub(r"\s+", " ", html.unescape(text)).strip()

    @staticmethod
    def _readable(value: str) -> str:
        text = BLOCK_END.sub("\n\n", HIDDEN.sub(" ", value or ""))
        text = html.unescape(re.sub(r"<[^>]+>", " ", text))
        paragraphs = (" ".join(part.split()) for part in text.split("\n\n"))
        return "\n\n".join(part for part in paragraphs if part)[:MAX_CONTENT]

    @staticmethod
    def _first_image(value: str) -> str:
        match = re.search(r"<img[^>]+src=[\"']([^\"']+)[\"']", value or "", re.IGNORECASE)
        return html.unescape(match.group(1)) if match and match.group(1).startswith("http") else ""

    @staticmethod
    def _unique_tags(tags: List[str]) -> List[str]:
        seen = []
        for tag in tags:
            tag = (tag or "").strip()
            if tag and tag.lower() not in (known.lower() for known in seen):
                seen.append(tag)
        return seen[:10]

    @staticmethod
    def _width(value: str) -> int:
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return 300

    @staticmethod
    def _title(title: str, text: str) -> str:
        if title:
            return title
        return text[:80] + ("…" if len(text) > 80 else "") if text else "(без назви)"

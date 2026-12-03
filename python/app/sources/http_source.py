import html
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from abc import abstractmethod
from typing import List

from app.models.article import Article
from app.sources.base import FeedSource, SourceError


class HttpFeedSource(FeedSource):
    def __init__(self, url: str, name: str, timeout: int = 15):
        self._url = url
        self._name = name
        self._timeout = timeout

    @property
    def name(self) -> str:
        return self._name

    def fetch(self) -> List[Article]:
        data = self._download()
        try:
            return self._parse(data)
        except (ET.ParseError, ValueError, TypeError, KeyError, AttributeError) as error:
            raise SourceError(f"сайт повернув не ту стрічку, яку очікували ({type(error).__name__})") from None

    def _download(self) -> bytes:
        try:
            request = urllib.request.Request(self._url, headers={"User-Agent": "news-aggregator"})
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                return response.read()
        except urllib.error.HTTPError as error:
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

    @abstractmethod
    def _parse(self, data: bytes) -> List[Article]:
        pass

    @staticmethod
    def _clean_html(value: str) -> str:
        text = re.sub(r"<[^>]+>", " ", value or "")
        return re.sub(r"\s+", " ", html.unescape(text)).strip()

    @staticmethod
    def _title(title: str, text: str) -> str:
        if title:
            return title
        return text[:80] + ("…" if len(text) > 80 else "") if text else "(без назви)"

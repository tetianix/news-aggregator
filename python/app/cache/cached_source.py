import sqlite3
from typing import List

from app.cache.database import ArticleRepository
from app.models.article import Article
from app.sources.base import FeedSource, SourceError


class CachedSource(FeedSource):
    def __init__(self, inner: FeedSource, repository: ArticleRepository):
        self._inner = inner
        self._repository = repository
        self._status = ""

    @property
    def name(self) -> str:
        return self._inner.name

    def fetch(self) -> List[Article]:
        try:
            articles = self._inner.fetch()
        except SourceError:
            try:
                cached = self._repository.by_source(self.name)
            except sqlite3.Error:
                cached = []
            if not cached:
                raise
            self._status = f"сайт недоступний, взято {len(cached)} збережених новин"
            return cached
        try:
            self._repository.save(articles)
            self._status = ""
        except (sqlite3.Error, UnicodeError, OverflowError):
            self._status = "новини не збережено в кеш"
        return articles

    def status(self) -> str:
        return self._status

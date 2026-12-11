import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Dict, List

from app.models.article import Article
from app.sources.base import FeedSource


@dataclass
class LoadResult:
    articles: List[Article] = field(default_factory=list)
    errors: Dict[str, str] = field(default_factory=dict)
    notes: Dict[str, str] = field(default_factory=dict)
    per_source: Dict[str, int] = field(default_factory=dict)
    seconds: float = 0.0


class SourceLoader:
    def __init__(self, sources: List[FeedSource], max_workers: int = 16):
        self._sources = sources
        self._max_workers = max_workers

    def load(self) -> LoadResult:
        result = LoadResult()
        if not self._sources:
            return result
        started = time.monotonic()
        with ThreadPoolExecutor(max_workers=self._max_workers) as pool:
            futures = [(source, pool.submit(source.fetch)) for source in self._sources]
            for source, future in futures:
                try:
                    articles = future.result()
                except Exception as error:
                    result.errors[source.name] = str(error) or type(error).__name__
                    continue
                result.articles.extend(articles)
                result.per_source[source.name] = len(articles)
                if source.status():
                    result.notes[source.name] = source.status()
        result.seconds = time.monotonic() - started
        return result

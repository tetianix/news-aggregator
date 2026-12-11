from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, List

from app.models.article import Article


@dataclass
class MergeResult:
    articles: List[Article]
    duplicates: int
    first_sources: Dict[str, int] = field(default_factory=dict)


class DuplicateMerger:
    def merge(self, groups: List[List[Article]]) -> MergeResult:
        articles = []
        duplicates = 0
        first_sources = Counter()
        for group in groups:
            main, *others = group
            main.also_in = sorted({other.source for other in others if other.source != main.source})
            articles.append(main)
            duplicates += len(others)
            if main.also_in:
                first_sources[self._earliest(group).source] += 1
        return MergeResult(articles=articles, duplicates=duplicates, first_sources=dict(first_sources))

    @staticmethod
    def _earliest(group: List[Article]) -> Article:
        dated = [article for article in group if article.published]
        return min(dated, key=lambda article: article.published.timestamp()) if dated else group[0]

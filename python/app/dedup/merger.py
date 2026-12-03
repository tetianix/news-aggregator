from dataclasses import dataclass
from typing import List

from app.models.article import Article


@dataclass
class MergeResult:
    articles: List[Article]
    duplicates: int


class DuplicateMerger:
    def merge(self, groups: List[List[Article]]) -> MergeResult:
        articles = []
        duplicates = 0
        for group in groups:
            main, *others = group
            main.also_in = sorted({other.source for other in others if other.source != main.source})
            articles.append(main)
            duplicates += len(others)
        return MergeResult(articles=articles, duplicates=duplicates)

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List

from app.digest.styles import HtmlStyle, PlainStyle
from app.models.article import Article


@dataclass
class Digest:
    created: datetime
    rule: str
    articles: List[Article]
    total: int
    per_source: Dict[str, int] = field(default_factory=dict)
    duplicates: int = 0

    def to_text(self) -> str:
        return self.render(PlainStyle())

    def to_html(self) -> str:
        return self.render(HtmlStyle())

    def render(self, style: PlainStyle) -> str:
        lines = [f"📰 {style.bold(f'Дайджест за {self.created:%d.%m.%Y}')}"]
        if self.rule:
            lines.append(f"Правило: {style.code(style.escape(self.rule))}")
        shown = f"{self.total}" if len(self.articles) == self.total else f"{self.total}, показано {len(self.articles)}"
        lines.append(f"Новин: {shown}")

        if not self.articles:
            lines += ["", "Нічого не знайдено за цим правилом."]
        number = 0
        for source, articles in self._grouped().items():
            lines += ["", style.bold(f"{style.escape(source)} · {len(articles)}")]
            for article in articles:
                number += 1
                lines.append(f"{number}. {style.link(style.escape(article.title), article.link)}")
                if article.also_in:
                    lines.append(f"   ↳ також на: {style.escape(', '.join(article.also_in))}")

        if self.per_source:
            lines += ["", f"📊 {style.bold('Статистика')}"]
            lines.append(" · ".join(f"{style.escape(source)} — {count}" for source, count in self.per_source.items()))
            if self.duplicates:
                lines.append(f"🔁 Прибрано дублікатів: {self.duplicates}")
        return "\n".join(lines)

    def _grouped(self) -> Dict[str, List[Article]]:
        groups: Dict[str, List[Article]] = {}
        for article in self.articles:
            groups.setdefault(article.source, []).append(article)
        return groups


class DigestBuilder:
    def __init__(self, max_articles: int = 20):
        self._max_articles = max_articles

    def build(self, articles: List[Article], rule: str, duplicates: int = 0) -> Digest:
        ordered = sorted(articles, key=self._sort_key, reverse=True)
        per_source = dict(Counter(article.source for article in articles).most_common())
        return Digest(
            created=datetime.now(),
            rule=rule,
            articles=ordered[: self._max_articles],
            total=len(articles),
            per_source=per_source,
            duplicates=duplicates,
        )

    @staticmethod
    def _sort_key(article: Article) -> float:
        return article.published.timestamp() if article.published else 0.0

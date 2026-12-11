from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Tuple

from app.digest.styles import DigestStyle, HtmlStyle, PlainStyle
from app.digest.words import TopWords
from app.models.article import Article


def topic_of(article: Article) -> str:
    if not article.tags:
        return "Інше"
    tag = article.tags[0].strip()
    return tag[:1].upper() + tag[1:]


@dataclass
class Digest:
    created: datetime
    rule: str
    articles: List[Article]
    total: int
    per_source: Dict[str, int] = field(default_factory=dict)
    duplicates: int = 0
    words: List[Tuple[str, int]] = field(default_factory=list)
    period: str = ""
    group_by: str = "source"

    def to_text(self) -> str:
        return self.render(PlainStyle())

    def to_html(self) -> str:
        return self.render(HtmlStyle())

    def in_order(self) -> List[Article]:
        return [article for articles in self.groups().values() for article in articles]

    def render(self, style: DigestStyle) -> str:
        when = f"{self.period} · {self.created:%d.%m.%Y}" if self.period else f"{self.created:%d.%m.%Y}"
        lines = [f"📰 {style.bold(f'Дайджест за {when}')}"]
        if self.rule:
            lines.append(f"Правило: {style.code(style.escape(self.rule))}")
        shown = f"{self.total}" if len(self.articles) == self.total else f"{self.total}, показано {len(self.articles)}"
        lines.append(f"Новин: {shown}")

        if not self.articles:
            lines += ["", "Нічого не знайдено за цим правилом."]
        number = 0
        for source, articles in self.groups().items():
            lines += ["", style.bold(f"{style.escape(source)} · {len(articles)}")]
            for article in articles:
                number += 1
                title = style.link(style.escape(article.title), article.link)
                lines.append(f"{number}. {title}{style.comments(article.comments)}")
                if self.group_by == "topic":
                    lines.append(f"   {style.escape(article.source)}" + (f" · 🏷 {style.escape(' · '.join(article.tags[1:3]))}" if article.tags[1:] else ""))
                elif article.tags:
                    lines.append(f"   🏷 {style.escape(' · '.join(article.tags[:3]))}")
                if article.also_in:
                    lines.append(f"   ↳ також на: {style.escape(', '.join(article.also_in))}")

        if self.per_source:
            lines += ["", f"📊 {style.bold('Статистика')}"]
            lines.append(" · ".join(f"{style.escape(source)} — {count}" for source, count in self.per_source.items()))
            if self.words:
                lines.append("🔑 Часто згадують: " + " · ".join(f"{style.escape(word)} ({count})" for word, count in self.words))
            if self.duplicates:
                lines.append(f"🔁 Прибрано дублікатів: {self.duplicates}")
        return "\n".join(lines)

    def groups(self) -> Dict[str, List[Article]]:
        groups: Dict[str, List[Article]] = {}
        for article in self.articles:
            groups.setdefault(self._group_of(article), []).append(article)
        if "Інше" in groups:
            groups["Інше"] = groups.pop("Інше")
        return groups

    def _group_of(self, article: Article) -> str:
        return topic_of(article) if self.group_by == "topic" else article.source


class DigestBuilder:
    def __init__(self, max_articles: int = 20, top_words: TopWords = None):
        self._max_articles = max_articles
        self._top_words = top_words or TopWords()

    def build(self, articles: List[Article], rule: str, duplicates: int = 0, period: str = "", group_by: str = "source") -> Digest:
        ordered = sorted(articles, key=self._sort_key, reverse=True)
        per_source = dict(Counter(article.source for article in articles).most_common())
        return Digest(
            created=datetime.now().astimezone(),
            rule=rule,
            articles=ordered[: self._max_articles],
            total=len(articles),
            per_source=per_source,
            duplicates=duplicates,
            words=self._top_words.count(articles),
            period=period,
            group_by=group_by,
        )

    @staticmethod
    def _sort_key(article: Article) -> float:
        return article.published.timestamp() if article.published else 0.0

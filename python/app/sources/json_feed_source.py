import json
from datetime import datetime
from typing import List, Optional

from app.models.article import Article
from app.sources.http_source import HttpFeedSource


class JsonFeedSource(HttpFeedSource):
    def _parse(self, data: bytes) -> List[Article]:
        feed = json.loads(data)
        if not isinstance(feed, dict) or not isinstance(feed.get("items", []), list):
            raise ValueError("not a JSON Feed")
        articles = []
        for item in feed.get("items", []):
            if not isinstance(item, dict):
                continue
            text = str(item.get("content_text") or self._clean_html(str(item.get("content_html") or "")) or item.get("summary") or "")
            articles.append(Article(
                id=str(item.get("id") or item.get("url", "")),
                title=self._title(str(item.get("title") or ""), text),
                link=str(item.get("url") or ""),
                author=self._author(item, feed),
                published=self._date(item.get("date_published") or item.get("date_modified")),
                source=self.name,
                text=text,
            ))
        return articles

    @staticmethod
    def _author(item: dict, feed: dict) -> str:
        for authors in (item.get("authors"), feed.get("authors"), [item.get("author")], [feed.get("author")]):
            if isinstance(authors, list) and authors and isinstance(authors[0], dict) and authors[0].get("name"):
                return str(authors[0]["name"])
        return ""

    @staticmethod
    def _date(value: Optional[str]) -> Optional[datetime]:
        if not value or not isinstance(value, str):
            return None
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None

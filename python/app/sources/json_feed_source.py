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
            content_html = str(item.get("content_html") or "")
            text = str(item.get("content_text") or self._clean_html(content_html) or item.get("summary") or "")
            tags = item.get("tags") if isinstance(item.get("tags"), list) else []
            articles.append(Article(
                id=str(item.get("id") or item.get("url") or ""),
                title=self._title(str(item.get("title") or ""), text),
                link=str(item.get("url") or ""),
                author=self._author(item, feed),
                published=self._date(item.get("date_published") or item.get("date_modified")),
                source=self.name,
                text=text,
                image=str(item.get("image") or item.get("banner_image") or self._first_image(content_html)),
                tags=self._unique_tags([str(tag) for tag in tags]),
                content=self._readable(content_html) or self._readable(text.replace("\n\n", "<br>")),
            ))
        return articles

    @staticmethod
    def _author(item: dict, feed: dict) -> str:
        for authors in (item.get("authors"), feed.get("authors"), [item.get("author")], [feed.get("author")]):
            if isinstance(authors, list) and authors and isinstance(authors[0], dict) and authors[0].get("name"):
                return str(authors[0]["name"])
            if isinstance(authors, list) and authors and isinstance(authors[0], str) and authors[0].strip():
                return authors[0].strip()
        return ""

    @staticmethod
    def _date(value: Optional[str]) -> Optional[datetime]:
        if not value or not isinstance(value, str):
            return None
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None

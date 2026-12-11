import xml.etree.ElementTree as ET
from datetime import datetime
from typing import List, Optional

from app.models.article import Article
from app.sources.http_source import HttpFeedSource

ATOM = "{http://www.w3.org/2005/Atom}"
MEDIA = "{http://search.yahoo.com/mrss/}"


class AtomSource(HttpFeedSource):
    def _parse(self, data: bytes) -> List[Article]:
        root = ET.fromstring(data)
        if root.tag != f"{ATOM}feed":
            raise ValueError("це не Atom-стрічка")
        feed_author = self._text(root, "author/name")
        articles = []
        for entry in root.iter(f"{ATOM}entry"):
            link = self._link(entry, "alternate")
            content = self._content(entry)
            text = self._clean_html(content)
            articles.append(Article(
                id=self._text(entry, "id") or link,
                title=self._title(self._text(entry, "title"), text),
                link=link,
                author=self._text(entry, "author/name") or feed_author,
                published=self._date(self._text(entry, "published") or self._text(entry, "updated")),
                source=self.name,
                text=text,
                image=self._image(entry, content),
                tags=self._unique_tags([category.get("label") or category.get("term") or "" for category in entry.findall(f"{ATOM}category")]),
                comments=self._link(entry, "replies"),
                content=self._readable(content),
            ))
        return articles

    def _image(self, entry: ET.Element, content: str) -> str:
        for link in entry.findall(f"{ATOM}link"):
            if link.get("rel") == "enclosure" and link.get("type", "").startswith("image/"):
                return link.get("href", "")
        for thumbnail in entry.iter(f"{MEDIA}thumbnail"):
            if thumbnail.get("url") and self._width(thumbnail.get("width")) >= 200:
                return thumbnail.get("url", "")
        return self._first_image(content)

    @staticmethod
    def _text(entry: ET.Element, path: str) -> str:
        full_path = "/".join(f"{ATOM}{part}" for part in path.split("/"))
        value = entry.findtext(full_path)
        return value.strip() if value else ""

    @staticmethod
    def _content(entry: ET.Element) -> str:
        for tag in ("content", "summary"):
            element = entry.find(f"{ATOM}{tag}")
            if element is None:
                continue
            if element.get("type") == "xhtml":
                text = ET.tostring(element, encoding="unicode", method="html")
            else:
                text = element.text or ""
            if text.strip():
                return text.strip()
        return ""

    @staticmethod
    def _link(entry: ET.Element, rel: str) -> str:
        for link in entry.findall(f"{ATOM}link"):
            if link.get("rel", "alternate") == rel:
                return link.get("href", "")
        return ""

    @staticmethod
    def _date(value: str) -> Optional[datetime]:
        if not value:
            return None
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None

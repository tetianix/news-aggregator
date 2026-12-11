import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime
from typing import List, Optional

from app.models.article import Article
from app.sources.http_source import HttpFeedSource

DC_CREATOR = "{http://purl.org/dc/elements/1.1/}creator"
CONTENT_ENCODED = "{http://purl.org/rss/1.0/modules/content/}encoded"
MEDIA = "{http://search.yahoo.com/mrss/}"
DC_DATE = "{http://purl.org/dc/elements/1.1/}date"
RSS1 = "{http://purl.org/rss/1.0/}"


class RssSource(HttpFeedSource):
    def _parse(self, data: bytes) -> List[Article]:
        root = ET.fromstring(data)
        if root.tag == "rss":
            ns = ""
        elif root.tag.endswith("}RDF"):
            ns = RSS1
        else:
            raise ValueError("це не RSS-стрічка")
        articles = []
        for item in root.iter(f"{ns}item"):
            link = self._text(item, f"{ns}link")
            description = self._text(item, f"{ns}description")
            text = self._clean_html(description)
            content = self._readable(self._text(item, CONTENT_ENCODED)) or self._readable(description)
            articles.append(Article(
                id=self._text(item, "guid") or link,
                title=self._title(self._text(item, f"{ns}title"), text),
                link=link,
                author=self._text(item, "author") or self._text(item, DC_CREATOR),
                published=self._date(self._text(item, "pubDate")) or self._iso_date(self._text(item, DC_DATE)),
                source=self.name,
                text=text,
                image=self._image(item, description),
                tags=self._unique_tags([category.text or "" for category in item.findall("category")]),
                comments=self._text(item, "comments"),
                content=content,
            ))
        return articles

    def _image(self, item: ET.Element, description: str) -> str:
        for enclosure in item.findall("enclosure"):
            if enclosure.get("type", "").startswith("image/") and enclosure.get("url"):
                return enclosure.get("url", "")
        for media in item.iter(f"{MEDIA}content"):
            if (media.get("medium") == "image" or media.get("type", "").startswith("image/")) and media.get("url"):
                return media.get("url", "")
        for thumbnail in item.iter(f"{MEDIA}thumbnail"):
            if thumbnail.get("url") and self._width(thumbnail.get("width")) >= 200:
                return thumbnail.get("url", "")
        return self._first_image(description) or self._first_image(self._text(item, CONTENT_ENCODED))

    @staticmethod
    def _text(item: ET.Element, tag: str) -> str:
        value = item.findtext(tag)
        return value.strip() if value else ""

    @staticmethod
    def _iso_date(value: str) -> Optional[datetime]:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None
        except ValueError:
            return None

    @staticmethod
    def _date(value: str) -> Optional[datetime]:
        if not value:
            return None
        try:
            return parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return None

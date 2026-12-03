from typing import Dict, Type

from app.sources.atom_source import AtomSource
from app.sources.base import FeedSource
from app.sources.http_source import HttpFeedSource
from app.sources.json_feed_source import JsonFeedSource
from app.sources.rss_source import RssSource


class SourceFactory:
    _types: Dict[str, Type[HttpFeedSource]] = {
        "rss": RssSource,
        "atom": AtomSource,
        "json": JsonFeedSource,
    }

    def create(self, config: dict) -> FeedSource:
        if not isinstance(config, dict):
            raise ValueError(f"джерело має бути набором полів name, type, url, а не «{config}»")
        name = config.get("name") or config.get("url") or "?"
        for key in ("type", "url"):
            if not config.get(key):
                raise ValueError(f"у джерела «{name}» немає поля {key}")
        source_type = str(config["type"]).lower()
        source_class = self._types.get(source_type)
        if source_class is None:
            raise ValueError(f"невідомий тип джерела «{source_type}» у «{name}», можна rss, atom або json")
        return source_class(str(config["url"]), str(name))

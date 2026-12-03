import unittest

from app.sources.atom_source import AtomSource
from app.sources.base import SourceError
from app.sources.factory import SourceFactory
from app.sources.json_feed_source import JsonFeedSource
from app.sources.rss_source import RssSource

RSS = """<?xml version="1.0"?><rss xmlns:dc="http://purl.org/dc/elements/1.1/"><channel>
<item><title>Python &amp; ШІ</title><link>https://dou.ua/1</link><dc:creator>Олена</dc:creator>
<pubDate>Thu, 26 Nov 2026 10:00:00 +0200</pubDate><description>&lt;p&gt;Текст&amp;nbsp;новини&lt;/p&gt;</description></item>
<item><description>Новина без заголовка</description><pubDate>не дата</pubDate></item>
</channel></rss>""".encode()

ATOM = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>1</id><title>v3.16</title>
<link rel="alternate" href="https://github.com/r/1"/><updated>2026-11-10T16:57:17Z</updated>
<author><name>hugovk</name></author><content type="xhtml"><div xmlns="http://www.w3.org/1999/xhtml"><p>Python 3.16</p></div></content>
</entry></feed>"""

JSON_FEED = """{"items": [{"id": 1, "url": "https://j/1", "title": "JSON", "content_html": "<b>Текст</b>",
"authors": [{"name": "Brent"}], "date_published": "2020-08-07T11:44:36-05:00"},
{"id": 2, "content_text": "Без заголовка", "authors": "oops", "date_published": 5}, "not an item"]}""".encode()


class ParsersTest(unittest.TestCase):
    def test_rss(self):
        first, second = RssSource("u", "DOU")._parse(RSS)
        self.assertEqual((first.title, first.author, first.text, first.source), ("Python & ШІ", "Олена", "Текст новини", "DOU"))
        self.assertEqual(first.published.isoformat(), "2026-11-26T10:00:00+02:00")
        self.assertEqual((second.title, second.published), ("Новина без заголовка", None))

    def test_atom(self):
        (entry,) = AtomSource("u", "CPython")._parse(ATOM)
        self.assertEqual((entry.title, entry.link, entry.author, entry.text), ("v3.16", "https://github.com/r/1", "hugovk", "Python 3.16"))
        self.assertEqual(entry.published.year, 2026)

    def test_json_feed(self):
        first, second = JsonFeedSource("u", "JSON")._parse(JSON_FEED)
        self.assertEqual((first.title, first.author, first.text, first.id), ("JSON", "Brent", "Текст", "1"))
        self.assertEqual((second.title, second.author, second.published), ("Без заголовка", "", None))


class ErrorsTest(unittest.TestCase):
    def test_broken_feeds_raise_source_error(self):
        cases = [(RssSource, b"<rss><channel><item>"), (AtomSource, b"<html>"), (JsonFeedSource, b"{bad"), (JsonFeedSource, b"[1, 2]")]
        for source_class, data in cases:
            source = source_class("u", "x")
            source._download = lambda data=data: data
            with self.subTest(source=source_class.__name__, data=data):
                with self.assertRaises(SourceError):
                    source.fetch()

    def test_unreachable_site(self):
        with self.assertRaises(SourceError):
            RssSource("http://127.0.0.1:1/feed", "dead", timeout=2).fetch()
        with self.assertRaises(SourceError):
            RssSource("dou.ua/feed", "no scheme").fetch()

    def test_factory_validates_config(self):
        factory = SourceFactory()
        self.assertIsInstance(factory.create({"name": "DOU", "type": "RSS", "url": "https://dou.ua/feed/"}), RssSource)
        for config in [{"name": "A", "type": "xml", "url": "u"}, {"name": "A", "type": "rss"}, "just-a-string"]:
            with self.subTest(config=config):
                with self.assertRaises(ValueError):
                    factory.create(config)


if __name__ == "__main__":
    unittest.main()

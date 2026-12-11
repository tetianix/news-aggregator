import gzip
import time
import unittest
from datetime import timezone
from unittest import mock

from app.sources.atom_source import AtomSource
from app.sources.base import SourceError
from app.sources.factory import SourceFactory
from app.sources.json_feed_source import JsonFeedSource
from app.sources.rss_source import RssSource

RSS = """<?xml version="1.0"?><rss xmlns:dc="http://purl.org/dc/elements/1.1/"><channel>
<item><title>Python &amp; ШІ</title><link>https://dou.ua/1</link><dc:creator>Олена</dc:creator><category>Python</category><category>python</category><comments>https://dou.ua/1#c</comments>
<pubDate>Thu, 26 Nov 2026 10:00:00 +0200</pubDate><description>&lt;p&gt;&lt;img src="https://dou.ua/i.jpg"&gt;Текст&amp;nbsp;новини&lt;/p&gt;</description></item>
<item><description>Новина без заголовка</description><pubDate>не дата</pubDate><enclosure url="https://dou.ua/e.png" type="image/png"/></item>
</channel></rss>""".encode()

ATOM = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>1</id><title>v3.16</title>
<link rel="alternate" href="https://github.com/r/1"/><link rel="enclosure" type="image/jpeg" href="https://github.com/i.jpg"/><category term="release"/><updated>2026-11-10T16:57:17Z</updated>
<author><name>hugovk</name></author><content type="xhtml"><div xmlns="http://www.w3.org/1999/xhtml"><p>Python 3.16</p></div></content>
</entry></feed>"""

JSON_FEED = """{"items": [{"id": 1, "url": "https://j/1", "title": "JSON", "content_html": "<b>Текст</b>",
"authors": [{"name": "Brent"}], "date_published": "2020-08-07T11:44:36-05:00", "image": "https://j/i.png", "tags": ["feeds"]},
{"id": 2, "content_text": "Без заголовка", "authors": "oops", "date_published": 5}, "not an item"]}""".encode()


class ParsersTest(unittest.TestCase):
    def test_rss(self):
        first, second = RssSource("u", "DOU")._parse(RSS)
        self.assertEqual((first.title, first.author, first.text, first.source), ("Python & ШІ", "Олена", "Текст новини", "DOU"))
        self.assertEqual(first.published.isoformat(), "2026-11-26T10:00:00+02:00")
        self.assertEqual((second.title, second.published), ("Новина без заголовка", None))
        self.assertEqual((first.image, first.tags, first.comments), ("https://dou.ua/i.jpg", ["Python"], "https://dou.ua/1#c"))
        self.assertEqual(second.image, "https://dou.ua/e.png")

    def test_atom(self):
        (entry,) = AtomSource("u", "CPython")._parse(ATOM)
        self.assertEqual((entry.title, entry.link, entry.author, entry.text), ("v3.16", "https://github.com/r/1", "hugovk", "Python 3.16"))
        self.assertEqual(entry.published.year, 2026)
        self.assertEqual((entry.image, entry.tags), ("https://github.com/i.jpg", ["release"]))

    def test_json_feed(self):
        first, second = JsonFeedSource("u", "JSON")._parse(JSON_FEED)
        self.assertEqual((first.title, first.author, first.text, first.id), ("JSON", "Brent", "Текст", "1"))
        self.assertEqual((first.image, first.tags), ("https://j/i.png", ["feeds"]))
        self.assertEqual((second.title, second.author, second.published), ("Без заголовка", "", None))

    def test_odd_but_valid_feeds(self):
        data = b"""
<?xml version="1.0"?><rss xmlns:media="http://search.yahoo.com/mrss/"><channel>
<item><title>A</title><media:thumbnail url="https://x/a.jpg" width="640px"/></item>
<item><title>B</title></item><item><title>C</title></item>
</channel></rss>"""
        source = RssSource("u", "X")
        source._download = lambda: data
        articles = source.fetch()
        self.assertEqual([article.title for article in articles], ["A", "B", "C"])
        self.assertEqual(articles[0].image, "https://x/a.jpg")
        self.assertEqual(len({article.id for article in articles}), 3)

    def test_titles_links_and_dates_are_tidied(self):
        data = """<rss><channel>
<item><title>Ціна &amp;amp; якість &lt;b&gt;сьогодні&lt;/b&gt;</title><link>/news/1</link><pubDate>Thu, 26 Nov 2026 10:00:00 -0000</pubDate></item>
<item><title>C++ &lt;20&gt; vs Rust</title><link>https://x.dev/2</link><pubDate>Thu, 26 Nov 2099 10:00:00 +0000</pubDate></item>
<item><title>{long}</title><link>https://x.dev/3</link></item>
</channel></rss>""".replace("{long}", "Т" * 400).encode()
        source = RssSource("https://site.ua/feed/", "X")
        source._download = lambda: data
        first, second, third = source.fetch()
        self.assertEqual(first.title, "Ціна & якість сьогодні")
        self.assertEqual(first.link, "https://site.ua/news/1")
        self.assertEqual(first.published.tzinfo, timezone.utc)
        self.assertEqual((second.title, second.published), ("C++ <20> vs Rust", None))
        self.assertEqual(len(third.title), 300)
        self.assertEqual(first.id, "https://site.ua/news/1")

    def test_full_text_keeps_paragraphs_for_reading(self):
        data = """<rss xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><item><title>T</title>
<description>Короткий опис</description>
<content:encoded><![CDATA[<p>Перший &amp; абзац.</p><script>alert(1)</script><p>Другий<br>рядок</p>]]></content:encoded>
</item><item><title>S</title><description>&lt;p&gt;Лише опис&lt;/p&gt;</description></item></channel></rss>""".encode()
        source = RssSource("u", "X")
        source._download = lambda: data
        full, short = source.fetch()
        self.assertEqual(full.text, "Короткий опис")
        self.assertEqual(full.content, "Перший & абзац.\n\nДругий\n\nрядок")
        self.assertEqual(short.content, "Лише опис")

    def test_broken_ids_and_ancient_dates(self):
        feed = b'{"items": [{"id": null, "title": "A", "url": null, "date_published": "0001-01-01T00:00:00+05:00"},' \
               b' {"id": null, "title": "B", "url": null}]}'
        source = JsonFeedSource("u", "J")
        source._download = lambda: feed
        first, second = source.fetch()
        self.assertIsNone(first.published)
        self.assertNotEqual(first.id, "None")
        self.assertNotEqual(first.id, second.id)

    def test_rss1_atom_feed_author_and_json_author_names(self):
        rdf = b"""<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/">
<item><title>RDF news</title><link>https://r/1</link><dc:date>2026-11-26T10:00:00Z</dc:date></item></rdf:RDF>"""
        (item,) = RssSource("u", "R")._parse(rdf)
        self.assertEqual((item.title, item.link, item.published.year), ("RDF news", "https://r/1", 2026))
        atom = b"""<feed xmlns="http://www.w3.org/2005/Atom"><author><name>Feed author</name></author>
<entry><id>1</id><title>A</title></entry></feed>"""
        self.assertEqual(AtomSource("u", "A")._parse(atom)[0].author, "Feed author")
        feed = b'{"items": [{"id": "1", "title": "J", "authors": ["Bob"], "content_text": "\\ud800 text"}]}'
        source = JsonFeedSource("u", "J")
        source._download = lambda: feed
        (entry,) = source.fetch()
        self.assertEqual(entry.author, "Bob")
        entry.text.encode("utf-8")


class FakeResponse:
    def __init__(self, data: bytes, encoding: str = "", delay: float = 0):
        self._data = data
        self._delay = delay
        self.headers = {"Content-Encoding": encoding}

    def read(self, size: int = -1) -> bytes:
        time.sleep(self._delay)
        chunk, self._data = self._data[:size], self._data[size:]
        return chunk

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class DownloadTest(unittest.TestCase):
    def fetch(self, response: FakeResponse, timeout: int = 2):
        source = RssSource("https://x/feed", "X", timeout=timeout)
        with mock.patch("urllib.request.urlopen", return_value=response):
            return source.fetch()

    def test_gzip_feed(self):
        data = gzip.compress(b"<rss><channel><item><title>Z</title><link>https://x/1</link></item></channel></rss>")
        self.assertEqual(self.fetch(FakeResponse(data, "gzip"))[0].title, "Z")

    def test_trickling_site_hits_deadline(self):
        class Trickle(FakeResponse):
            def read1(self, size: int = -1) -> bytes:
                time.sleep(0.05)
                chunk, self._data = self._data[:1], self._data[1:]
                return chunk

        started = time.monotonic()
        with self.assertRaisesRegex(SourceError, "повільно"):
            self.fetch(Trickle(b"<rss>" * 1000), timeout=0.1)
        self.assertLess(time.monotonic() - started, 2)

    def test_limits(self):
        cases = [(FakeResponse(b"<rss>" + b" " * (11 * 1024 * 1024)), 2, "завелика"),
                 (FakeResponse(b"<rss>" * 300000, delay=0.05), 0.1, "повільно"),
                 (FakeResponse(b"<html><body><p>Not a feed</p></body></html>"), 2, "не ту стрічку"),
                 (FakeResponse(b""), 2, "порожню відповідь"),
                 (FakeResponse(b"  \n"), 2, "порожню відповідь")]
        for response, timeout, message in cases:
            with self.subTest(message=message):
                with self.assertRaisesRegex(SourceError, message):
                    self.fetch(response, timeout)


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

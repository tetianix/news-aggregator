import asyncio
import functools
import os
import socket
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

from app.bot.bot import FeedwiseBot
from app.bridge.cpp_rule_client import CppRuleClient
from app.bridge.rule_server import BUILD_DIR, RuleServer
from app.cache.database import Database
from app.cache.users import SubscriberRepository
from app.config import WebSettings, config_from_dict
from app.service import NewsService
from tests.telegram_fake import FakeSession, html_errors, message_update

NOW = datetime.now(timezone.utc).replace(microsecond=0)


def rss(items):
    entries = "".join(
        f"<item><title>{title}</title><link>https://example.com/{index}</link>"
        f"<description>{text}</description><category>{tag}</category>"
        f"<pubDate>{format_datetime(NOW - timedelta(hours=hours))}</pubDate></item>"
        for index, (title, text, tag, hours) in enumerate(items)
    )
    return f'<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel><title>t</title>{entries}</channel></rss>'


FEEDS = {
    "dou.xml": rss([
        ("Вийшов Python 3.15", "Нова версія python з новим компілятором", "python", 2),
        ("Політика і ШІ", "Закон про ШІ і політика регулювання", "ai", 3),
        ("Зарплати в ІТ", "Огляд зарплат за рік", "jobs", 4),
    ]),
    "ain.xml": rss([
        ("Вийшов Python 3.15", "Нова версія python з новим компілятором", "python", 1),
    ]),
    "releases.xml": (
        '<?xml version="1.0" encoding="utf-8"?><feed xmlns="http://www.w3.org/2005/Atom"><title>r</title>'
        f'<entry><title>ШІ допомагає писати тести</title><id>tag:1</id><link href="https://example.com/a"/>'
        f'<updated>{(NOW - timedelta(hours=5)).isoformat()}</updated><content>інструмент на основі ШІ</content></entry></feed>'
    ),
    "feed.json": (
        '{"version": "https://jsonfeed.org/version/1.1", "title": "j", "items": ['
        f'{{"id": "1", "url": "https://example.com/j", "title": "Python і веб", "content_text": "фреймворк для python",'
        f' "image": "https://example.com/j.png", "date_published": "{(NOW - timedelta(hours=6)).isoformat()}"}}]}}'
    ),
}

RULE = "(python OR ШІ) AND NOT політика"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]

TOKEN = "123456:" + "A" * 35


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@unittest.skipUnless((BUILD_DIR / "rule_server").is_file() or (BUILD_DIR / "rule_server.exe").is_file(), "C++-сервер не зібраний")
class EndToEndTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for name in ("NO_PROXY", "no_proxy"):
            os.environ[name] = ",".join(filter(None, [os.environ.get(name), "127.0.0.1", "localhost"]))
        cls.folder = tempfile.TemporaryDirectory()
        for name, content in FEEDS.items():
            Path(cls.folder.name, name).write_text(content, encoding="utf-8")
        cls.rule_server = RuleServer(f"http://127.0.0.1:{free_port()}")
        cls.rule_server.ensure_running()

    @classmethod
    def tearDownClass(cls):
        cls.rule_server.stop()
        cls.folder.cleanup()

    def setUp(self):
        handler = functools.partial(QuietHandler, directory=self.folder.name)
        self.http = HTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        site = f"http://127.0.0.1:{self.http.server_address[1]}"
        config = {
            "sources": [
                {"name": "DOU", "type": "rss", "url": f"{site}/dou.xml"},
                {"name": "AIN.UA", "type": "rss", "url": f"{site}/ain.xml"},
                {"name": "CPython", "type": "atom", "url": f"{site}/releases.xml"},
                {"name": "Blog", "type": "json", "url": f"{site}/feed.json"},
                {"name": "Dead", "type": "rss", "url": "http://127.0.0.1:1/feed.xml"},
            ],
            "dedup": {"shingle_size": 2, "threshold": 0.5},
        }
        self.database = Database(":memory:")
        self.service = NewsService(config_from_dict(config), self.database, CppRuleClient(self.rule_server.url))
        self.result = self.service.refresh()

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        self.database.close()

    def test_refresh_loads_all_formats_and_reports_dead_site(self):
        result = self.result
        self.assertEqual(result.per_source, {"DOU": 3, "AIN.UA": 1, "CPython": 1, "Blog": 1})
        self.assertIn("Dead", result.errors)
        self.assertEqual(self.service.articles.count(), 6)

    def test_digest_filters_and_merges_duplicates(self):
        digest, record = self.service.build_digest(RULE, self.service.recent("week"), "week")
        titles = [article.title for article in digest.articles]
        self.assertEqual(digest.total, 3)
        self.assertEqual(digest.duplicates, 1)
        self.assertEqual(sorted(titles), ["Python і веб", "Вийшов Python 3.15", "ШІ допомагає писати тести"])
        python_news = next(article for article in digest.articles if article.title == "Вийшов Python 3.15")
        self.assertEqual(len(python_news.also_in), 1)
        self.assertEqual(record.considered, 6)
        self.assertIn("Python 3.15", digest.to_html())
        self.assertEqual([article.image for article in digest.articles if article.image], ["https://example.com/j.png"])

    def test_bot_sends_cover_with_app_button(self):
        asyncio.run(self.bot_digest())

    async def bot_digest(self):
        url = "https://feedwise.example/app"
        subscribers = SubscriberRepository(self.database)
        with_app = FeedwiseBot(TOKEN, self.service, subscribers, RULE, "week", 60, web_settings=WebSettings(url=url))
        with_app.bot.session = FakeSession()
        await with_app.dispatcher.feed_update(with_app.bot, message_update("/digest", chat_id=1))
        (photo,) = with_app.bot.session.sent("SendPhoto")
        self.assertIn("3 новини", photo["caption"])
        self.assertEqual(photo["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"], url)

        text_only = FeedwiseBot(TOKEN, self.service, subscribers, RULE, "week", 60)
        text_only.bot.session = FakeSession()
        await text_only.dispatcher.feed_update(text_only.bot, message_update("/digest", chat_id=2))
        digest = "\n".join(text_only.bot.session.texts())
        self.assertIn("Вийшов Python 3.15", digest)
        self.assertIn("також на", digest)
        self.assertNotIn("Зарплати", digest)
        for text in text_only.bot.session.texts():
            self.assertEqual(html_errors(text), [])

    def test_works_offline_from_cache(self):
        self.http.shutdown()
        self.http.server_close()
        result = self.service.refresh()
        self.assertEqual(result.per_source["DOU"], 3)
        self.assertIn("збережених", result.notes["DOU"])
        digest, _ = self.service.build_digest(RULE, self.service.recent("week"), "week")
        self.assertEqual(digest.total, 3)


if __name__ == "__main__":
    unittest.main()

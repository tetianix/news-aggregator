import hashlib
import hmac
import json
import time
import unittest
from unittest import mock
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from aiohttp.test_utils import TestClient, TestServer

from app.cache.database import Database
from app.cache.stats import DeliveryRecord, StatsRepository
from app.cache.users import SubscriberRepository
from app.config import PERIOD_LABELS
from app.digest.digest import DigestBuilder
from app.filters.rule_parser import RuleParser
from app.models.article import Article
from app.web.login import LocalLogin, LoginError, TelegramLogin
from app.web.server import INIT_HEADER, MiniAppServer

TOKEN = "123456:test-token"
NOW = datetime.now(timezone.utc)


def signed(user_id=42, age=timedelta(0), token=TOKEN):
    fields = {
        "auth_date": str(int(time.time() - age.total_seconds())),
        "query_id": "AAH",
        "user": json.dumps({"id": user_id, "first_name": "Таня"}, ensure_ascii=False),
    }
    check = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


def news(title, source, hours, image="", tags=None):
    return Article(id=title, title=title, link=f"https://example.com/{hours}", author="", source=source,
                   published=NOW - timedelta(hours=hours), text="текст " * 80, image=image, tags=tags or [])


ARTICLES = [
    news("Вийшов Python 3.15", "DOU", 1, "https://example.com/p.png", ["python"]),
    news("Python і веб", "AIN.UA", 2, "http://example.com/insecure.png"),
    news("Rust у ядрі", "DOU", 3),
]


class FakeService:
    def __init__(self, database):
        self.stats = StatsRepository(database)

    def recent(self, period, sources=None):
        return ARTICLES

    def build_digest(self, rule, articles, period="", group_by="source"):
        RuleParser().parse(rule)
        return DigestBuilder().build(articles, rule, 1, PERIOD_LABELS.get(period, ""), group_by), None


class TelegramLoginTest(unittest.TestCase):
    def setUp(self):
        self.login = TelegramLogin(TOKEN)

    def test_accepts_signed_data(self):
        visitor = self.login.visitor(signed())
        self.assertEqual((visitor.chat_id, visitor.name), (42, "Таня"))

    def test_rejects_changed_user(self):
        data = signed().replace("42", "43")
        with self.assertRaises(LoginError):
            self.login.visitor(data)

    def test_rejects_other_bot_and_old_data(self):
        with self.assertRaises(LoginError):
            self.login.visitor(signed(token="999:other"))
        with self.assertRaisesRegex(LoginError, "застаріли"):
            self.login.visitor(signed(age=timedelta(days=2)))
        with self.assertRaises(LoginError):
            self.login.visitor(signed(user_id=2 ** 60))
        with self.assertRaisesRegex(LoginError, "майбутнього"):
            self.login.visitor(signed(age=-timedelta(hours=1)))
        with self.assertRaisesRegex(LoginError, "через бота"):
            self.login.visitor("")


class MiniAppApiTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.database = Database(":memory:")
        self.subscribers = SubscriberRepository(self.database)
        self.sent = []
        self.result = True
        self.service = FakeService(self.database)
        server = MiniAppServer(self.service, self.subscribers, TelegramLogin(TOKEN), "python", "day", self.send)
        self.client = TestClient(TestServer(server.application()))
        await self.client.start_server()
        self.headers = {INIT_HEADER: signed()}

    async def asyncTearDown(self):
        await self.client.close()
        self.database.close()

    async def send(self, subscriber):
        self.sent.append(subscriber.chat_id)
        return self.result

    async def test_requires_telegram_login(self):
        response = await self.client.get("/api/digest")
        self.assertEqual(response.status, 401)
        self.assertIn("через бота", (await response.json())["error"])

    async def test_digest_is_numbered_and_grouped(self):
        response = await self.client.get("/api/digest?period=week", headers=self.headers)
        data = await response.json()
        self.assertEqual(response.status, 200)
        self.assertEqual([group["title"] for group in data["groups"]], ["DOU", "AIN.UA"])
        numbers = [item["number"] for group in data["groups"] for item in group["articles"]]
        self.assertEqual(numbers, [1, 2, 3])
        first = data["groups"][0]["articles"][0]
        self.assertEqual(first["image"], "https://example.com/p.png")
        self.assertEqual(data["groups"][1]["articles"][0]["image"], "")
        self.assertTrue(first["snippet"].endswith("…"))
        self.assertEqual(first["content"], ARTICLES[0].text.strip() + "…")
        self.assertTrue(first["partial"])
        self.assertEqual((data["period_key"], data["duplicates"], data["can_send"]), ("week", 1, True))
        self.assertEqual(self.subscribers.get(42).name, "Таня")

    async def test_reading_text_is_cut_at_a_paragraph(self):
        from app.web.payload import READING, reading
        long = news("Довга", "DOU", 1)
        long.content = "\n\n".join(["абзац " * 100] * 30)
        text = reading(long)
        self.assertLessEqual(len(text), READING + 3)
        self.assertTrue(text.endswith("\n\n…"))
        self.assertNotIn("абзац а", text[-10:])

    async def test_short_text_is_marked_as_partial(self):
        from app.web.payload import reading_payload
        cases = [
            ("Реліз вийшов, ось головне [&hellip;]", "Реліз вийшов, ось головне…", True),
            ("Лише короткий опис.", "Лише короткий опис…", True),
            ("Повний абзац статті. " * 60, ("Повний абзац статті. " * 60).strip(), False),
        ]
        for content, shown, partial in cases:
            with self.subTest(content=content[:20]):
                article = news("Новина", "DOU", 1)
                article.content = content
                self.assertEqual(reading_payload(article), {"content": shown, "partial": partial})

    async def test_feed_footer_links_are_not_shown(self):
        from app.web.payload import reading_payload
        body = ("Перший абзац статті. " * 40).strip()
        cases = [
            (f"{body}\n\nRead full article\n\nComments", body),
            (f"{body}\n\nThe post Реліз appeared first on DOU.", body),
            (f"{body}\n\n12 comments", body),
            (f"{body}\n\nVia the new API developers can now publish feeds in two formats at once.",
             f"{body}\n\nVia the new API developers can now publish feeds in two formats at once."),
        ]
        for content, shown in cases:
            with self.subTest(content=content[-20:]):
                article = news("Новина", "DOU", 1)
                article.content = content
                self.assertEqual(reading_payload(article)["content"], shown)

    async def test_rejects_unknown_period(self):
        response = await self.client.get("/api/digest?period=month", headers=self.headers)
        self.assertEqual(response.status, 400)

    async def test_saves_only_valid_rule(self):
        bad = await self.client.post("/api/rule", json={"rule": "python AND ("}, headers=self.headers)
        self.assertEqual(bad.status, 400)
        self.assertIn("Помилка в правилі", (await bad.json())["error"])
        good = await self.client.post("/api/rule", json={"rule": "rust OR go"}, headers=self.headers)
        self.assertEqual(good.status, 200)
        self.assertEqual(self.subscribers.get(42).rule, "rust OR go")
        multiline = await self.client.post("/api/rule", json={"rule": "rust\nOR go"}, headers=self.headers)
        self.assertEqual(multiline.status, 400)

    async def test_stats_and_send(self):
        empty = await (await self.client.get("/api/stats", headers=self.headers)).json()
        self.assertEqual(empty["digests"], 0)
        self.service.stats.record_delivery(42, DeliveryRecord(considered=40, articles=4, duplicates=2,
                                                              per_source={"DOU": 3, "AIN.UA": 1},
                                                              words={"python": 3}, first_sources={"DOU": 1}))
        stats = await (await self.client.get("/api/stats", headers=self.headers)).json()
        self.assertEqual((stats["digests"], stats["articles"], stats["rising_word"]), (1, 4, "python"))
        self.assertEqual(stats["per_source"][0], ["DOU", 3])
        self.assertEqual(len(stats["daily"]), 7)
        response = await self.client.post("/api/send", headers=self.headers)
        self.assertEqual(response.status, 200)
        self.assertEqual(self.sent, [42])
        again = await self.client.post("/api/send", headers=self.headers)
        self.assertEqual(again.status, 429)
        self.assertEqual(self.sent, [42])

    async def test_send_pause_is_per_user_and_ends(self):
        self.assertEqual((await self.client.post("/api/send", headers=self.headers)).status, 200)
        other = {INIT_HEADER: signed(user_id=43)}
        self.assertEqual((await self.client.post("/api/send", headers=other)).status, 200)
        with mock.patch("app.web.server.SEND_PAUSE", 0):
            self.assertEqual((await self.client.post("/api/send", headers=self.headers)).status, 200)
        self.assertEqual(self.sent, [42, 43, 42])

    async def test_failed_send_does_not_start_pause(self):
        self.result = False
        failed = await self.client.post("/api/send", headers=self.headers)
        self.assertEqual(failed.status, 422)
        self.result = True
        self.assertEqual((await self.client.post("/api/send", headers=self.headers)).status, 200)
        big = await self.client.post("/api/rule", data="x" * 20000, headers=self.headers)
        self.assertEqual(big.status, 413)
        self.assertIn("завеликий", (await big.json())["error"])

    async def test_page_is_served(self):
        response = await self.client.get("/")
        self.assertEqual(response.status, 200)
        self.assertIn("telegram-web-app.js", await response.text())
        font = await self.client.get("/fonts/Montserrat-Bold.ttf")
        self.assertEqual(font.status, 200)


class LocalLoginTest(unittest.IsolatedAsyncioTestCase):
    async def test_local_mode_cannot_send(self):
        database = Database(":memory:")
        server = MiniAppServer(FakeService(database), SubscriberRepository(database), LocalLogin(), "python", "day")
        async with TestClient(TestServer(server.application())) as client:
            digest = await client.get("/api/digest")
            self.assertEqual(digest.status, 200)
            self.assertFalse((await digest.json())["can_send"])
            self.assertEqual((await client.post("/api/send")).status, 409)
        database.close()


if __name__ == "__main__":
    unittest.main()

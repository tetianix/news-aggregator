import asyncio
import contextlib
import socket
import unittest
import urllib.request
from datetime import datetime, timedelta, timezone
from unittest import mock

from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.methods import SendMessage
from aiogram.types import Chat, InaccessibleMessage

from app.bot.bot import BUTTONS, FeedwiseBot
from app.bridge.cpp_rule_client import RuleServerError
from app.cache.database import ArticleRepository, Database
from app.cache.users import Subscriber, SubscriberRepository
from app.config import WebSettings, config_from_dict
from app.models.article import Article
from app.service import NewsService
from tests.telegram_fake import FakeSession, callback_update, html_errors, message_update

TOKEN = "123456:" + "A" * 35
APP_URL = "https://feedwise.example.com/app"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def bad_request(text: str) -> TelegramBadRequest:
    return TelegramBadRequest(method=SendMessage(chat_id=7, text="x"), message=text)
SOURCES = ["DOU", "Українська правда"]


def words(article: Article) -> set:
    return set(f"{article.title} {article.text}".lower().replace(",", " ").split())


def evaluate(node: dict, article: Article) -> bool:
    kind = node["type"]
    if kind == "and":
        return all(evaluate(child, article) for child in node["rules"])
    if kind == "or":
        return any(evaluate(child, article) for child in node["rules"])
    if kind == "not":
        return not evaluate(node["rule"], article)
    if kind == "keyword":
        return node["value"] in words(article)
    if kind == "source":
        return article.source.lower() == node["value"]
    return True


class KeywordClient:
    def __init__(self):
        self.broken = False

    def filter(self, articles, rule):
        if self.broken:
            raise RuleServerError("C++-сервер не відповідає")
        return [article for article in articles if evaluate(rule, article)]

    def deduplicate(self, articles, shingle_size, threshold):
        return [[article] for article in articles]


class BotFlowTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.database = Database(":memory:")
        moment = datetime.now(timezone.utc)
        ArticleRepository(self.database).save([
            Article(id=str(index), title=title, link=f"https://example.com/{index}", author="", source=source,
                    published=moment - timedelta(hours=index + 1), text=text)
            for index, (source, title, text) in enumerate([
                ("DOU", "Python 3.15 & <нові> можливості", "python реліз"),
                ("Українська правда", "Rust у ядрі Linux", "rust новини"),
                ("DOU", "Вибори і політика", "python політика"),
            ])
        ])
        config = config_from_dict({"sources": [{"name": name, "type": "rss", "url": "http://127.0.0.1:1/x"}
                                               for name in SOURCES]})
        self.client = KeywordClient()
        self.service = NewsService(config, self.database, self.client)
        self.subscribers = SubscriberRepository(self.database)
        self.feedwise = self.make_bot()
        self.session = self.feedwise.bot.session

    def make_bot(self, **options) -> FeedwiseBot:
        feedwise = FeedwiseBot(TOKEN, self.service, self.subscribers, "python", "day", 60, **options)
        feedwise.bot.session = FakeSession()
        return feedwise

    async def asyncTearDown(self):
        self.database.close()

    async def send(self, update) -> FakeSession:
        self.session.requests.clear()
        await self.feedwise.dispatcher.feed_update(self.feedwise.bot, update)
        return self.session

    def assert_valid_html(self):
        for text in self.session.texts():
            self.assertEqual(html_errors(text), [], text)

    async def test_start_settings_and_menu_send_valid_html(self):
        session = await self.send(message_update("/start", first_name="<b>&Ann"))
        welcome = session.sent("SendMessage")[0]
        self.assertIn("Привіт, &lt;b&gt;&amp;Ann!", welcome["text"])
        self.assertIn("keyboard", welcome["reply_markup"])
        self.assert_valid_html()

        session = await self.send(message_update("/settings"))
        settings = session.sent("SendMessage")[0]
        self.assertIn("<blockquote>+ python</blockquote>", settings["text"])
        labels = [button["text"] for row in settings["reply_markup"]["inline_keyboard"] for button in row]
        self.assertIn("🔗 Сайти: усі 2", labels)
        self.assert_valid_html()

        for choice in ("rule", "sources", "period", "group", "time"):
            with self.subTest(choice=choice):
                session = await self.send(callback_update(f"menu:{choice}"))
                self.assertEqual(len(session.sent("SendMessage")), 1)
                self.assertEqual(len(session.sent("AnswerCallbackQuery")), 1)
                self.assert_valid_html()

    async def test_rule_command(self):
        await self.send(message_update("/start"))
        session = await self.send(message_update("/rule python or rust and not політика"))
        self.assertEqual(self.subscribers.get(100).rule, "python or rust and not політика")
        self.assertIn("− політика", session.sent("SendMessage")[0]["text"])
        self.assert_valid_html()

        for text, answer in [("/rule " + "x" * 301, "задовге"), ("/rule (python", "помилка"), ("/rule a\u2028b", "один рядок"),
                             ("/rule foo:bar", "Невідоме поле"), ("/rule <b>", "")]:
            with self.subTest(text=text[:20]):
                session = await self.send(message_update(text))
                self.assertIn(answer, session.sent("SendMessage")[0]["text"])
                self.assert_valid_html()
        self.assertEqual(self.subscribers.get(100).rule, "<b>")

    async def test_callbacks_check_their_data(self):
        await self.send(message_update("/start"))
        session = await self.send(callback_update("src:99"))
        self.assertTrue(session.sent("AnswerCallbackQuery")[0]["show_alert"])
        self.assertEqual(self.subscribers.get(100).sources, [])

        session = await self.send(callback_update("src:0"))
        self.assertEqual(self.subscribers.get(100).sources, ["Українська правда"])
        self.assertEqual(len(session.sent("EditMessageReplyMarkup")), 1)

        await self.send(callback_update("period:zzz"))
        self.assertEqual(self.subscribers.get(100).period, "day")
        await self.send(callback_update("group:topic"))
        self.assertEqual(self.subscribers.get(100).group_by, "topic")

        old = InaccessibleMessage(chat=Chat(id=555, type="private"), message_id=1)
        session = await self.send(callback_update("period:week", chat_id=555, first_name="Оля", message=old))
        stranger = self.subscribers.get(555)
        self.assertEqual((stranger.name, stranger.period), ("Оля", "week"))
        self.assertEqual(session.sent("EditMessageReplyMarkup"), [])

    async def test_digest_command_respects_rule_and_stop(self):
        await self.send(message_update("/start"))
        scheduled_before = self.subscribers.get(100).last_sent_at
        session = await self.send(message_update("/digest"))
        self.assertEqual(self.subscribers.get(100).last_sent_at, scheduled_before)
        digest = "\n".join(session.texts())
        self.assertIn("Python 3.15 &amp; &lt;нові&gt; можливості", digest)
        self.assertNotIn("Rust", digest)
        self.assert_valid_html()

        await self.send(message_update("/stop"))
        session = await self.send(message_update("/digest"))
        self.assertIn("Підписку зупинено", session.texts()[0])

    async def test_empty_digest_explains_what_to_do(self):
        await self.send(message_update("/start"))
        await self.send(message_update("/rule rebecca yarros"))
        session = await self.send(message_update("/digest"))
        self.assertEqual(session.sent("SendPhoto"), [])
        answer = session.texts()[-1]
        for part in ("За день за твоїм правилом нічого не знайшлося", "+\u00a0rebecca", "/period", "OR", "/rule"):
            self.assertIn(part, answer)
        self.assert_valid_html()

        await self.send(message_update("/rule python OR rebecca"))
        await self.send(callback_update("period:week"))
        await self.send(message_update("/rule rebecca OR yarros"))
        answer = (await self.send(message_update("/digest"))).texts()[-1]
        self.assertIn("За тиждень", answer)
        self.assertNotIn("/period", answer)
        self.assertNotIn("лапки", answer)

    async def test_empty_scheduled_digest_is_skipped(self):
        self.subscribers.save(Subscriber(chat_id=7, rule="rebecca"))
        self.session.requests.clear()
        await self.feedwise._deliver_due()
        self.assertEqual(self.session.requests, [])
        self.assertIsNotNone(self.subscribers.get(7).last_sent_at)

    async def test_scheduled_delivery_sends_once(self):
        self.subscribers.save(Subscriber(chat_id=7, rule="rust"))
        self.session.requests.clear()
        await self.feedwise._deliver_due()
        self.assertIn("Rust у ядрі Linux", "\n".join(self.session.texts()))
        self.session.requests.clear()
        await self.feedwise._deliver_due()
        self.assertEqual(self.session.requests, [])

    async def test_broken_rule_server_reports_once(self):
        self.subscribers.save(Subscriber(chat_id=7, rule="rust"))
        self.client.broken = True
        for _ in range(3):
            await self.feedwise._deliver_due()
        errors = [text for text in self.session.texts() if "Не вдалося зібрати" in text]
        self.assertEqual(len(errors), 1)

    async def test_blocked_user_is_unsubscribed(self):
        self.subscribers.save(Subscriber(chat_id=7, rule="rust"))
        self.session.failures["SendMessage"] = TelegramForbiddenError(
            method=SendMessage(chat_id=7, text="x"), message="Forbidden: bot was blocked by the user")
        await self.feedwise._deliver_due()
        self.assertFalse(self.subscribers.get(7).active)

    async def test_stop_during_digest_is_not_lost(self):
        await self.send(message_update("/start"))
        stale = self.subscribers.get(100)
        await self.send(message_update("/stop"))
        await self.send(message_update("/rule rust"))
        await self.feedwise._send_digest(stale, scheduled=True)
        saved = self.subscribers.get(100)
        self.assertEqual((saved.active, saved.rule), (False, "rust"))
        self.assertIsNotNone(saved.last_sent_at)

    async def test_commands_and_buttons_answer(self):
        await self.send(message_update("/start"))
        cases = [
            ("/help", "/rule"),
            (BUTTONS["help"], "/rule"),
            (BUTTONS["settings"], "python"),
            ("/sources", "сайт"),
            ("/period", ""),
            ("/group", ""),
            ("/time", ""),
            ("якийсь текст", "/rule"),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                session = await self.send(message_update(text))
                answer = session.sent("SendMessage")[0]
                self.assertIn(expected.lower(), answer["text"].lower())
                self.assert_valid_html()

        session = await self.send(message_update("/sources"))
        buttons = [button["callback_data"] for row in session.sent("SendMessage")[0]["reply_markup"]["inline_keyboard"] for button in row]
        self.assertEqual(buttons, ["src:0", "src:1", "src:all"])
        session = await self.send(message_update("/group"))
        labels = [button["text"] for row in session.sent("SendMessage")[0]["reply_markup"]["inline_keyboard"] for button in row]
        self.assertTrue(any(label.startswith("✅") for label in labels))

    async def test_time_command_validates_and_saves(self):
        await self.send(message_update("/start"))
        session = await self.send(message_update("/time 08:30"))
        self.assertIn("о 08:30", session.texts()[0])
        self.assertEqual(self.subscribers.get(100).send_time, "08:30")

        session = await self.send(message_update("/time 25:99"))
        self.assertIn("Не вийшло", session.texts()[0])
        self.assertEqual(self.subscribers.get(100).send_time, "08:30")

        session = await self.send(message_update("/time off"))
        self.assertIn("у будь-який час", session.texts()[0])
        self.assertFalse(self.subscribers.get(100).send_time)

    async def test_sources_all_resets_choice(self):
        await self.send(message_update("/start"))
        await self.send(callback_update("src:0"))
        self.assertEqual(self.subscribers.get(100).sources, ["Українська правда"])
        await self.send(callback_update("src:all"))
        self.assertEqual(self.subscribers.get(100).sources, [])

    async def test_stats_sends_cards_only_after_digest(self):
        await self.send(message_update("/start"))
        session = await self.send(message_update("/stats"))
        self.assertEqual(len(session.sent("SendMessage")), 1)
        self.assertEqual(session.sent("SendMediaGroup"), [])
        self.assert_valid_html()

        await self.send(message_update("/digest"))
        session = await self.send(message_update(BUTTONS["stats"]))
        media = session.sent("SendMediaGroup")
        self.assertEqual(len(media), 1)
        self.assertGreaterEqual(len(media[0]["media"]), 1)
        self.assert_valid_html()

    async def test_start_and_digest_offer_app_when_url_is_set(self):
        self.feedwise = self.make_bot(web_settings=WebSettings(url=APP_URL, port=free_port()))
        self.session = self.feedwise.bot.session
        session = await self.send(message_update("/start"))
        answers = session.sent("SendMessage")
        self.assertEqual(len(answers), 2)
        button = answers[1]["reply_markup"]["inline_keyboard"][0][0]
        self.assertEqual(button["web_app"]["url"], APP_URL)

        session = await self.send(message_update("/digest"))
        photo = session.sent("SendPhoto")
        self.assertEqual(len(photo), 1)
        self.assertEqual(photo[0]["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"], APP_URL)
        self.assert_valid_html()

    async def test_delivery_errors_keep_schedule(self):
        cases = [
            (bad_request("Bad Request: chat not found"), False),
            (bad_request("Bad Request: message is too long"), True),
            (RuntimeError("мережа впала"), True),
        ]
        for error, stays_active in cases:
            with self.subTest(error=str(error)):
                self.subscribers.save(Subscriber(chat_id=7, rule="rust"))
                self.session.failures["SendMessage"] = error
                with self.assertLogs("feedwise", "WARNING") if stays_active else contextlib.nullcontext():
                    await self.feedwise._deliver_due()
                saved = self.subscribers.get(7)
                self.assertEqual(saved.active, stays_active)
                if stays_active:
                    self.assertIsNotNone(saved.last_sent_at)
                    self.assertFalse(saved.is_due(datetime.now(timezone.utc), timezone.utc))
                self.session.failures.clear()

    async def test_update_loop_survives_errors_and_delivers(self):
        self.subscribers.save(Subscriber(chat_id=7, rule="rust"))
        ticks = []

        def tick():
            ticks.append(1)
            raise RuntimeError("конфіг зламано")

        def refresh():
            raise RuntimeError("сайти недоступні")

        self.feedwise._on_tick = tick
        self.service.refresh = refresh
        with mock.patch("app.bot.bot.asyncio.sleep", side_effect=asyncio.CancelledError), \
                self.assertLogs("feedwise", "ERROR") as logs:
            with self.assertRaises(asyncio.CancelledError):
                await self.feedwise._update_loop()
        self.assertEqual(ticks, [1])
        self.assertTrue(any("конфіг" in line for line in logs.output))
        self.assertTrue(any("оновлення" in line for line in logs.output))
        self.assertIn("Rust у ядрі Linux", "\n".join(self.session.texts()))

    async def test_run_starts_mini_app_and_cleans_up(self):
        port = free_port()
        self.feedwise = self.make_bot(web_settings=WebSettings(url=APP_URL, port=port))
        session = self.feedwise.bot.session
        seen = {}

        async def polling(bot):
            url = f"http://127.0.0.1:{port}/"
            seen["status"] = await asyncio.to_thread(lambda: urllib.request.urlopen(url, timeout=5).status)

        self.feedwise.dispatcher.start_polling = polling
        self.feedwise._update_loop = asyncio.Event().wait
        await self.feedwise.run()
        self.assertEqual(seen["status"], 200)
        names = [name for name, _ in session.requests]
        self.assertIn("SetMyCommands", names)
        self.assertIn("SetChatMenuButton", names)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", port))

    async def test_busy_port_does_not_stop_the_bot(self):
        with socket.socket() as busy:
            busy.bind(("127.0.0.1", 0))
            busy.listen()
            port = busy.getsockname()[1]
            self.feedwise = self.make_bot(web_settings=WebSettings(url=APP_URL, port=port))
            with self.assertLogs("feedwise", "WARNING") as logs:
                runner = await self.feedwise._start_web()
        self.assertIsNone(runner)
        self.assertIn("не запущено", logs.output[0])
        self.assertEqual(self.feedwise.bot.session.requests, [])

    async def test_without_web_settings_nothing_is_started(self):
        self.assertIsNone(await self.feedwise._start_web())


if __name__ == "__main__":
    unittest.main()

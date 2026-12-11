import unittest
from datetime import datetime, timedelta, timezone

from aiogram.exceptions import TelegramForbiddenError
from aiogram.methods import SendMessage
from aiogram.types import Chat, InaccessibleMessage

from app.bot.bot import FeedwiseBot
from app.bridge.cpp_rule_client import RuleServerError
from app.cache.database import ArticleRepository, Database
from app.cache.users import Subscriber, SubscriberRepository
from app.config import config_from_dict
from app.models.article import Article
from app.service import NewsService
from tests.telegram_fake import FakeSession, callback_update, html_errors, message_update

TOKEN = "123456:" + "A" * 35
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
        self.feedwise = FeedwiseBot(TOKEN, self.service, self.subscribers, "python", "day", 60)
        self.session = FakeSession()
        self.feedwise.bot.session = self.session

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


if __name__ == "__main__":
    unittest.main()

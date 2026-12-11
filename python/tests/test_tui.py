import asyncio
import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from app.cache.database import ArticleRepository, Database
from app.config import config_from_dict
from app.models.article import Article
from app.service import NewsService
from app.sources.loader import LoadResult
from app.ui.tui import NewsApp, NewsCard, snippet, when


class FakeRuleClient:
    def filter(self, articles, rule):
        return [article for article in articles if "python" in f"{article.title} {article.text}".lower()]

    def deduplicate(self, articles, shingle_size, threshold):
        return [[article] for article in articles]


def make_service() -> NewsService:
    now = datetime.now(timezone.utc)
    database = Database(":memory:")
    ArticleRepository(database).save([
        Article(id=str(index), title=title, link=f"https://example.com/{index}", author="", source=source,
                published=now - timedelta(hours=index + 1), text="", tags=["python"])
        for index, (source, title) in enumerate([("DOU", "Python 3.15"), ("AIN.UA", "Новини ринку"), ("Mezha", "Python і веб")])
    ])
    return NewsService(config_from_dict({}), database, FakeRuleClient())


class TitleClient:
    def filter(self, articles, rule):
        if "rust" in str(rule).lower():
            return []
        return [article for article in articles if "python" in article.title.lower()]

    def deduplicate(self, articles, shingle_size, threshold):
        groups = {}
        for article in articles:
            groups.setdefault(article.title.lower(), []).append(article)
        return list(groups.values())


def busy_service() -> NewsService:
    now = datetime.now(timezone.utc)
    database = Database(":memory:")
    ArticleRepository(database).save([
        Article(id="1", title="Python 3.15", link="https://example.com/1", author="Оля", source="DOU",
                published=now - timedelta(hours=1), text="Новий реліз з JIT", tags=["python", "реліз"]),
        Article(id="2", title="Python 3.15", link="https://example.com/2", author="", source="AIN.UA",
                published=now - timedelta(hours=2), text=""),
        Article(id="3", title="Python без посилання", link="", author="", source="Mezha",
                published=now - timedelta(hours=3), text=""),
    ])
    config = config_from_dict({"sources": [{"name": "Зламаний", "type": "rss", "url": "http://127.0.0.1:1/feed"}]})
    return NewsService(config, database, TitleClient())


class WhenTest(unittest.TestCase):
    def test_relative_time(self):
        now = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)
        self.assertEqual(when(now - timedelta(minutes=5), now), "5 хв тому")
        self.assertEqual(when(now - timedelta(hours=3), now), "3 год тому")
        self.assertTrue(when(now - timedelta(hours=30), now).startswith("вчора"))
        self.assertEqual(when(None, now), "")
        self.assertEqual(when(now, now), "щойно")
        self.assertEqual(when(datetime(2026, 12, 11, 11, 50), now), "10 хв тому")
        self.assertRegex(when(now - timedelta(days=5), now), r"^\d\d\.\d\d \d\d:\d\d$")

    def test_snippet_cuts_on_word(self):
        self.assertEqual(snippet("коротко"), "коротко")
        long = "слово " * 60
        cut = snippet(long)
        self.assertTrue(cut.endswith("слово…"))
        self.assertLessEqual(len(cut), 201)


class NewsCardTest(unittest.TestCase):
    def test_expanded_card_shows_details(self):
        article = Article(id="1", title="Python 3.15", link="", author="Оля", source="DOU", published=None,
                          text="Новий реліз з JIT", tags=["python", "реліз"], also_in=["AIN.UA"])
        short = NewsCard._render_card(article, "DOU", False).plain
        full = NewsCard._render_card(article, "DOU", True).plain
        self.assertIn("+1", short)
        self.assertNotIn("Оля", short)
        for part in ("Оля", "також на AIN.UA", "Новий реліз з JIT", "#python  #реліз"):
            self.assertIn(part, full)


class NewsAppTest(unittest.TestCase):
    def test_feed_digest_tabs_and_open(self):
        opened = []

        async def scenario():
            app = NewsApp(make_service(), "python", "week")
            app.open_url = lambda url, new_tab=True: opened.append(url)
            async with app.run_test(size=(120, 40)) as pilot:
                await pilot.pause()
                self.assertEqual(len(app.query(NewsCard)), 3)
                self.assertIsInstance(app.focused, NewsCard)
                await pilot.press("d")
                await pilot.pause(0.5)
                self.assertEqual(len(app.query(NewsCard)), 2)
                await pilot.press("down", "enter")
                self.assertEqual(opened, ["https://example.com/2"])
                await pilot.press("3")
                self.assertEqual(app.query_one("TabbedContent").active, "stats-tab")
                await pilot.press("1")
                await pilot.pause()
                self.assertEqual(app.query_one("TabbedContent").active, "feed-tab")

        asyncio.run(scenario())


class NewsAppActionsTest(unittest.TestCase):
    def test_actions_and_errors(self):
        opened, notes = [], []

        async def scenario():
            app = NewsApp(busy_service(), "python AND NOT source:Mezha", "day", refresh_minutes=5)
            app.open_url = lambda url, new_tab=True: opened.append(url)
            app.notify = lambda message, **options: notes.append(message)
            async with app.run_test(size=(120, 40)) as pilot:
                await pilot.pause()
                self.assertIn("− сайт Mezha", str(app.query_one("#chips").render()))
                cards = list(app.query(NewsCard))
                self.assertEqual(len(cards), 3)

                await pilot.click(cards[1])
                self.assertIs(app.focused, cards[1])
                await pilot.click(cards[0], times=2)
                await pilot.pause()
                self.assertEqual(opened, ["https://example.com/1"])
                cards[2].focus()
                await pilot.press("enter")
                self.assertEqual(opened, ["https://example.com/1"])

                await pilot.press("t")
                self.assertIn("Спочатку збери дайджест", notes[-1])
                await pilot.press("p", "g")
                self.assertIn("за тиждень", notes[-2])
                self.assertIn("за темами", notes[-1])
                self.assertIn("за темами", str(app.query_one("#summary").render()))

                await pilot.press("d")
                await pilot.pause(0.5)
                feed = list(app.query(NewsCard))
                self.assertEqual(len(feed), 2)
                self.assertEqual(feed[0].article.also_in, ["AIN.UA"])
                self.assertIn("дублікатів 1", str(app.query_one("#summary").render()))

                with mock.patch.dict(os.environ, {}, clear=True):
                    await pilot.press("t")
                self.assertIn("Telegram не налаштовано", notes[-1])
                env = {"TELEGRAM_BOT_TOKEN": "123:abc", "TELEGRAM_CHAT_ID": "42"}
                with mock.patch.dict(os.environ, env), \
                        mock.patch("app.delivery.telegram_channel.TelegramChannel.deliver", new=mock.AsyncMock()) as deliver:
                    await pilot.press("t")
                    await pilot.pause(0.3)
                self.assertEqual(deliver.await_count, 1)
                self.assertEqual(notes[-1], "Дайджест надіслано в Telegram")
                with mock.patch.dict(os.environ, env), \
                        mock.patch("app.delivery.telegram_channel.TelegramChannel.deliver",
                                   new=mock.AsyncMock(side_effect=RuntimeError("немає мережі"))):
                    await pilot.press("t")
                    await pilot.pause(0.3)
                self.assertIn("немає мережі", notes[-1])

                await pilot.press("2")
                await pilot.pause()
                digest_list = app.query_one("#digest-list")
                self.assertIs(app.focused, digest_list)
                await pilot.press("down")
                app.action_open_link()
                await pilot.pause()
                self.assertEqual(opened[-1], "https://example.com/1")

                await pilot.press("s")
                await pilot.pause()
                self.assertEqual(app.query_one("TabbedContent").active, "stats-tab")
                stats = str(app.query_one("#stats").render())
                self.assertIn("Звідки новини в дайджесті", stats)
                self.assertIn("Прибрано дублікатів: 1", stats)
                app.action_open_link()
                self.assertIn("Вибери новину", notes[-1])

                await pilot.press("r")
                await app.workers.wait_for_complete()
                await pilot.pause()
                self.assertTrue(any("Зламаний" in note for note in notes))
                self.assertIn("Зламаний не відповідав 1", str(app.query_one("#stats").render()))

                app._after_refresh(LoadResult(notes={"DOU": "стрічка не змінилась"}, seconds=0.1))
                self.assertIn("DOU: стрічка не змінилась", notes)

                await pilot.press("1")
                await pilot.pause()
                rule = app.query_one("#rule")
                rule.focus()
                await pilot.pause()
                count = len(opened)
                app.action_open_link()
                self.assertIs(app.focused, rule)
                self.assertEqual(len(opened), count)
                rule.value = "(python"
                await pilot.press("enter")
                await app.workers.wait_for_complete()
                await pilot.pause()
                self.assertEqual(notes[-1], "Правило обривається")

                rule.value = "rust"
                rule.focus()
                await pilot.pause()
                await pilot.press("enter")
                await app.workers.wait_for_complete()
                await pilot.pause()
                self.assertEqual(list(app.query(NewsCard)), [])
                self.assertIn("порожньо", str(app.query_one("#feed").query_one("Static").render()))
                app.action_move(1)
                self.assertNotIsInstance(app.focused, NewsCard)
                await pilot.press("2")
                await pilot.pause()
                options = app.query_one("#digest-list")
                self.assertEqual(options.option_count, 1)

        asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()

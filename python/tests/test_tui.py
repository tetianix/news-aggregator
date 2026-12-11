import asyncio
import unittest
from datetime import datetime, timedelta, timezone

from app.cache.database import ArticleRepository, Database
from app.config import config_from_dict
from app.models.article import Article
from app.service import NewsService
from app.ui.tui import NewsApp, NewsCard, when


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


class WhenTest(unittest.TestCase):
    def test_relative_time(self):
        now = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)
        self.assertEqual(when(now - timedelta(minutes=5), now), "5 хв тому")
        self.assertEqual(when(now - timedelta(hours=3), now), "3 год тому")
        self.assertTrue(when(now - timedelta(hours=30), now).startswith("вчора"))
        self.assertEqual(when(None, now), "")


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


if __name__ == "__main__":
    unittest.main()

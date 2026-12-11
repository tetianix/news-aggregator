import unittest
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.cache.cached_source import CachedSource
from app.cache.database import ArticleRepository, Database
from app.cache.stats import DeliveryRecord, StatsRepository
from app.cache.users import Subscriber, SubscriberRepository
from app.models.article import Article
from app.sources.base import FeedSource, SourceError


def article(source: str, number: int, days_ago: int = 0) -> Article:
    return Article(
        id=f"{source}-{number}", title=f"Новина {number}", link=f"https://x/{number}", author="",
        published=datetime.now(timezone.utc) - timedelta(days=days_ago), source=source, text="текст",
        image="https://x/img.jpg", tags=["python"],
    )


class FakeSource(FeedSource):
    def __init__(self, articles):
        self.articles = articles
        self.online = True

    @property
    def name(self) -> str:
        return "DOU"

    def fetch(self):
        if not self.online:
            raise SourceError("немає з'єднання")
        return self.articles


class ArticleRepositoryTest(unittest.TestCase):
    def setUp(self):
        self.repository = ArticleRepository(Database(":memory:"))

    def test_save_and_load_keeps_all_fields(self):
        self.repository.save([article("DOU", 1)])
        (loaded,) = self.repository.by_source("DOU")
        self.assertEqual((loaded.title, loaded.image, loaded.tags), ("Новина 1", "https://x/img.jpg", ["python"]))
        self.assertEqual(loaded.published.tzinfo, timezone.utc)

    def test_save_twice_does_not_duplicate(self):
        self.repository.save([article("DOU", 1)])
        self.repository.save([article("DOU", 1)])
        self.assertEqual(self.repository.count(), 1)

    def test_since_filters_by_period_and_sources(self):
        self.repository.save([article("DOU", 1), article("DOU", 2, days_ago=3), article("AIN.UA", 3)])
        self.assertEqual({a.id for a in self.repository.since(1)}, {"DOU-1", "AIN.UA-3"})
        self.assertEqual({a.id for a in self.repository.since(7, ["DOU"])}, {"DOU-1", "DOU-2"})


class CachedSourceTest(unittest.TestCase):
    def test_saves_online_and_returns_cache_offline(self):
        repository = ArticleRepository(Database(":memory:"))
        inner = FakeSource([article("DOU", 1)])
        source = CachedSource(inner, repository)
        self.assertEqual(len(source.fetch()), 1)
        self.assertEqual(source.status(), "")
        inner.online = False
        self.assertEqual([a.id for a in source.fetch()], ["DOU-1"])
        self.assertIn("збережених", source.status())

    def test_prune_keeps_recent_news(self):
        database = Database(":memory:")
        repository = ArticleRepository(database)
        repository.save([article("DOU", 1), article("DOU", 2)])
        with database.transaction() as connection:
            connection.execute("UPDATE articles SET fetched_at = '2020-01-01T00:00:00+00:00' WHERE id = 'DOU-1'")
        self.assertEqual(repository.prune(), 1)
        self.assertEqual([item.id for item in repository.by_source("DOU")], ["DOU-2"])

    def test_offline_without_cache_raises(self):
        inner = FakeSource([])
        inner.online = False
        with self.assertRaises(SourceError):
            CachedSource(inner, ArticleRepository(Database(":memory:"))).fetch()


class SubscriberTest(unittest.TestCase):
    def test_save_and_update(self):
        repository = SubscriberRepository(Database(":memory:"))
        repository.save(Subscriber(chat_id=1, rule="python", sources=["DOU"], period="week"))
        subscriber = repository.get(1)
        self.assertEqual((subscriber.rule, subscriber.sources, subscriber.period), ("python", ["DOU"], "week"))
        subscriber.active = False
        repository.save(subscriber)
        self.assertEqual(repository.active(), [])

    def test_changes_go_through_methods_that_check_values(self):
        subscriber = Subscriber(chat_id=1, rule="python", active=False)
        moment = datetime(2026, 12, 11, 9, tzinfo=timezone.utc)
        subscriber.subscribe(moment)
        self.assertEqual((subscriber.active, subscriber.last_sent_at), (True, moment))
        subscriber.change_rule("  rust OR go  ")
        subscriber.choose_period("year")
        subscriber.choose_group("topic")
        subscriber.set_send_time("9:05")
        self.assertEqual((subscriber.rule, subscriber.period, subscriber.group_by, subscriber.send_time),
                         ("rust OR go", "day", "topic", "09:05"))
        subscriber.set_send_time("off")
        self.assertEqual(subscriber.send_time, "")
        with self.assertRaises(ValueError):
            subscriber.set_send_time("25:00")
        names = ["DOU", "AIN.UA", "Mezha"]
        subscriber.toggle_source("DOU", names)
        self.assertEqual(subscriber.sources, ["AIN.UA", "Mezha"])
        subscriber.toggle_source("AIN.UA", names)
        subscriber.toggle_source("Mezha", names)
        self.assertEqual(subscriber.sources, [])
        subscriber.toggle_source("Mezha", names)
        subscriber.use_all_sources()
        self.assertEqual(subscriber.sources, [])
        subscriber.unsubscribe()
        self.assertFalse(subscriber.active)

    def test_mark_sent_keeps_newer_changes(self):
        repository = SubscriberRepository(Database(":memory:"))
        repository.save(Subscriber(chat_id=1, rule="python"))
        stale = repository.get(1)
        fresh = repository.get(1)
        fresh.rule, fresh.active = "rust", False
        repository.save(fresh)
        moment = datetime.now(timezone.utc)
        repository.mark_sent(stale.chat_id, moment)
        saved = repository.get(1)
        self.assertEqual((saved.rule, saved.active), ("rust", False))
        self.assertEqual(saved.last_sent_at.replace(microsecond=0), moment.replace(microsecond=0))
        repository.save(Subscriber(chat_id=2, rule="go"))
        repository.deactivate(2)
        self.assertFalse(repository.get(2).active)

    def test_is_due(self):
        moment = datetime.now(timezone.utc)
        self.assertTrue(Subscriber(1, "x").is_due(moment))
        self.assertFalse(Subscriber(1, "x", last_sent_at=moment - timedelta(hours=5)).is_due(moment))
        self.assertTrue(Subscriber(1, "x", last_sent_at=moment - timedelta(hours=25)).is_due(moment))
        self.assertFalse(Subscriber(1, "x", period="week", last_sent_at=moment - timedelta(days=2)).is_due(moment))
        self.assertFalse(Subscriber(1, "x", active=False).is_due(moment))


class StatsTest(unittest.TestCase):
    def test_user_summary(self):
        stats = StatsRepository(Database(":memory:"))
        stats.record_delivery(1, DeliveryRecord(100, 10, 2, {"DOU": 6, "AIN.UA": 4}, {"python": 5, "gemini": 3}, {"AIN.UA": 2}))
        stats.record_delivery(1, DeliveryRecord(80, 5, 1, {"DOU": 5}, {"gemini": 2}, {"DOU": 1}))
        stats.record_delivery(2, DeliveryRecord(50, 50, 0, {}, {}, {}))
        summary = stats.user_summary(1)
        self.assertEqual((summary.digests, summary.considered, summary.articles, summary.duplicates), (2, 180, 15, 3))
        self.assertEqual(summary.per_source[0], ("DOU", 11))
        self.assertEqual(summary.first_sources[0], ("AIN.UA", 2))
        self.assertEqual(summary.filtered_share, 92)
        self.assertEqual(summary.minutes_saved, 27)
        self.assertEqual(summary.daily[-1], 15)
        self.assertIn(summary.rising_word, {"python", "gemini"})

    def test_run_summary(self):
        stats = StatsRepository(Database(":memory:"))
        stats.record_run(2.0, {"DOU": 10}, {"AIN.UA": "немає з'єднання"})
        stats.record_run(1.0, {"DOU": 12, "AIN.UA": 5}, {})
        summary = stats.run_summary()
        self.assertEqual((summary.runs, summary.loaded, summary.seconds), (2, 27, 3.0))
        self.assertEqual(summary.errors, [("AIN.UA", 1)])


if __name__ == "__main__":
    unittest.main()


class ScheduleTest(unittest.TestCase):
    ZONE = ZoneInfo("Europe/Kyiv")

    def local(self, day: int, hour: int, minute: int = 0) -> datetime:
        return datetime(2026, 12, day, hour, minute, tzinfo=self.ZONE)

    def test_weekly_digest_comes_after_exactly_seven_days(self):
        subscriber = Subscriber(1, "x", period="week", send_time="09:00", last_sent_at=self.local(1, 2))
        due = [day for day in range(2, 16) if subscriber.is_due(self.local(day, 9, 1), self.ZONE)]
        self.assertEqual(due[0], 8)

    def test_manual_digest_before_time_skips_scheduled_one(self):
        subscriber = Subscriber(1, "x", send_time="09:00", last_sent_at=self.local(11, 8, 59))
        self.assertFalse(subscriber.is_due(self.local(11, 9, 0), self.ZONE))
        self.assertTrue(subscriber.is_due(self.local(12, 9, 0), self.ZONE))

    def test_no_drift_without_send_time(self):
        subscriber = Subscriber(1, "x", last_sent_at=self.local(10, 10, 1))
        self.assertTrue(subscriber.is_due(self.local(11, 10, 0), self.ZONE))

    def test_daylight_saving_changes(self):
        for moment in (datetime(2026, 3, 29, 4, 0, tzinfo=self.ZONE), datetime(2026, 10, 25, 3, 30, tzinfo=self.ZONE)):
            subscriber = Subscriber(1, "x", send_time="03:30", last_sent_at=moment - timedelta(days=1))
            with self.subTest(moment=moment):
                self.assertTrue(subscriber.is_due(moment, self.ZONE))
                subscriber.last_sent_at = moment
                self.assertFalse(subscriber.is_due(moment + timedelta(hours=1), self.ZONE))


class SendTimeTest(unittest.TestCase):
    def test_parse_time(self):
        from app.cache.users import parse_time
        self.assertEqual(parse_time("9:05"), "09:05")
        for wrong in ("25:00", "9", "09:60", "abc"):
            with self.subTest(wrong=wrong):
                with self.assertRaises(ValueError):
                    parse_time(wrong)

    def test_due_only_after_chosen_time(self):
        morning = datetime(2026, 12, 10, 8, 0, tzinfo=timezone.utc)
        subscriber = Subscriber(1, "x", send_time="09:00", last_sent_at=datetime(2026, 12, 9, 9, 0, tzinfo=timezone.utc))
        self.assertFalse(subscriber.is_due(morning))
        self.assertTrue(subscriber.is_due(morning.replace(hour=9, minute=1)))
        subscriber.last_sent_at = morning.replace(hour=9, minute=1)
        self.assertFalse(subscriber.is_due(morning.replace(hour=15)))

    def test_weekly_with_time(self):
        subscriber = Subscriber(1, "x", period="week", send_time="09:00", last_sent_at=datetime(2026, 12, 8, 9, 0, tzinfo=timezone.utc))
        self.assertFalse(subscriber.is_due(datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)))
        self.assertTrue(subscriber.is_due(datetime(2026, 12, 15, 9, 30, tzinfo=timezone.utc)))


class MigrationTest(unittest.TestCase):
    def test_old_database_gets_new_columns(self):
        import os
        import sqlite3
        import tempfile
        path = os.path.join(tempfile.mkdtemp(), "old.db")
        connection = sqlite3.connect(path)
        connection.execute("CREATE TABLE users (chat_id INTEGER PRIMARY KEY, name TEXT NOT NULL DEFAULT '', rule TEXT NOT NULL, sources TEXT NOT NULL DEFAULT '[]', period TEXT NOT NULL DEFAULT 'day', active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, last_sent_at TEXT)")
        connection.execute("INSERT INTO users (chat_id, rule, created_at) VALUES (5, 'python', '2026-12-01T00:00:00+00:00')")
        connection.execute("CREATE TABLE articles (source TEXT NOT NULL, id TEXT NOT NULL, title TEXT NOT NULL, link TEXT NOT NULL, author TEXT NOT NULL, published TEXT, text TEXT NOT NULL, image TEXT NOT NULL DEFAULT '', tags TEXT NOT NULL DEFAULT '[]', comments TEXT NOT NULL DEFAULT '', fetched_at TEXT NOT NULL, PRIMARY KEY (source, id))")
        connection.execute("INSERT INTO articles (source, id, title, link, author, text, fetched_at) VALUES ('DOU', '1', 'Стара', '', '', 'опис', '2026-12-01T00:00:00+00:00')")
        connection.commit()
        connection.close()
        database = Database(path)
        subscriber = SubscriberRepository(database).get(5)
        self.assertEqual((subscriber.rule, subscriber.send_time, subscriber.group_by), ("python", "", "source"))
        articles = ArticleRepository(database)
        self.assertEqual(articles.by_source("DOU")[0].content, "")
        fresh = article("DOU", 2)
        fresh.content = "Перший абзац.\n\nДругий абзац."
        articles.save([fresh])
        self.assertEqual(articles.by_source("DOU")[0].content, "Перший абзац.\n\nДругий абзац.")

import unittest
from datetime import datetime, timezone

from app.bot import texts
from app.cache.stats import UserSummary
from app.cache.users import Subscriber
from app.dedup.merger import DuplicateMerger
from app.digest.words import TopWords
from app.models.article import Article


def article(source: str, title: str, hour: int = 10) -> Article:
    return Article(id=title, title=title, link="", author="", published=datetime(2026, 12, 10, hour, tzinfo=timezone.utc), source=source, text="")


class TopWordsTest(unittest.TestCase):
    def test_counts_each_article_once_and_skips_stop_words(self):
        words = TopWords(limit=3).count([
            article("DOU", "Python і ШІ: що нового в Python"),
            article("AIN", "ШІ для розробників"),
            article("AIN", "Новий реліз Python"),
        ])
        self.assertIn(("python", 2), words)
        self.assertIn(("ші", 2), words)
        self.assertNotIn("що", dict(words))

    def test_skips_links(self):
        first = article("HN", "Rust compiler")
        first.text = "Article URL: https://example.com/rust Comments URL: https://news.ycombinator.com/item?id=1 Points: 5"
        second = article("HN", "Rust release")
        second.text = "Article URL: https://blog.rust-lang.org/post.html Comments URL: www.example.org"
        words = dict(TopWords(limit=10).count([first, second]))
        self.assertEqual(words.get("rust"), 2)
        for junk in ("https", "com", "article", "url", "comments", "example", "ycombinator"):
            self.assertNotIn(junk, words)

    def test_skips_repeated_text_of_one_site(self):
        footer = "Get a short and sweet Python trick delivered to your inbox every couple of days"
        articles = []
        for title in ("Python decorators", "Async generators", "Testing with pytest"):
            item = article("Real Python", title)
            item.text = f"{title} explained. {footer}"
            articles.append(item)
        words = dict(TopWords(limit=10).count(articles))
        for junk in ("sweet", "inbox", "delivered", "every"):
            self.assertNotIn(junk, words)
        self.assertEqual(words.get("python"), 1)


class FirstSourceTest(unittest.TestCase):
    def test_earliest_source_wins(self):
        late, early = article("DOU", "Gemini 3", hour=12), article("AIN.UA", "Gemini 3!", hour=9)
        result = DuplicateMerger().merge([[late, early], [article("DOU", "інше")]])
        self.assertEqual(result.first_sources, {"AIN.UA": 1})


class BotTextsTest(unittest.TestCase):
    def test_empty_stats(self):
        self.assertIn("/digest", texts.stats(UserSummary(days=7)))

    def test_full_stats(self):
        summary = UserSummary(days=7, digests=3, considered=300, articles=30, duplicates=4,
                              per_source=[("DOU", 20)], words=[("gemini", 5)], first_sources=[("AIN.UA", 3), ("DOU", 1)])
        text = texts.stats(summary)
        for part in ("Дайджестів: 3", "відсіяв 90%", "gemini", "Пише першим: <b>AIN.UA</b> (3 з 4"):
            self.assertIn(part, text)

    def test_settings_escape_rule(self):
        text = texts.settings(Subscriber(chat_id=1, rule="c++ AND NOT <x>", send_time="09:00"))
        self.assertIn("<blockquote>+\u00a0c++  −\u00a0&lt;x&gt;</blockquote>", text)
        self.assertNotIn("AND NOT", text)
        self.assertIn("щодня о 09:00", text)
        self.assertNotIn("·", text)
        self.assertIn("ще не задано", texts.settings(Subscriber(chat_id=1, rule="")))

    def test_menu_buttons_and_settings(self):
        from app.bot.bot import BUTTONS, main_keyboard, settings_keyboard
        labels = [button.text for row in main_keyboard().keyboard for button in row]
        self.assertEqual(sorted(labels), sorted(BUTTONS.values()))
        keyboard = settings_keyboard(Subscriber(chat_id=1, rule="python", sources=["DOU"], send_time="09:00"), 37)
        buttons = [button for row in keyboard.inline_keyboard for button in row]
        self.assertEqual([button.callback_data for button in buttons], ["menu:rule", "menu:sources", "menu:period", "menu:time", "menu:group"])
        self.assertEqual([button.text for button in buttons][1:4], ["🔗 Сайти: 1 з 37", "📅 Щодня", "🕘 Час: 09:00"])


class RuleViewTest(unittest.TestCase):
    def test_chips(self):
        from app.filters.rule_view import rule_chips
        chips = rule_chips('(python OR ШІ) AND NOT політика AND source:DOU AND NOT (tag:"реклама" OR спорт)')
        self.assertEqual([str(chip) for chip in chips], ["+ python", "+ ШІ", "− політика", "+ сайт DOU", "− тег реклама", "− спорт"])
        self.assertEqual([str(chip) for chip in rule_chips("NOT (NOT a AND b)")], ["+ a", "− b"])
        self.assertEqual([str(chip) for chip in rule_chips("python or rust and not go")], ["+ python", "+ rust", "− go"])
        self.assertIn("Привіт, &lt;b&gt;Ann!", texts.welcome("<b>Ann"))

    def test_chips_follow_nested_groups(self):
        from app.filters.rule_view import rule_chips
        cases = {
            "NOT (a AND NOT (b OR c)) AND d": ["− a", "+ b", "+ c", "+ d"],
            "NOT (a) AND b AND (NOT c) AND d": ["− a", "+ b", "− c", "+ d"],
            "keyword:z AND tag:x": ["+ z", "+ тег x"],
        }
        for rule, expected in cases.items():
            with self.subTest(rule=rule):
                self.assertEqual([str(chip) for chip in rule_chips(rule)], expected)


class TopicGroupingTest(unittest.TestCase):
    def test_groups_by_first_tag(self):
        from app.digest.digest import DigestBuilder
        first, second, third = article("DOU", "a"), article("AIN", "b"), article("DOU", "c")
        first.tags, second.tags = ["python"], ["Python", "release"]
        text = DigestBuilder().build([first, second, third], "x", group_by="topic").to_text()
        self.assertIn("Python · 2", text)
        self.assertLess(text.index("Python · 2"), text.index("Інше · 1"))

    def test_untagged_group_goes_last(self):
        from app.digest.digest import DigestBuilder
        plain, tagged = article("DOU", "a"), article("AIN", "b")
        tagged.tags = ["python"]
        text = DigestBuilder().build([plain, tagged], "x", group_by="topic").to_text()
        self.assertLess(text.index("Python"), text.index("Інше"))


class CardsTest(unittest.TestCase):
    def test_renders_four_png_cards(self):
        from app.stats.cards import StatsCards
        summary = UserSummary(days=7, digests=2, considered=200, articles=20, duplicates=3,
                              per_source=[("DOU", 12), ("AIN.UA", 8)], words=[("python", 9), ("ші", 4)],
                              first_sources=[("AIN.UA", 2)], daily=[0, 1, 2, 3, 4, 5, 5])
        cards = StatsCards().render(summary)
        self.assertEqual(len(cards), 4)
        self.assertTrue(all(card.startswith(b"\x89PNG") for card in cards))


if __name__ == "__main__":
    unittest.main()

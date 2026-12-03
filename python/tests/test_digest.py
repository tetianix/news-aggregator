import unittest
from datetime import datetime

from app.digest.digest import DigestBuilder
from app.models.article import Article


def article(source: str, title: str, day: int, link: str = "https://example.com") -> Article:
    return Article(id=title, title=title, link=link, author="", published=datetime(2026, 12, day), source=source, text="")


class DigestTest(unittest.TestCase):
    def test_groups_by_source_newest_first(self):
        digest = DigestBuilder().build([article("DOU", "старе", 1), article("AIN.UA", "нове", 3), article("DOU", "середнє", 2)], "python")
        text = digest.to_text()
        self.assertLess(text.index("AIN.UA · 1"), text.index("DOU · 2"))
        self.assertLess(text.index("середнє"), text.index("старе"))
        self.assertIn("Новин: 3", text)

    def test_limit_and_duplicates(self):
        articles = [article("DOU", f"новина {day}", day) for day in range(1, 6)]
        digest = DigestBuilder(max_articles=2).build(articles, "python", duplicates=4)
        text = digest.to_text()
        self.assertIn("Новин: 5, показано 2", text)
        self.assertIn("Прибрано дублікатів: 4", text)

    def test_html_is_escaped(self):
        digest = DigestBuilder().build([article("DOU", "C++ <20> & Rust", 1, "https://dou.ua/a?x=1&y=2")], "c++ AND NOT <x>")
        html = digest.to_html()
        self.assertIn('<a href="https://dou.ua/a?x=1&amp;y=2">C++ &lt;20&gt; &amp; Rust</a>', html)
        self.assertIn("<code>c++ AND NOT &lt;x&gt;</code>", html)

    def test_empty_digest(self):
        self.assertIn("Нічого не знайдено", DigestBuilder().build([], "python").to_text())


if __name__ == "__main__":
    unittest.main()

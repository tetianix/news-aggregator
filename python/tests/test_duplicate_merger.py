import unittest

from app.dedup.merger import DuplicateMerger
from app.models.article import Article


def article(source: str, title: str) -> Article:
    return Article(id=title, title=title, link="", author="", published=None, source=source, text="")


class DuplicateMergerTest(unittest.TestCase):
    def test_keeps_first_and_remembers_other_sources(self):
        first = article("DOU", "Google представила Gemini")
        copy = article("AIN.UA", "Google представила нову Gemini")
        other = article("DOU", "Зарплати в ІТ")
        result = DuplicateMerger().merge([[first, copy], [other]])
        self.assertEqual(result.articles, [first, other])
        self.assertEqual(result.duplicates, 1)
        self.assertEqual(first.also_in, ["AIN.UA"])
        self.assertEqual(other.also_in, [])

    def test_also_in_skips_own_source_and_repeats(self):
        first = article("DOU", "a")
        result = DuplicateMerger().merge([[first, article("DOU", "b"), article("AIN", "c"), article("AIN", "d")]])
        self.assertEqual(first.also_in, ["AIN"])
        self.assertEqual(result.duplicates, 3)


if __name__ == "__main__":
    unittest.main()

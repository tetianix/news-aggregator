import os
import random
import socket
import time
import unittest
from datetime import datetime

from app.bridge.cpp_rule_client import CppRuleClient, RuleServerError
from app.bridge.rule_server import BUILD_DIR, RuleServer
from app.filters.rule_parser import RuleParser
from app.models.article import Article


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def article(number: int, text: str, source: str = "DOU", published: str = "2026-12-01T10:00:00+00:00") -> Article:
    return Article(id=str(number), title="", link="", author="", source=source, text=text,
                   published=datetime.fromisoformat(published))


def shingles(text: str, size: int) -> set:
    words = text.split()
    if not words:
        return set()
    size = min(size, len(words))
    return {" ".join(words[start:start + size]) for start in range(len(words) - size + 1)}


def reference_groups(articles, size: int, threshold: float):
    sets = [shingles(item.text, size) for item in articles]
    parent = list(range(len(articles)))

    def root(index):
        while parent[index] != index:
            index = parent[index]
        return index

    for first in range(len(sets)):
        for second in range(first + 1, len(sets)):
            united = len(sets[first] | sets[second])
            if united and len(sets[first] & sets[second]) / united >= threshold:
                low, high = sorted((root(first), root(second)))
                parent[high] = low
    groups = {}
    for index, item in enumerate(articles):
        groups.setdefault(root(index), []).append(item.id)
    return sorted(sorted(group) for group in groups.values())


@unittest.skipUnless((BUILD_DIR / "rule_server").is_file() or (BUILD_DIR / "rule_server.exe").is_file(), "C++-сервер не зібраний")
class CppServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for name in ("NO_PROXY", "no_proxy"):
            os.environ[name] = ",".join(filter(None, [os.environ.get(name), "127.0.0.1", "localhost"]))
        cls.server = RuleServer(f"http://127.0.0.1:{free_port()}")
        cls.server.ensure_running()
        cls.client = CppRuleClient(cls.server.url)
        cls.parser = RuleParser()

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def matched(self, rule: str, articles):
        return [item.id for item in self.client.filter(articles, self.parser.parse(rule))]

    def test_rules_from_parser_work_end_to_end(self):
        articles = [
            article(1, "вийшов python 3.15 і c++ 26"),
            article(2, "закон про ші і політика"),
            article(3, "he said it is mainstream"),
            article(4, "νέα έκδοση python για όλους", source="Greek"),
            article(5, "don’t panic, це п’ятниця", published="2026-12-10T08:00:00+00:00"),
        ]
        self.assertEqual(self.matched("python or ші and not політика", articles), ["1", "4"])
        self.assertEqual(self.matched("c++", articles), ["1"])
        self.assertEqual(self.matched("ai", articles), [])
        self.assertEqual(self.matched("έκδοση", articles), ["4"])
        self.assertEqual(self.matched("\"don't panic\" AND п'ятниця", articles), ["5"])
        self.assertEqual(self.matched("source:greek OR from:2026-12-05", articles), ["4", "5"])
        self.assertEqual(self.matched("😀", articles), [])

    def test_hostile_requests_are_rejected_and_server_survives(self):
        deep = {"type": "keyword", "value": "a"}
        for _ in range(500):
            deep = {"type": "not", "rule": deep}
        with self.assertRaises(RuleServerError):
            self.client.filter([article(1, "a")], deep)
        with self.assertRaises(RuleServerError):
            self.client.filter([article(1, "a")], {"type": "from", "value": "2026-1-5"})
        with self.assertRaises(RuleServerError):
            self.client.deduplicate([article(1, "a")], 0, 0.5)
        self.assertTrue(self.server.is_running())

    def test_dedup_matches_reference_and_is_fast(self):
        generator = random.Random(7)
        vocabulary = [f"слово{index}" for index in range(80)]
        bases = [" ".join(generator.choices(vocabulary, k=generator.randint(0, 30))) for _ in range(150)]
        small = []
        for index in range(300):
            words = [word if generator.random() > 0.15 else generator.choice(vocabulary)
                     for word in generator.choice(bases).split()]
            small.append(article(index, " ".join(words)))
        for size, threshold in [(2, 0.5), (1, 0.3), (3, 0.8)]:
            with self.subTest(size=size, threshold=threshold):
                groups = self.client.deduplicate(small, size, threshold)
                self.assertEqual(sorted(sorted(item.id for item in group) for group in groups),
                                 reference_groups(small, size, threshold))

        big_vocabulary = [f"w{index}" for index in range(5000)]
        big = [article(index, " ".join(generator.choices(big_vocabulary, k=300))) for index in range(2000)]
        big.append(article(5000, big[0].text))
        started = time.monotonic()
        groups = self.client.deduplicate(big, 2, 0.5)
        self.assertLess(time.monotonic() - started, 30)
        self.assertEqual(len(groups), 2000)
        self.assertIn(["0", "5000"], [sorted(item.id for item in group) for group in groups])


if __name__ == "__main__":
    unittest.main()

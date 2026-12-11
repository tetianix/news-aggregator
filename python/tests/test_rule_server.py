import json
import socket
import unittest
from datetime import datetime, timezone
from unittest import mock

from app.bridge.cpp_rule_client import BATCH, MAX_FULL_TEXT, MAX_TEXT, CppRuleClient
from app.bridge.rule_server import BUILD_DIR, RuleServer
from app.models.article import Article


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class RuleServerTest(unittest.TestCase):
    def test_reports_missing_binary(self):
        server = RuleServer(f"http://127.0.0.1:{free_port()}")
        server._binary = None
        self.assertIn("не зібраний", server.ensure_running())

    def test_does_not_start_remote_server(self):
        server = RuleServer("http://192.0.2.1:8080")
        self.assertIn("не відповідає", server.ensure_running())

    @unittest.skipUnless((BUILD_DIR / "rule_server").is_file(), "C++-сервер не зібраний")
    def test_starts_and_stops_local_server(self):
        server = RuleServer(f"http://127.0.0.1:{free_port()}")
        self.assertIn("запущено автоматично", server.ensure_running())
        self.assertTrue(server.is_running())
        self.assertIn("уже працює", server.ensure_running())
        server.stop()
        self.assertFalse(server.is_running())



class RequestSizeTest(unittest.TestCase):
    def test_long_week_is_sent_in_parts_under_server_limit(self):
        moment = datetime(2026, 12, 11, tzinfo=timezone.utc)
        articles = [Article(id=str(index), title=f"Новина {index}", link="", author="", source="Reactor",
                            published=moment, text="довгий текст статті " * 2000)
                    for index in range(5001)]
        sizes = []

        def post(path, payload):
            sizes.append(len(json.dumps(payload, ensure_ascii=False).encode("utf-8")))
            return {"matched": ["0"]}

        client = CppRuleClient("http://127.0.0.1:1")
        with mock.patch.object(client, "_post", side_effect=post):
            matched = client.filter(articles, {"type": "keyword", "value": "python"})
        self.assertEqual(len(sizes), -(-5001 // BATCH))
        self.assertTrue(all(size < 20 * 1024 * 1024 for size in sizes), sizes)
        self.assertEqual([article.id for article in matched], [str(start) for start in range(0, 5001, BATCH)])

    def test_empty_list_still_checks_rule(self):
        client = CppRuleClient("http://127.0.0.1:1")
        with mock.patch.object(client, "_post", return_value={"matched": []}) as post:
            self.assertEqual(client.filter([], {"type": "keyword", "value": "x"}), [])
        self.assertEqual(post.call_count, 1)

    def test_only_start_of_long_text_is_sent(self):
        article = Article(id="1", title="Заголовок", link="", author="", source="DOU", published=None,
                          text="а" * (MAX_TEXT * 3))
        client = CppRuleClient("http://127.0.0.1:1")
        with mock.patch.object(client, "_post", return_value={"groups": [["0"]]}) as post:
            client.deduplicate([article], 2, 0.5)
        sent = post.call_args.args[1]["articles"][0]["text"]
        self.assertEqual(len(sent), len("заголовок ") + MAX_TEXT)

        article.text = "Короткий опис."
        article.content = "Перший абзац.\n\nУ рейтингу першою стала Rebecca Yarros. " + "ще " * MAX_FULL_TEXT
        with mock.patch.object(client, "_post", return_value={"matched": []}) as post:
            client.filter([article], {"type": "keyword", "value": "yarros"})
        sent = post.call_args.args[1]["articles"][0]["text"]
        self.assertIn("rebecca yarros", sent)
        self.assertEqual(len(sent), len("заголовок ") + MAX_FULL_TEXT)

if __name__ == "__main__":
    unittest.main()

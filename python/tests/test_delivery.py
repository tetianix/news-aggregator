import asyncio
import io
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from unittest import mock

from aiogram import Bot

from app.delivery.console_channel import ConsoleChannel
from app.delivery.telegram_channel import TelegramChannel, split_message
from app.digest.digest import DigestBuilder
from app.models.article import Article
from tests.telegram_fake import FakeSession, html_errors

TOKEN = "123456:" + "A" * 35


def make_digest(count: int):
    moment = datetime(2026, 12, 11, 9, 0, tzinfo=timezone.utc)
    articles = [Article(id=str(index), title=f"Новина {index} про Python & <теги>", link=f"https://example.com/{index}",
                        author="", source="DOU", published=moment, text="")
                for index in range(count)]
    return DigestBuilder(max_articles=count).build(articles, "python")


class SplitMessageTest(unittest.TestCase):
    def test_short_text_stays_whole(self):
        self.assertEqual(split_message("один\nдва", limit=50), ["один\nдва"])
        self.assertEqual(split_message("", limit=50), [])

    def test_lines_are_not_cut_when_they_fit(self):
        lines = [f"рядок {index:02}" for index in range(10)]
        parts = split_message("\n".join(lines), limit=30)
        self.assertTrue(all(len(part) <= 30 for part in parts))
        self.assertEqual("\n".join(parts).split("\n"), lines)

    def test_too_long_line_is_cut_into_pieces(self):
        text = "початок\n" + "x" * 25 + "\nкінець"
        parts = split_message(text, limit=10)
        self.assertEqual(parts, ["початок", "x" * 10, "x" * 10, "xxxxx", "кінець"])
        self.assertEqual("".join(parts).count("x"), 25)


class TelegramChannelTest(unittest.TestCase):
    def run_channel(self, digest) -> FakeSession:
        session = FakeSession()

        def fake_bot(token):
            bot = Bot(token=token)
            bot.session = session
            return bot

        with mock.patch("app.delivery.telegram_channel.Bot", side_effect=fake_bot):
            asyncio.run(TelegramChannel(TOKEN, "42").deliver(digest))
        return session

    def test_digest_goes_to_chat_as_valid_html(self):
        session = self.run_channel(make_digest(3))
        messages = session.sent("SendMessage")
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0]["chat_id"], "42")
        self.assertTrue(messages[0]["link_preview_options"]["is_disabled"])
        self.assertIn("Python &amp; &lt;теги&gt;", messages[0]["text"])
        self.assertEqual(html_errors(messages[0]["text"]), [])

    def test_long_digest_is_split_by_telegram_limit(self):
        session = self.run_channel(make_digest(120))
        texts = session.texts()
        self.assertGreater(len(texts), 1)
        self.assertTrue(all(len(text) <= 4096 for text in texts))
        self.assertIn("Новина 119", "\n".join(texts))
        for text in texts:
            self.assertEqual(html_errors(text), [])


class ConsoleChannelTest(unittest.TestCase):
    def test_prints_plain_text(self):
        output = io.StringIO()
        with redirect_stdout(output):
            asyncio.run(ConsoleChannel().deliver(make_digest(2)))
        self.assertIn("Новина 1 про Python & <теги>", output.getvalue())
        self.assertNotIn("<b>", output.getvalue())


if __name__ == "__main__":
    unittest.main()

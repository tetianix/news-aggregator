import unittest
from datetime import datetime

from app.digest.cover import DigestCover, caption, font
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

    def test_order_matches_numbers_in_text(self):
        items = [article("DOU", "перша", 1), article("AIN.UA", "друга", 3), article("DOU", "третя", 2)]
        digest = DigestBuilder().build(items, "python")
        text = digest.to_text()
        for number, item in enumerate(digest.in_order(), 1):
            self.assertIn(f"{number}. {item.title}", text)

    def test_html_is_escaped(self):
        digest = DigestBuilder().build([article("DOU", "C++ <20> & Rust", 1, "https://dou.ua/a?x=1&y=2")], "c++ AND NOT <x>")
        html = digest.to_html()
        self.assertIn('<a href="https://dou.ua/a?x=1&amp;y=2">C++ &lt;20&gt; &amp; Rust</a>', html)
        self.assertIn("<code>c++ AND NOT &lt;x&gt;</code>", html)

    def test_empty_digest(self):
        self.assertIn("Нічого не знайдено", DigestBuilder().build([], "python").to_text())


class CoverTest(unittest.TestCase):
    def test_renders_poster_with_long_titles(self):
        import io
        from PIL import Image
        items = [article("DOU", "дуже довгий заголовок новини " * 6 + str(day), day, f"https://dou.ua/{day}") for day in range(1, 8)]
        png = DigestCover().render(DigestBuilder().build(items, "python", duplicates=2, period="день"))
        self.assertEqual(Image.open(io.BytesIO(png)).size, (1080, 1080))

    def test_drops_glyphs_the_font_lacks(self):
        from app.digest.cover import drawable, font
        self.assertEqual(drawable("🚀 Реліз Ω v2 − нарешті 日本", font("Bold", 38)), "Реліз v2 - нарешті")
        items = [article("DOU", "🚀🚀🚀", 1, "https://dou.ua/1"), article("DOU", "Т" * 300, 2, "https://dou.ua/2")]
        self.assertTrue(DigestCover().render(DigestBuilder().build(items, "python")).startswith(b"\x89PNG"))

    def test_styles_share_one_interface(self):
        from app.digest.styles import DigestStyle, HtmlStyle, PlainStyle
        with self.assertRaises(TypeError):
            DigestStyle()
        self.assertTrue(isinstance(PlainStyle(), DigestStyle) and isinstance(HtmlStyle(), DigestStyle))
        self.assertFalse(issubclass(HtmlStyle, PlainStyle))
        digest = DigestBuilder().build([article("DOU", "C++ & Rust", 1, "https://dou.ua/1")], "python")
        self.assertIn("C++ & Rust", digest.render(PlainStyle()))
        self.assertIn("C++ &amp; Rust", digest.render(HtmlStyle()))

    def test_only_web_links_become_links(self):
        from app.digest.styles import HtmlStyle
        style = HtmlStyle()
        self.assertEqual(style.link("Назва", "javascript:alert(1)"), "Назва")
        self.assertEqual(style.comments("data:text/html,x"), "")
        self.assertIn('href="https://dou.ua/1"', style.link("Назва", "https://dou.ua/1"))

    def test_renders_empty_digest(self):
        self.assertTrue(DigestCover().render(DigestBuilder().build([], "python")).startswith(b"\x89PNG"))

    def test_date_title(self):
        from app.digest.cover import date_title
        self.assertEqual(date_title(datetime(2026, 12, 11), 1), "11 грудня")
        self.assertEqual(date_title(datetime(2026, 12, 11), 7), "5–11 грудня")
        self.assertEqual(date_title(datetime(2026, 12, 3), 7), "27 листопада – 3 грудня")

    def test_caption_and_wrapping(self):
        digest = DigestBuilder().build([article("DOU", "<b>", 1)], "python", period="тиждень")
        self.assertEqual(caption(digest), "<b>Дайджест за тиждень</b> · 1 новина")
        from PIL import Image, ImageDraw
        draw = ImageDraw.Draw(Image.new("RGB", (10, 10)))
        lines = DigestCover._wrap(draw, "слово " * 40, font("Bold", 38), 2)
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[-1].endswith("…"))


class FakeBot:
    def __init__(self):
        self.messages = []
        self.photos = []

    async def send_message(self, chat_id, text, **kwargs):
        self.messages.append((text, kwargs))

    async def send_photo(self, chat_id, photo, caption, **kwargs):
        self.photos.append((photo, caption, kwargs))


class TelegramSenderTest(unittest.TestCase):
    def send(self, items, app_url=""):
        import asyncio
        from app.delivery.telegram_channel import TelegramDigestSender
        bot = FakeBot()
        asyncio.run(TelegramDigestSender(bot, app_url).send(1, DigestBuilder().build(items, "python")))
        return bot

    def test_with_mini_app_sends_cover_and_button(self):
        items = [article("DOU", f"новина {day}", day, f"https://dou.ua/{day}") for day in range(1, 8)]
        bot = self.send(items, "https://feedwise.example")
        self.assertEqual((len(bot.messages), len(bot.photos)), (0, 1))
        photo, text, options = bot.photos[0]
        self.assertTrue(photo.data.startswith(b"\x89PNG"))
        self.assertIn("7 новин", text)
        button = options["reply_markup"].inline_keyboard[0][0]
        self.assertEqual((button.text, button.web_app.url), ("Відкрити дайджест", "https://feedwise.example"))

    def test_without_mini_app_sends_full_digest(self):
        bot = self.send([article("DOU", "новина", 1, "https://dou.ua/1")])
        self.assertEqual(len(bot.photos), 0)
        self.assertIn("Статистика", bot.messages[0][0])
        self.assertTrue(bot.messages[0][1]["link_preview_options"].is_disabled)


if __name__ == "__main__":
    unittest.main()

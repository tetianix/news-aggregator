import os
import socket
import unittest
from datetime import datetime, timedelta, timezone

from app.cache.database import ArticleRepository, Database
from app.cache.users import SubscriberRepository
from app.config import config_from_dict
from app.models.article import Article
from app.service import NewsService
from app.web.login import LocalLogin
from app.web.server import MiniAppServer
from tests.test_bot_flow import KeywordClient

try:
    from playwright.async_api import async_playwright
except ImportError:
    async_playwright = None


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@unittest.skipUnless(async_playwright, "Playwright не встановлено")
class MiniAppBrowserTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        for name in ("NO_PROXY", "no_proxy"):
            os.environ[name] = ",".join(filter(None, [os.environ.get(name), "127.0.0.1", "localhost"]))
        self.database = Database(":memory:")
        moment = datetime.now(timezone.utc)
        ArticleRepository(self.database).save([
            Article(id=str(index), title=title, link=f"https://example.com/{index}", author="", source=source,
                    published=moment - timedelta(hours=index + 1), text=text,
                    content=f"Перший абзац про {text}.\n\nДругий абзац.")
            for index, (source, title, text) in enumerate([
                ("DOU", "Python 3.15 вийшов", "python"),
                ("DOU", "Python" + "о" * 200, "python"),
                ("Mezha", "<img src=x onerror=alert(1)> python", "python"),
                ("Mezha", "Rust і Go", "rust go"),
            ])
        ])
        service = NewsService(config_from_dict({}), self.database, KeywordClient())
        self.subscribers = SubscriberRepository(self.database)
        server = MiniAppServer(service, self.subscribers, LocalLogin(), "python", "day")
        self.port = free_port()
        self.runner = await server.start("127.0.0.1", self.port)
        self.playwright = await async_playwright().start()
        try:
            self.browser = await self.playwright.chromium.launch()
        except Exception as error:
            await self.playwright.stop()
            await self.runner.cleanup()
            self.skipTest(f"Chromium не запускається: {error}")
        self.page = await self.browser.new_page(viewport={"width": 360, "height": 740})
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.on("dialog", lambda dialog: self.errors.append("dialog: " + dialog.message))
        await self.page.route("**/telegram-web-app.js", lambda route: route.fulfill(body="", content_type="text/javascript"))

    async def asyncTearDown(self):
        await self.browser.close()
        await self.playwright.stop()
        await self.runner.cleanup()
        self.database.close()

    async def titles(self):
        return await self.page.locator(".item .title").all_inner_texts()

    async def chips(self):
        return [" ".join(text.split()) for text in await self.page.locator(".chip").all_inner_texts()]

    async def test_digest_page_works_like_a_user_expects(self):
        await self.page.goto(f"http://127.0.0.1:{self.port}/")
        await self.page.wait_for_selector(".item")
        titles = await self.titles()
        self.assertEqual(len(titles), 3)
        self.assertIn("<img src=x onerror=alert(1)> python", titles)
        overflow = await self.page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        self.assertLessEqual(overflow, 0)

        await self.page.locator(".item .title", has_text="Python 3.15 вийшов").click()
        await self.page.wait_for_selector(".reader h1")
        self.assertEqual(await self.page.inner_text(".reader h1"), "Python 3.15 вийшов")
        self.assertEqual(await self.page.locator(".reader p").all_inner_texts(), ["Перший абзац про python.", "Другий абзац…"])
        self.assertEqual(await self.page.inner_text(".site"), "Читати далі на сайті")
        self.assertTrue(await self.page.locator(".tabs").is_hidden())
        await self.page.get_by_role("button", name="‹ Назад до дайджесту").click()
        await self.page.wait_for_selector(".item")
        self.assertEqual(len(await self.titles()), 3)

        await self.page.get_by_role("button", name="тиждень", exact=True).click()
        await self.page.wait_for_function("document.querySelector('h1').textContent.includes('–')")
        await self.page.get_by_role("button", name="теми", exact=True).click()
        await self.page.wait_for_selector("button.on:has-text('теми')")

        await self.page.locator(".rule-head").click()
        await self.page.locator("textarea").fill("python and not (not (rust) and go)")
        await self.page.get_by_role("button", name="Зберегти").click()
        await self.page.wait_for_selector(".chip")
        self.assertEqual(await self.chips(), ["+ python", "+ rust", "− go"])
        self.assertEqual(self.subscribers.get(0).rule, "python and not (not (rust) and go)")

        await self.page.locator(".rule-head").click()
        await self.page.locator("textarea").fill("python AND (")
        await self.page.get_by_role("button", name="Зберегти").click()
        await self.page.wait_for_selector(".error")
        self.assertEqual(await self.page.locator("textarea").input_value(), "python AND (")

        await self.page.get_by_role("button", name="Мій тиждень").click()
        await self.page.wait_for_timeout(300)
        self.assertEqual(self.errors, [])

    async def test_offline_shows_saved_digest(self):
        await self.page.goto(f"http://127.0.0.1:{self.port}/")
        await self.page.wait_for_selector(".item")
        await self.page.route("**/api/**", lambda route: route.abort())
        await self.page.reload()
        await self.page.wait_for_selector(".item")
        self.assertIn("збережений дайджест", await self.page.inner_text("body"))
        self.assertEqual(len(await self.titles()), 3)


if __name__ == "__main__":
    unittest.main()

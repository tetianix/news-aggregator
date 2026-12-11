import asyncio
import sys

from aiohttp import web

from app.bridge.rule_server import connect
from app.cache.database import Database
from app.cache.users import SubscriberRepository
from app.config import ConfigError, database_path, digest_period, load_config, rule_expression, update_interval
from app.service import NewsService
from app.web.login import LocalLogin
from app.web.server import MiniAppServer


def refresher(service: NewsService, seconds: int):
    async def context(app: web.Application):
        async def loop() -> None:
            while True:
                await asyncio.sleep(seconds)
                try:
                    await asyncio.to_thread(service.refresh)
                except Exception as error:
                    print(f"Не вдалося оновити сайти: {error}")

        task = asyncio.create_task(loop())
        yield
        task.cancel()
    return context


def main() -> None:
    try:
        config = load_config(sys.argv[1:])
        database = Database(database_path(config))
        service = NewsService(config, database, connect())
    except ConfigError as error:
        sys.exit(f"Помилка в конфігу: {error}")
    result = service.refresh()
    print(f"Завантажено новин: {len(result.articles)}")
    server = MiniAppServer(service, SubscriberRepository(database), LocalLogin(),
                           rule_expression(config), digest_period(config))
    application = server.application()
    application.cleanup_ctx.append(refresher(service, update_interval(config) * 60))
    print(f"Відкрий http://{config.web.host}:{config.web.port} у браузері. Зупинити: Ctrl+C")
    try:
        web.run_app(application, host=config.web.host, port=config.web.port, print=None)
    except OSError:
        sys.exit(f"Порт {config.web.port} зайнятий. Зміни web.port у конфігу")


if __name__ == "__main__":
    main()

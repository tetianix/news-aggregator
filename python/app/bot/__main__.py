import asyncio
import logging
import os
import sys

from app.bot.bot import FeedwiseBot
from app.bridge.rule_server import connect
from app.cache.database import Database
from app.cache.users import SubscriberRepository
from app.config import (AppConfig, ConfigError, bot_timezone, database_path, digest_period, rule_expression, update_interval,
                        watch_config)
from app.service import NewsService


def reload(service: NewsService, config: AppConfig) -> None:
    service.apply(config)
    logging.info("конфіг перезавантажено: джерел %s", len(service.sources))


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        sys.exit("Задай TELEGRAM_BOT_TOKEN, щоб запустити бота")
    try:
        watcher = watch_config(sys.argv[1:])
        config = watcher.current
        database = Database(database_path(config))
        service = NewsService(config, database, connect())
        bot = FeedwiseBot(
            token=token,
            service=service,
            subscribers=SubscriberRepository(database),
            default_rule=rule_expression(config),
            default_period=digest_period(config),
            interval_minutes=update_interval(config),
            zone=bot_timezone(config),
            on_tick=watcher.check,
            web_settings=config.web,
        )
        watcher.subscribe(lambda new_config: reload(service, new_config))
        watcher.on_error(lambda error: logging.warning("конфіг не перезавантажено: %s", error))
    except ConfigError as error:
        sys.exit(f"Помилка в конфігу: {error}")
    print("Бот запущений. Зупинити: Ctrl+C")
    try:
        asyncio.run(bot.run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

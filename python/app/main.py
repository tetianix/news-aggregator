import asyncio
import os
import sys

from app.bridge.cpp_rule_client import RuleServerError
from app.bridge.rule_server import connect
from app.cache.database import Database
from app.config import ConfigError, config_path, database_path, digest_group, digest_period, load_config, rule_expression
from app.delivery.base import DigestPublisher
from app.delivery.console_channel import ConsoleChannel
from app.filters.rule_parser import RuleSyntaxError
from app.service import NewsService


def main() -> None:
    try:
        config = load_config(sys.argv[1:])
        expression = rule_expression(config)
        period = digest_period(config)
        group_by = digest_group(config)
        service = NewsService(config, Database(database_path(config)), connect())
    except ConfigError as error:
        sys.exit(f"Помилка в конфігу: {error}")

    print(f"Конфіг: {config_path().name}, джерел: {len(service.sources)}")
    print(f"Правило: {expression}")

    result = service.refresh()
    for name, error in result.errors.items():
        print(f"Не вдалося завантажити {name}: {error}")
    for name, note in result.notes.items():
        print(f"{name}: {note}")
    print(f"Отримано новин: {len(result.articles)} за {result.seconds:.1f} с, у базі: {service.articles.count()}")

    try:
        digest, record = service.build_digest(expression, service.recent(period), period, group_by)
    except RuleSyntaxError as error:
        sys.exit(f"Помилка в правилі «{expression}»: {error}")
    except RuleServerError as error:
        sys.exit(str(error))
    print(f"За {digest.period} переглянуто: {record.considered}, під правило: {record.articles + record.duplicates}, дублікатів: {record.duplicates}\n")

    publisher = DigestPublisher()
    for channel in config.channels:
        if channel.type == "console":
            publisher.subscribe(ConsoleChannel())
            continue
        token = os.getenv("TELEGRAM_BOT_TOKEN")
        chat_id = channel.chat_id or os.getenv("TELEGRAM_CHAT_ID", "")
        if not token or not chat_id:
            print("Канал telegram пропущено: задай TELEGRAM_BOT_TOKEN і chat_id у конфігу або TELEGRAM_CHAT_ID")
            continue
        from app.delivery.telegram_channel import TelegramChannel
        publisher.subscribe(TelegramChannel(token, chat_id))
    asyncio.run(publisher.publish(digest))


if __name__ == "__main__":
    main()

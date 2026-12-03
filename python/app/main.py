import asyncio
import os
import sys

from app.bridge.cpp_rule_client import CppRuleClient, RuleServerError
from app.config import ConfigError, config_path, dedup_settings, load_config, rule_expression
from app.dedup.merger import DuplicateMerger
from app.delivery.base import DigestPublisher
from app.delivery.console_channel import ConsoleChannel
from app.digest.digest import DigestBuilder
from app.filters.rule_parser import RuleParser, RuleSyntaxError
from app.sources.factory import SourceFactory
from app.sources.loader import SourceLoader


def main() -> None:
    try:
        config = load_config()
        expression = rule_expression(config)
        shingle_size, threshold = dedup_settings(config)
    except ConfigError as error:
        sys.exit(f"Помилка в конфігу: {error}")
    cpp_url = os.getenv("CPP_URL", "http://127.0.0.1:8080")

    try:
        rule = RuleParser().parse(expression)
    except RuleSyntaxError as error:
        sys.exit(f"Помилка в правилі «{expression}»: {error}")

    factory = SourceFactory()
    try:
        sources = [factory.create(item) for item in config.get("sources", [])]
    except (KeyError, TypeError, ValueError) as error:
        sys.exit(f"Помилка в списку джерел у конфігу: {error}")
    print(f"Конфіг: {config_path().name}, джерел: {len(sources)}")
    print(f"Правило: {expression}")

    result = SourceLoader(sources).load()
    for name, error in result.errors.items():
        print(f"Не вдалося завантажити {name}: {error}")
    print(f"Завантажено новин: {len(result.articles)}")

    client = CppRuleClient(cpp_url)
    try:
        matched = client.filter(result.articles, rule)
        groups = client.deduplicate(matched, shingle_size, threshold)
    except RuleServerError as error:
        sys.exit(str(error))
    merged = DuplicateMerger().merge(groups)
    print(f"Підійшло під правило: {len(matched)}, з них дублікатів: {merged.duplicates}\n")

    digest = DigestBuilder().build(merged.articles, expression, merged.duplicates)

    publisher = DigestPublisher()
    publisher.subscribe(ConsoleChannel())

    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if token and chat_id:
        from app.delivery.telegram_channel import TelegramChannel
        publisher.subscribe(TelegramChannel(token, chat_id))

    asyncio.run(publisher.publish(digest))


if __name__ == "__main__":
    main()

import sys

from app.bridge.rule_server import connect
from app.cache.database import Database
from app.config import ConfigError, database_path, digest_period, load_config, rule_expression, update_interval
from app.service import NewsService
from app.ui.tui import NewsApp


def main() -> None:
    try:
        config = load_config(sys.argv[1:])
        service = NewsService(config, Database(database_path(config)), connect())
        app = NewsApp(service, rule_expression(config), digest_period(config), update_interval(config))
    except ConfigError as error:
        sys.exit(f"Помилка в конфігу: {error}")
    app.run()


if __name__ == "__main__":
    main()

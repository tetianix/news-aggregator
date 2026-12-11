import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Literal, Mapping, Optional, Sequence, Tuple

from confkit import ConfigBuilder, ConfigError, ConfigWatcher

CONFIG_DIR = Path(__file__).resolve().parents[2] / "config"
ENV_PREFIX = "FEEDWISE"
ENV_ALIASES = {"RULE": "rule", "PERIOD": "digest.period", "WEBAPP_URL": "web.url"}
PERIOD_LABELS = {"day": "день", "week": "тиждень"}

__all__ = [
    "AppConfig", "ConfigError", "PERIOD_LABELS", "bot_timezone", "config_builder", "config_from_dict",
    "config_path", "database_path", "dedup_settings", "digest_group", "digest_period", "load_config",
    "rule_expression", "update_interval", "watch_config", "WebSettings",
]


@dataclass
class SourceSettings:
    name: str
    url: str
    type: Literal["rss", "atom", "json"] = "rss"

    def __post_init__(self):
        if not self.name.strip():
            raise ValueError("у джерела має бути назва")
        if not self.url.startswith(("http://", "https://")):
            raise ValueError(f"url джерела «{self.name}» має починатися з http:// або https://")


@dataclass
class RuleSettings:
    match: str
    name: str = ""

    def __post_init__(self):
        if not self.match.strip():
            raise ValueError("правило не може бути порожнім")


@dataclass
class ChannelSettings:
    type: Literal["console", "telegram"]
    chat_id: str = ""


@dataclass
class DedupSettings:
    shingle_size: int = 2
    threshold: float = 0.5

    def __post_init__(self):
        if self.shingle_size < 1:
            raise ValueError("shingle_size має бути від 1")
        if not 0 < self.threshold <= 1:
            raise ValueError("threshold має бути від 0 до 1")


@dataclass
class DigestSettings:
    period: Literal["day", "week"] = "day"
    group_by: Literal["source", "topic"] = "source"
    max_articles: int = 20

    def __post_init__(self):
        if self.max_articles < 1:
            raise ValueError("max_articles має бути від 1")


@dataclass
class BotSettings:
    timezone: str = "Europe/Kyiv"

    def __post_init__(self):
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(f"невідомий часовий пояс «{self.timezone}»") from None


@dataclass
class UpdateSettings:
    interval_minutes: int = 60

    def __post_init__(self):
        if self.interval_minutes < 1:
            raise ValueError("interval_minutes має бути від 1")


@dataclass
class StorageSettings:
    path: str = "data/news.db"


@dataclass
class WebSettings:
    url: str = ""
    host: str = "127.0.0.1"
    port: int = 8090

    def __post_init__(self):
        if self.url and not self.url.startswith("https://"):
            raise ValueError("адреса міні-застосунку має починатися з https://")
        if not 0 < self.port < 65536:
            raise ValueError("порт має бути від 1 до 65535")


@dataclass
class AppConfig:
    sources: List[SourceSettings] = field(default_factory=list)
    rules: List[RuleSettings] = field(default_factory=list)
    channels: List[ChannelSettings] = field(default_factory=lambda: [ChannelSettings("console")])
    rule: str = ""
    dedup: DedupSettings = field(default_factory=DedupSettings)
    digest: DigestSettings = field(default_factory=DigestSettings)
    bot: BotSettings = field(default_factory=BotSettings)
    update: UpdateSettings = field(default_factory=UpdateSettings)
    storage: StorageSettings = field(default_factory=StorageSettings)
    web: WebSettings = field(default_factory=WebSettings)

    def __post_init__(self):
        names = [source.name for source in self.sources]
        duplicates = sorted({name for name in names if names.count(name) > 1})
        if duplicates:
            raise ValueError(f"джерела з однаковою назвою: {', '.join(duplicates)}")


def config_path() -> Path:
    custom = os.getenv("CONFIG")
    if custom:
        return Path(custom)
    own = CONFIG_DIR / "config.yaml"
    return own if own.exists() else CONFIG_DIR / "config.example.yaml"


def config_builder(argv: Optional[Sequence[str]] = None, path: Optional[Path] = None) -> ConfigBuilder:
    return (ConfigBuilder(AppConfig)
            .defaults()
            .file(path or config_path())
            .env(ENV_PREFIX, aliases=ENV_ALIASES)
            .args([] if argv is None else argv))


def load_config(argv: Optional[Sequence[str]] = None) -> AppConfig:
    return config_builder(argv).build()


def watch_config(argv: Optional[Sequence[str]] = None) -> ConfigWatcher:
    return ConfigWatcher(config_builder(argv))


def config_from_dict(data: Mapping) -> AppConfig:
    return ConfigBuilder(AppConfig).defaults().mapping(data).build()



def rule_expression(config: AppConfig) -> str:
    if config.rule.strip():
        return config.rule
    return config.rules[0].match if config.rules else "python"


def database_path(config: AppConfig) -> str:
    path = Path(config.storage.path)
    return str(path if path.is_absolute() else CONFIG_DIR.parent / path)


def digest_period(config: AppConfig) -> str:
    return config.digest.period


def digest_group(config: AppConfig) -> str:
    return config.digest.group_by


def bot_timezone(config: AppConfig):
    from zoneinfo import ZoneInfo
    return ZoneInfo(config.bot.timezone)


def update_interval(config: AppConfig) -> int:
    return config.update.interval_minutes


def dedup_settings(config: AppConfig) -> Tuple[int, float]:
    return config.dedup.shingle_size, config.dedup.threshold

import os
from pathlib import Path
from typing import Tuple

import yaml

CONFIG_DIR = Path(__file__).resolve().parents[2] / "config"


class ConfigError(ValueError):
    pass


def config_path() -> Path:
    custom = os.getenv("CONFIG")
    if custom:
        return Path(custom)
    own = CONFIG_DIR / "config.yaml"
    return own if own.exists() else CONFIG_DIR / "config.example.yaml"


def load_config() -> dict:
    path = config_path()
    try:
        with open(path, encoding="utf-8") as file:
            config = yaml.safe_load(file) or {}
    except OSError as error:
        raise ConfigError(f"не вдалося відкрити {path}: {error.strerror}") from None
    except yaml.YAMLError as error:
        raise ConfigError(f"помилка в YAML у {path.name}: {error}") from None
    if not isinstance(config, dict):
        raise ConfigError(f"{path.name} має бути набором полів, а не списком чи рядком")
    if not isinstance(config.get("sources", []), list):
        raise ConfigError("поле sources має бути списком")
    return config


def rule_expression(config: dict) -> str:
    if os.getenv("RULE"):
        return os.environ["RULE"]
    rules = config.get("rules") or []
    if not rules:
        return "python"
    match = rules[0].get("match") if isinstance(rules[0], dict) else None
    if not match:
        raise ConfigError("у першого правила в rules немає поля match")
    return str(match)


def dedup_settings(config: dict) -> Tuple[int, float]:
    dedup = config.get("dedup") or {}
    try:
        shingle_size = int(dedup.get("shingle_size", 2))
        threshold = float(dedup.get("threshold", 0.5))
    except (TypeError, ValueError):
        raise ConfigError("dedup.shingle_size має бути цілим числом, а dedup.threshold — дробовим") from None
    if shingle_size < 1 or not 0 < threshold <= 1:
        raise ConfigError("dedup.shingle_size має бути від 1, а dedup.threshold — від 0 до 1")
    return shingle_size, threshold

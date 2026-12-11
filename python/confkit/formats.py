import configparser
import json
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, Type

from confkit.errors import ConfigError


class FormatReader(ABC):
    suffixes: tuple = ()

    @abstractmethod
    def read(self, text: str) -> Any:
        pass


class JsonReader(FormatReader):
    suffixes = (".json",)

    def read(self, text: str) -> Any:
        try:
            return json.loads(text) if text.strip() else {}
        except json.JSONDecodeError as error:
            raise ConfigError(f"помилка JSON у рядку {error.lineno}, стовпці {error.colno}: {error.msg}") from None


class YamlReader(FormatReader):
    suffixes = (".yaml", ".yml")

    def read(self, text: str) -> Any:
        try:
            import yaml
        except ImportError:
            raise ConfigError("для YAML-файлів потрібен пакет PyYAML") from None
        try:
            return yaml.safe_load(text) or {}
        except yaml.YAMLError as error:
            mark = getattr(error, "problem_mark", None)
            where = f" у рядку {mark.line + 1}, стовпці {mark.column + 1}" if mark else ""
            raise ConfigError(f"помилка YAML{where}: {getattr(error, 'problem', None) or error}") from None


class TomlReader(FormatReader):
    suffixes = (".toml",)

    def read(self, text: str) -> Any:
        try:
            import tomllib
        except ImportError:
            raise ConfigError("TOML підтримується з Python 3.11") from None
        try:
            return tomllib.loads(text)
        except tomllib.TOMLDecodeError as error:
            raise ConfigError(f"помилка TOML: {error}") from None


class IniReader(FormatReader):
    suffixes = (".ini", ".cfg")

    def read(self, text: str) -> Any:
        parser = configparser.ConfigParser()
        try:
            parser.read_string(text)
        except configparser.Error as error:
            raise ConfigError(f"помилка INI: {error}") from None
        result: Dict[str, Any] = dict(parser.defaults())
        for name in parser.sections():
            section: Dict[str, Any] = result
            for part in name.split("."):
                section = section.setdefault(part, {})
            section.update({key: value for key, value in parser.items(name, raw=True) if key not in parser.defaults()})
        return result


READERS: Dict[str, Type[FormatReader]] = {}


def register(reader: Type[FormatReader]) -> None:
    for suffix in reader.suffixes:
        READERS[suffix] = reader


for _reader in (JsonReader, YamlReader, TomlReader, IniReader):
    register(_reader)


def reader_for(path: Path) -> FormatReader:
    reader = READERS.get(path.suffix.lower())
    if reader is None:
        known = ", ".join(sorted(READERS))
        raise ConfigError(f"невідомий формат файлу «{path.suffix}», підтримуються: {known}")
    return reader()

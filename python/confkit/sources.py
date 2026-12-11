import dataclasses
import json
import os
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence

from confkit.errors import ConfigError
from confkit.formats import FormatReader, reader_for
from confkit.tree import Section, Value


class ConfigSource(ABC):
    name = "джерело"

    @abstractmethod
    def load(self) -> Section:
        pass

    def version(self) -> Any:
        return None


class DictSource(ConfigSource):
    def __init__(self, data: Mapping, name: str = "словник"):
        self._data = dict(data)
        self.name = name

    def load(self) -> Section:
        return Section.from_plain(self._data, self.name)


def schema_defaults(schema: Any) -> Dict[str, Any]:
    if not isinstance(schema, type):
        return dataclasses.asdict(schema)
    result: Dict[str, Any] = {}
    for field in dataclasses.fields(schema):
        if field.default is not dataclasses.MISSING:
            value = field.default
        elif field.default_factory is not dataclasses.MISSING:
            value = field.default_factory()
        else:
            continue
        result[field.name] = dataclasses.asdict(value) if dataclasses.is_dataclass(value) else value
    return result


class DefaultsSource(DictSource):
    def __init__(self, defaults: Any):
        if dataclasses.is_dataclass(defaults):
            defaults = schema_defaults(defaults)
        super().__init__(defaults or {}, "значення за замовчуванням")


class FileSource(ConfigSource):
    def __init__(self, path, optional: bool = False, reader: Optional[FormatReader] = None):
        self.path = Path(path)
        self.optional = optional
        self._reader = reader
        self.name = f"файл {self.path.name}"

    def load(self) -> Section:
        if not self.path.exists():
            if self.optional:
                return Section(self.name)
            raise ConfigError(f"файл {self.path} не знайдено")
        try:
            text = self.path.read_text(encoding="utf-8")
        except OSError as error:
            raise ConfigError(f"не вдалося прочитати {self.path}: {error.strerror}") from None
        reader = self._reader or reader_for(self.path)
        try:
            data = reader.read(text)
        except ConfigError as error:
            raise ConfigError(f"{self.path.name}: {error.message}") from None
        if not isinstance(data, dict):
            raise ConfigError(f"{self.path.name} має містити набір полів, а не {type(data).__name__}")
        return Section.from_plain(data, self.name)

    def version(self) -> Any:
        try:
            stat = self.path.stat()
        except OSError:
            return None
        return stat.st_mtime_ns, stat.st_size


def parse_scalar(text: str) -> Any:
    stripped = text.strip()
    if stripped[:1] in "[{":
        try:
            return json.loads(stripped)
        except json.JSONDecodeError:
            return text
    return text


class EnvSource(ConfigSource):
    def __init__(self, prefix: str, separator: str = "__", aliases: Optional[Mapping[str, str]] = None,
                 environ: Optional[Mapping[str, str]] = None):
        self.prefix = prefix.upper().rstrip("_") + separator if prefix else ""
        self.separator = separator
        self.aliases = dict(aliases or {})
        self._environ = environ
        self.name = f"змінні оточення {self.prefix}*" if prefix else "змінні оточення"

    def load(self) -> Section:
        environ = os.environ if self._environ is None else self._environ
        root = Section(self.name)
        for variable, path in self.aliases.items():
            if variable in environ:
                root.set_path(path, Value(parse_scalar(environ[variable]), f"змінна {variable}"))
        if not self.prefix:
            return root
        for variable, raw in environ.items():
            if not variable.startswith(self.prefix) or variable in self.aliases:
                continue
            parts = [part.lower() for part in variable[len(self.prefix):].split(self.separator) if part]
            if parts:
                root.set_path(".".join(parts), Value(parse_scalar(raw), f"змінна {variable}"))
        return root


class ArgsSource(ConfigSource):
    def __init__(self, argv: Sequence[str], aliases: Optional[Mapping[str, str]] = None):
        self.argv = list(argv)
        self.aliases = dict(aliases or {})
        self.name = "аргументи командного рядка"
        self.rest: List[str] = []

    def load(self) -> Section:
        root = Section(self.name)
        self.rest = []
        args = iter(self.argv)
        for arg in args:
            if not arg.startswith("--") or len(arg) == 2:
                self.rest.append(arg)
                continue
            key, has_value, value = arg[2:].partition("=")
            if not has_value:
                value = next(args, None)
                if value is None or value.startswith("--"):
                    raise ConfigError(f"після --{key} немає значення")
            path = self.aliases.get(key, key)
            root.set_path(path.replace("-", "_"), Value(parse_scalar(value), f"аргумент --{key}"))
        return root


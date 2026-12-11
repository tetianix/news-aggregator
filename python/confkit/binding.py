import dataclasses
import enum
import typing
from pathlib import Path
from typing import Any, Dict, List, Union

from confkit.errors import ConfigError

TRUE = {"true", "yes", "on", "1", "так"}
FALSE = {"false", "no", "off", "0", "ні"}
MISSING = dataclasses.MISSING


def bind(schema: Any, data: Any, path: str = "") -> Any:
    try:
        return _convert(schema, data)
    except ConfigError as error:
        raise error.at(path) if path else error


def _convert(kind: Any, value: Any) -> Any:
    origin = typing.get_origin(kind)
    args = typing.get_args(kind)
    if kind is Any:
        return value
    if origin is Union:
        options = [arg for arg in args if arg is not type(None)]
        if value is None and len(options) < len(args):
            return None
        errors = []
        for option in options:
            try:
                return _convert(option, value)
            except ConfigError as error:
                errors.append(error.message)
        raise ConfigError(errors[0] if len(errors) == 1 else "значення не підходить: " + "; ".join(errors))
    if origin is typing.Literal:
        for allowed in args:
            if value == allowed or (isinstance(value, str) and str(allowed) == value.strip()):
                return allowed
        raise ConfigError(f"має бути одне з: {', '.join(map(str, args))}, а не «{value}»")
    if origin in (list, List, tuple, set):
        if not isinstance(value, (list, tuple)):
            raise ConfigError(f"має бути списком, а не «{value}»")
        item_kind = args[0] if args else Any
        items = []
        for index, item in enumerate(value):
            try:
                items.append(_convert(item_kind, item))
            except ConfigError as error:
                raise error.at(f"[{index}]") from None
        return origin(items) if origin in (tuple, set) else items
    if origin in (dict, Dict):
        if not isinstance(value, dict):
            raise ConfigError("має бути набором полів")
        value_kind = args[1] if len(args) == 2 else Any
        result = {}
        for key, item in value.items():
            try:
                result[str(key)] = _convert(value_kind, item)
            except ConfigError as error:
                raise error.at(str(key)) from None
        return result
    if dataclasses.is_dataclass(kind):
        return _bind_dataclass(kind, value)
    if isinstance(kind, type) and issubclass(kind, enum.Enum):
        if isinstance(value, kind):
            return value
        for member in kind:
            if value == member.value or (isinstance(value, str) and value.strip().lower() in (member.name.lower(), str(member.value).lower())):
                return member
        raise ConfigError(f"має бути одне з: {', '.join(str(m.value) for m in kind)}, а не «{value}»")
    if kind is bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, str)) and str(value).strip().lower() in TRUE | FALSE:
            return str(value).strip().lower() in TRUE
        raise ConfigError(f"має бути true або false, а не «{value}»")
    if kind is int:
        if isinstance(value, bool):
            raise ConfigError(f"має бути цілим числом, а не «{value}»")
        try:
            number = float(value) if isinstance(value, float) else int(str(value).strip())
        except (TypeError, ValueError):
            raise ConfigError(f"має бути цілим числом, а не «{value}»") from None
        if isinstance(number, float) and not number.is_integer():
            raise ConfigError(f"має бути цілим числом, а не «{value}»")
        return int(number)
    if kind is float:
        if isinstance(value, bool):
            raise ConfigError(f"має бути числом, а не «{value}»")
        try:
            return float(str(value).strip().replace(",", "."))
        except (TypeError, ValueError):
            raise ConfigError(f"має бути числом, а не «{value}»") from None
    if kind is str:
        if isinstance(value, (dict, list)):
            raise ConfigError("має бути рядком")
        return "" if value is None else str(value)
    if kind is Path:
        return Path(str(value))
    if isinstance(kind, type) and isinstance(value, kind):
        return value
    try:
        return kind(value)
    except Exception:
        raise ConfigError(f"не вдалося перетворити «{value}» на {getattr(kind, '__name__', kind)}") from None


def _bind_dataclass(kind: Any, value: Any) -> Any:
    if dataclasses.is_dataclass(value) and isinstance(value, kind):
        return value
    if not isinstance(value, dict):
        raise ConfigError(f"має бути набором полів, а не «{value}»")
    hints = typing.get_type_hints(kind)
    fields = {field.name: field for field in dataclasses.fields(kind) if field.init}
    unknown = [key for key in value if key not in fields]
    if unknown:
        known = ", ".join(fields)
        raise ConfigError(f"невідоме поле, можливі поля: {known}", str(unknown[0]))
    arguments = {}
    for name, field in fields.items():
        if name in value:
            try:
                arguments[name] = _convert(hints[name], value[name])
            except ConfigError as error:
                raise error.at(name) from None
        elif field.default is MISSING and field.default_factory is MISSING:
            raise ConfigError("обов'язкове поле не задано", name)
    try:
        return kind(**arguments)
    except ConfigError:
        raise
    except (ValueError, TypeError) as error:
        raise ConfigError(str(error)) from None

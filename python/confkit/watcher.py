from typing import Any, Callable, List, Optional

from confkit.builder import ConfigBuilder
from confkit.errors import ConfigError


class ConfigWatcher:
    def __init__(self, builder: ConfigBuilder):
        self._builder = builder
        self._listeners: List[Callable[[Any], None]] = []
        self._error_listeners: List[Callable[[ConfigError], None]] = []
        self._versions = self._snapshot()
        self.current: Any = builder.build()

    def subscribe(self, listener: Callable[[Any], None]) -> None:
        self._listeners.append(listener)

    def unsubscribe(self, listener: Callable[[Any], None]) -> None:
        self._listeners.remove(listener)

    def on_error(self, listener: Callable[[ConfigError], None]) -> None:
        self._error_listeners.append(listener)

    def check(self) -> bool:
        versions = self._snapshot()
        if versions == self._versions:
            return False
        self._versions = versions
        try:
            config = self._builder.build()
        except ConfigError as error:
            for listener in self._error_listeners:
                listener(error)
            return False
        if config == self.current:
            return False
        self.current = config
        for listener in list(self._listeners):
            listener(config)
        return True

    def _snapshot(self) -> List[Optional[Any]]:
        return [source.version() for source in self._builder.sources]

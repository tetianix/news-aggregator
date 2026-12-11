import sys
from typing import Any, Generic, List, Mapping, Optional, Sequence, Type, TypeVar

from confkit.binding import bind
from confkit.chain import SourceChain
from confkit.errors import ConfigError
from confkit.sources import ArgsSource, ConfigSource, DefaultsSource, DictSource, EnvSource, FileSource
from confkit.tree import Section

T = TypeVar("T")


class ConfigBuilder(Generic[T]):
    def __init__(self, schema: Optional[Type[T]] = None):
        self.schema = schema
        self._sources: List[ConfigSource] = []

    def add(self, source: ConfigSource) -> "ConfigBuilder[T]":
        self._sources.append(source)
        return self

    def defaults(self, values: Any = None) -> "ConfigBuilder[T]":
        return self.add(DefaultsSource(values if values is not None else self.schema))

    def mapping(self, data: Mapping, name: str = "словник") -> "ConfigBuilder[T]":
        return self.add(DictSource(data, name))

    def file(self, path, optional: bool = False) -> "ConfigBuilder[T]":
        return self.add(FileSource(path, optional))

    def env(self, prefix: str = "", aliases: Optional[Mapping[str, str]] = None,
            environ: Optional[Mapping[str, str]] = None) -> "ConfigBuilder[T]":
        return self.add(EnvSource(prefix, aliases=aliases, environ=environ))

    def args(self, argv: Optional[Sequence[str]] = None, aliases: Optional[Mapping[str, str]] = None) -> "ConfigBuilder[T]":
        return self.add(ArgsSource(sys.argv[1:] if argv is None else argv, aliases))

    @property
    def sources(self) -> List[ConfigSource]:
        return list(self._sources)

    def tree(self) -> Section:
        return SourceChain(self._sources).collect()

    def explain(self, path: str) -> Optional[str]:
        chain = SourceChain(self._sources)
        parts = [part.split("[")[0] for part in path.split(".")]
        while parts:
            found = chain.resolve(".".join(parts))
            if found is not None:
                return found[1]
            parts.pop()
        return None

    def build(self, schema: Optional[Type[T]] = None) -> T:
        target = schema or self.schema
        data = self.tree().to_plain()
        if target is None:
            return data
        try:
            return bind(target, data)
        except ConfigError as error:
            origin = self.explain(error.path) if error.path else None
            if origin:
                raise ConfigError(f"{error.message} (взято з: {origin})", error.path) from None
            raise

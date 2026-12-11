from typing import List, Optional, Tuple

from confkit.sources import ConfigSource
from confkit.tree import Node, Section, Value


class SourceLink:
    def __init__(self, source: ConfigSource, next_link: Optional["SourceLink"] = None):
        self.source = source
        self.next = next_link
        self._tree: Optional[Section] = None

    def tree(self) -> Section:
        if self._tree is None:
            self._tree = self.source.load()
        return self._tree

    def resolve(self, path: str) -> Optional[Tuple[Node, str]]:
        node = self.tree().find(path)
        if node is not None:
            return node, getattr(node, "origin", "") or self.source.name
        return self.next.resolve(path) if self.next else None

    def collect(self) -> Section:
        below = self.next.collect() if self.next else Section()
        merged = below.overlay(self.tree())
        return merged if isinstance(merged, Section) else Section()


class SourceChain:
    def __init__(self, sources: List[ConfigSource]):
        self.sources = list(sources)
        self.head: Optional[SourceLink] = None
        for source in self.sources:
            self.head = SourceLink(source, self.head)

    def collect(self) -> Section:
        return self.head.collect() if self.head else Section()

    def resolve(self, path: str) -> Optional[Tuple[object, str]]:
        found = self.head.resolve(path) if self.head else None
        if found is None:
            return None
        node, origin = found
        return (node.value if isinstance(node, Value) else node.to_plain()), origin

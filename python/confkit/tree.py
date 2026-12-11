from abc import ABC, abstractmethod
from typing import Any, Dict, Iterator, Optional, Tuple


class Node(ABC):
    @abstractmethod
    def to_plain(self) -> Any:
        pass

    @abstractmethod
    def overlay(self, other: "Node") -> "Node":
        pass


class Value(Node):
    def __init__(self, value: Any, origin: str = ""):
        self.value = value
        self.origin = origin

    def to_plain(self) -> Any:
        return self.value

    def overlay(self, other: Node) -> Node:
        return other

    def __repr__(self) -> str:
        return f"Value({self.value!r} from {self.origin})"


class Section(Node):
    def __init__(self, origin: str = ""):
        self.origin = origin
        self._children: Dict[str, Node] = {}

    @classmethod
    def from_plain(cls, data: Any, origin: str = "") -> Node:
        if isinstance(data, dict):
            section = cls(origin)
            for key, value in data.items():
                section[str(key)] = cls.from_plain(value, origin)
            return section
        return Value(data, origin)

    def __setitem__(self, key: str, node: Node) -> None:
        self._children[key] = node

    def __getitem__(self, key: str) -> Node:
        return self._children[key]

    def __contains__(self, key: str) -> bool:
        return key in self._children

    def __iter__(self) -> Iterator[Tuple[str, Node]]:
        return iter(self._children.items())

    def __len__(self) -> int:
        return len(self._children)

    def find(self, path: str) -> Optional[Node]:
        node: Node = self
        for part in [part for part in path.split(".") if part]:
            if not isinstance(node, Section) or part not in node:
                return None
            node = node[part]
        return node

    def set_path(self, path: str, node: Node) -> None:
        parts = [part for part in path.split(".") if part]
        current = self
        for part in parts[:-1]:
            child = current._children.get(part)
            if not isinstance(child, Section):
                child = Section(node_origin(node))
                current[part] = child
            current = child
        current[parts[-1]] = node

    def overlay(self, other: Node) -> Node:
        if not isinstance(other, Section):
            return other
        merged = Section(other.origin or self.origin)
        for key, node in self:
            merged[key] = node
        for key, node in other:
            merged[key] = merged[key].overlay(node) if key in merged else node
        return merged

    def to_plain(self) -> Dict[str, Any]:
        return {key: node.to_plain() for key, node in self}


def node_origin(node: Node) -> str:
    return getattr(node, "origin", "")

import importlib.util
import os
import tempfile
import time
import unittest
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Set, Tuple, Union

from confkit import ArgsSource, ConfigBuilder, ConfigError, ConfigWatcher, EnvSource, Section, bind


class Level(Enum):
    LOW = "low"
    HIGH = "high"


@dataclass
class Server:
    host: str = "localhost"
    port: int = 8080
    debug: bool = False


@dataclass
class Item:
    name: str
    kind: Literal["a", "b"] = "a"


@dataclass
class Settings:
    server: Server = field(default_factory=Server)
    items: List[Item] = field(default_factory=list)
    ratio: float = 0.5
    level: Level = Level.LOW
    tags: Dict[str, int] = field(default_factory=dict)
    note: Optional[str] = None

    def __post_init__(self):
        if not 0 <= self.ratio <= 1:
            raise ValueError("ratio має бути від 0 до 1")


def write(folder: str, name: str, text: str) -> Path:
    path = Path(folder) / name
    path.write_text(text, encoding="utf-8")
    return path


class PriorityTest(unittest.TestCase):
    def test_later_sources_win(self):
        with tempfile.TemporaryDirectory() as folder:
            path = write(folder, "app.yaml", "server:\n  host: example.com\n  port: 9000\nratio: 0.1\n")
            builder = (ConfigBuilder(Settings).defaults().file(path)
                       .env("APP", environ={"APP__SERVER__PORT": "9100", "APP__RATIO": "0.2"})
                       .args(["--ratio=0.3"]))
            settings = builder.build()
        self.assertEqual(settings.server.host, "example.com")
        self.assertEqual(settings.server.port, 9100)
        self.assertEqual(settings.ratio, 0.3)
        self.assertFalse(settings.server.debug)

    def test_explain_names_the_source(self):
        builder = (ConfigBuilder(Settings).defaults().mapping({"server": {"host": "a"}}, "файл")
                   .env("APP", environ={"APP__SERVER__PORT": "1"}))
        self.assertEqual(builder.explain("server.port"), "змінна APP__SERVER__PORT")
        self.assertEqual(builder.explain("server.host"), "файл")
        self.assertEqual(builder.explain("ratio"), "значення за замовчуванням")
        self.assertIsNone(builder.explain("missing"))

    def test_nested_sections_are_merged(self):
        low = Section.from_plain({"server": {"host": "a", "port": 1}, "items": [1]})
        high = Section.from_plain({"server": {"port": 2}, "items": [2, 3]})
        self.assertEqual(low.overlay(high).to_plain(), {"server": {"host": "a", "port": 2}, "items": [2, 3]})


class FormatsTest(unittest.TestCase):
    def test_all_formats_give_same_settings(self):
        texts = {
            "c.yaml": "server:\n  port: 81\nitems:\n  - name: x\n",
            "c.json": '{"server": {"port": 81}, "items": [{"name": "x"}]}',
        }
        if importlib.util.find_spec("tomllib"):
            texts["c.toml"] = "items = [{name = \"x\"}]\n[server]\nport = 81\n"
        with tempfile.TemporaryDirectory() as folder:
            for name, text in texts.items():
                settings = ConfigBuilder(Settings).defaults().file(write(folder, name, text)).build()
                self.assertEqual((settings.server.port, settings.items[0].name), (81, "x"), name)
            ini = ConfigBuilder(Settings).defaults().file(write(folder, "c.ini", "[server]\nport = 81\ndebug = yes\n")).build()
        self.assertEqual((ini.server.port, ini.server.debug), (81, True))

    def test_file_errors(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ConfigError, "bad.yaml: помилка YAML у рядку"):
                ConfigBuilder(Settings).file(write(folder, "bad.yaml", "server:\n  port: [1\n")).build()
            with self.assertRaisesRegex(ConfigError, "невідомий формат"):
                ConfigBuilder(Settings).file(write(folder, "c.txt", "x")).build()
            with self.assertRaisesRegex(ConfigError, "не знайдено"):
                ConfigBuilder(Settings).file(Path(folder) / "none.yaml").build()
            settings = ConfigBuilder(Settings).defaults().file(Path(folder) / "none.yaml", optional=True).build()
        self.assertEqual(settings.server.port, 8080)


class BindingTest(unittest.TestCase):
    def test_types_are_converted(self):
        settings = bind(Settings, {"server": {"port": "81", "debug": "так"}, "ratio": "0,25", "level": "HIGH",
                                   "tags": {"a": "1"}, "note": None})
        self.assertEqual(settings.server.port, 81)
        self.assertTrue(settings.server.debug)
        self.assertEqual(settings.ratio, 0.25)
        self.assertEqual(settings.level, Level.HIGH)
        self.assertEqual(settings.tags, {"a": 1})
        self.assertIsNone(settings.note)

    def test_errors_show_the_path(self):
        cases = [
            ({"items": [{"name": "x"}, {"name": "y", "kind": "c"}]}, "items[1].kind: має бути одне з: a, b"),
            ({"server": {"prot": 1}}, "server.prot: невідоме поле"),
            ({"items": [{}]}, "items[0].name: обов'язкове поле"),
            ({"server": {"port": "abc"}}, "server.port: має бути цілим числом"),
            ({"ratio": 2}, "ratio має бути від 0 до 1"),
        ]
        for data, message in cases:
            with self.assertRaises(ConfigError) as caught:
                bind(Settings, data)
            self.assertIn(message, str(caught.exception))

    def test_simple_types(self):
        cases = [
            (Any, {"x": 1}, {"x": 1}),
            (bool, True, True),
            (bool, 0, False),
            (bool, " Yes ", True),
            (int, 7.0, 7),
            (int, " 12 ", 12),
            (float, 3, 3.0),
            (str, None, ""),
            (str, 5, "5"),
            (Path, "logs/app.log", Path("logs/app.log")),
            (Level, Level.HIGH, Level.HIGH),
            (Level, "low", Level.LOW),
            (Literal[1, 2], "2", 2),
            (Tuple[int, ...], ["1", "2"], (1, 2)),
            (Set[str], ["a", "a"], {"a"}),
            (Union[int, str], "x", "x"),
            (Union[int, str], "5", 5),
            (Optional[int], None, None),
            (Server, Server(port=1), Server(port=1)),
            (complex, "1+2j", 1 + 2j),
        ]
        for kind, value, expected in cases:
            with self.subTest(kind=kind, value=value):
                self.assertEqual(bind(kind, value), expected)

    def test_wrong_values_are_explained(self):
        cases = [
            (bool, "може", "true або false"),
            (bool, 2.5, "true або false"),
            (int, True, "цілим числом"),
            (int, 2.5, "цілим числом"),
            (int, None, "цілим числом"),
            (float, False, "числом"),
            (float, "пів", "числом"),
            (str, {"a": 1}, "рядком"),
            (Level, "middle", "low, high"),
            (List[int], "1,2", "списком"),
            (Dict[str, int], [1], "набором полів"),
            (Server, "localhost", "набором полів"),
            (Union[int, float], "x", "значення не підходить"),
            (complex, "не число", "не вдалося перетворити"),
        ]
        for kind, value, message in cases:
            with self.subTest(kind=kind, value=value):
                with self.assertRaises(ConfigError) as caught:
                    bind(kind, value)
                self.assertIn(message, str(caught.exception))

    def test_nested_errors_point_to_the_item(self):
        with self.assertRaises(ConfigError) as caught:
            bind(Dict[str, List[int]], {"ports": [80, "x"]}, "server")
        self.assertEqual(caught.exception.path, "server.ports[1]")

    def test_config_error_from_constructor_is_kept(self):
        @dataclass
        class Strict:
            name: str = ""

            def __post_init__(self):
                if self.name == "admin":
                    raise ConfigError("це ім'я зайняте", "name")

        with self.assertRaises(ConfigError) as caught:
            bind(Strict, {"name": "admin"})
        self.assertEqual((caught.exception.path, caught.exception.message), ("name", "це ім'я зайняте"))

    def test_error_names_the_source(self):
        builder = ConfigBuilder(Settings).defaults().env("APP", environ={"APP__SERVER__PORT": "x"})
        with self.assertRaisesRegex(ConfigError, "взято з: змінна APP__SERVER__PORT"):
            builder.build()


class EnvAndArgsTest(unittest.TestCase):
    def test_env_aliases_and_json_values(self):
        tree = EnvSource("APP", aliases={"PORT": "server.port"},
                         environ={"PORT": "70", "APP__ITEMS": '[{"name": "x"}]', "OTHER": "1"}).load().to_plain()
        self.assertEqual(tree, {"server": {"port": "70"}, "items": [{"name": "x"}]})

    def test_args_forms(self):
        source = ArgsSource(["run", "--server.port", "90", "--server-host=h", "--ratio=0.4"], aliases={"server-host": "server.host"})
        self.assertEqual(source.load().to_plain(), {"server": {"port": "90", "host": "h"}, "ratio": "0.4"})
        self.assertEqual(source.rest, ["run"])
        with self.assertRaisesRegex(ConfigError, "немає значення"):
            ArgsSource(["--ratio"]).load()


class WatcherTest(unittest.TestCase):
    def test_notifies_on_change_and_keeps_old_config_on_error(self):
        with tempfile.TemporaryDirectory() as folder:
            path = write(folder, "app.json", '{"server": {"port": 1}}')
            watcher = ConfigWatcher(ConfigBuilder(Settings).defaults().file(path))
            seen, errors = [], []
            watcher.subscribe(lambda settings: seen.append(settings.server.port))
            watcher.on_error(errors.append)
            self.assertFalse(watcher.check())
            time.sleep(0.01)
            path.write_text('{"server": {"port": 2}}', encoding="utf-8")
            os.utime(path, None)
            self.assertTrue(watcher.check())
            path.write_text('{"server": {"port": "x"}}', encoding="utf-8")
            os.utime(path, (time.time() + 5, time.time() + 5))
            self.assertFalse(watcher.check())
        self.assertEqual(seen, [2])
        self.assertEqual(len(errors), 1)
        self.assertEqual(watcher.current.server.port, 2)


class AppConfigTest(unittest.TestCase):
    def test_example_config_and_overrides(self):
        from app.config import config_builder, rule_expression
        settings = config_builder(["--digest.period", "week", "--rule", "tag:python"]).build()
        self.assertEqual(settings.digest.period, "week")
        self.assertEqual(rule_expression(settings), "tag:python")
        self.assertGreaterEqual(len(settings.sources), 3)
        self.assertEqual({source.type for source in settings.sources}, {"rss", "atom", "json"})
        from urllib.parse import urlparse
        from app.bridge.rule_server import DEFAULT_URL
        self.assertNotEqual(settings.web.port, urlparse(DEFAULT_URL).port)

    def test_bad_source_is_reported(self):
        from app.config import config_from_dict
        with self.assertRaisesRegex(ConfigError, "sources\\[0\\].type"):
            config_from_dict({"sources": [{"name": "x", "url": "https://x", "type": "rdf"}]})
        with self.assertRaisesRegex(ConfigError, "http://"):
            config_from_dict({"sources": [{"name": "x", "url": "x.com"}]})


if __name__ == "__main__":
    unittest.main()

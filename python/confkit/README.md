# confkit

Невелика бібліотека конфігурацій. Збирає налаштування з кількох джерел і перетворює їх на типізовані об'єкти (dataclass). Не залежить від агрегатора новин, її можна взяти в будь-який інший проєкт.

## Що вміє

- **Джерела з пріоритетом.** Значення за замовчуванням, файл, змінні оточення, аргументи командного рядка. Кожне наступне джерело перекриває попереднє, а вкладені секції зливаються, а не замінюються цілком.
- **Формати файлів:** YAML, JSON, TOML (з Python 3.11), INI. Новий формат додається класом-нащадком `FormatReader` і викликом `register`.
- **Типізація.** Поля dataclass перетворюються на `int`, `float`, `bool`, `str`, `Path`, `Enum`, `Literal`, `Optional`, `List`, `Dict` і вкладені dataclass. Перевірки діапазонів пишуться в `__post_init__`.
- **Зрозумілі помилки.** Шлях до поля і джерело, з якого прийшло значення: `digest.period: має бути одне з: day, week, а не «month» (взято з: змінна FEEDWISE__DIGEST__PERIOD)`. Невідомі поля теж вважаються помилкою, щоб одруківки не губилися.
- **Перезавантаження.** `ConfigWatcher` помічає зміну файлу, перечитує налаштування і повідомляє підписників. Якщо в новій версії помилка, лишається попередня.

## Приклад

```python
from dataclasses import dataclass, field
from typing import List, Literal

from confkit import ConfigBuilder


@dataclass
class Server:
    host: str = "localhost"
    port: int = 8080


@dataclass
class Settings:
    server: Server = field(default_factory=Server)
    mode: Literal["dev", "prod"] = "dev"
    tags: List[str] = field(default_factory=list)


builder = (ConfigBuilder(Settings)
           .defaults()
           .file("settings.yaml", optional=True)
           .env("APP")
           .args())
settings = builder.build()
print(settings.server.port, builder.explain("server.port"))
```

Змінна `APP__SERVER__PORT=9000` або аргумент `--server.port 9000` перекриють значення з файлу.

## Будова

| Клас | Роль | Патерн |
|---|---|---|
| `ConfigBuilder` | покроково збирає список джерел і будує об'єкт | Builder |
| `SourceChain`, `SourceLink` | джерела з'єднані в ланцюжок за пріоритетом; пошук значення йде від найвищого | Chain of Responsibility |
| `Section`, `Value` | дерево налаштувань: секції містять секції або значення | Composite |
| `JsonReader`, `YamlReader`, `TomlReader`, `IniReader` | зводять різні формати файлів до одного дерева | Adapter |
| `ConfigWatcher` | повідомляє підписників про нову версію налаштувань | Observer |
| `bind` | перетворює дерево на dataclass з перевіркою типів | |

Тести: `python -m unittest tests.test_confkit`.

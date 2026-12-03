# news-aggregator

Агрегатор новин з правилами фільтрації і дайджестом.

Програма бере новини з RSS, Atom і JSON Feed, фільтрує їх за моїми правилами
(наприклад `(python OR ШІ) AND NOT політика`), прибирає дублікати і надсилає
дайджест у Telegram. Новини зберігаються локально, тому без інтернету
можна дивитись те, що вже завантажилось.

## Основний сценарій

1. Програма бере стрічки з кількох сайтів (RSS, Atom, JSON Feed), список задається в `config/config.yaml`.
2. Кожну новину перетворює в картку `Article`: назва, посилання, автор, дата, текст.
3. Кожна новина перевіряється правилом, наприклад `(python OR ШІ) AND NOT політика`. Перевірка на C++.
4. C++ знаходить однакові новини з різних сайтів, і з кожної групи в дайджест іде одна.
5. Новини, що лишилися, збираються в одну добірку (дайджест).
6. Дайджест надсилається в Telegram.

Спочатку це працювало для однієї стрічки і одного слова. Зараз є кілька джерел, всі три формати,
складні правила і пошук дублікатів, далі кеш і інтерфейс.

## Функції

- джерела RSS, Atom, JSON Feed
- фільтри за ключовими словами, джерелом, автором і датою, з І / АБО / НЕ
- пошук дублікатів і схожих новин з різних сайтів (шинглування, коефіцієнт Жаккара)
- дайджест за період зі статистикою по джерелах і ключових словах
- доставка в Telegram
- кеш і офлайн-режим
- інтерфейс у терміналі (Textual)

## Аналоги

| | Feedly | Inoreader | Google News |
|---|---|---|---|
| Що це | RSS-читалка | RSS-читалка з правилами | агрегатор від Google |
| Свої правила | приховування за словами | є, з лімітами | немає, тільки теми |
| Дублікати | є | по посиланню або заголовку (Pro) | групує одну подію в Full Coverage |
| Безкоштовно | до 100 джерел | до 150 стрічок | так |

**Feedly** і **Inoreader** це звичайні RSS-читалки: підписуєшся на сайти і читаєш стрічку.
Фільтри там є, але пошук дублікатів і складніші правила в основному платні.
Inoreader шукає дублікати по посиланню або по заголовку, тому якщо назву трохи
змінили, він може не зрозуміти, що це та сама новина.

**Google News** працює інакше: новини підбирає сам Google за твоїми інтересами,
ти тільки обираєш теми. Своє правило типу «python, але без політики» там не задаси.

**Що в мене інакше:**
- дублікати шукаються за текстом новини (шинглування і коефіцієнт Жаккара), а не лише за заголовком;
- правила з І / АБО / НЕ можна задавати які завгодно, без підписки і лімітів;
- дайджест зі статистикою приходить у Telegram;
- новини зберігаються локально, тому програма працює і без інтернету.

## Бібліотеки

Погоджено з викладачем на консультації:

| Для чого | Що використовую |
|---|---|
| Читання RSS / Atom / JSON Feed | своя реалізація, вбудовані `xml.etree`, `json`, `urllib` (feedparser не використовую) |
| Telegram | aiogram |
| Зв'язок C++ і Python | REST API |
| HTTP-сервер на C++ | cpp-httplib |
| JSON у C++ | nlohmann/json |

## Архітектура

Дві програми, які спілкуються через REST API:

- **Python** (основна програма): читає стрічки, робить картки новин, збирає дайджест, надсилає в Telegram.
- **C++** (сервер на cpp-httplib): перевіряє правила і шукає дублікати.

```
Python                                   C++
config.yaml -> SourceFactory -> RssSource / AtomSource / JsonFeedSource
SourceLoader (паралельно) -> Article
RuleParser: рядок правила -> дерево JSON
CppRuleClient --POST /filter (правило + новини)--> RuleFactory -> RuleEngine
              <-------- {"matched": [...]}
CppRuleClient --POST /dedup (новини)-------------> Deduplicator (шингли, Жаккар)
              <-------- {"groups": [[...], ...]}
DuplicateMerger -> DigestBuilder -> Digest -> DigestPublisher -> ConsoleChannel, TelegramChannel
```

Python розбирає рядок правила в дерево і надсилає його разом з новинами в JSON. C++ будує з дерева об'єкти правил і повертає id новин, які підійшли. Потім Python надсилає ці новини на `/dedup`, а C++ повертає групи однакових новин.

## Діаграма класів

Класи з позначкою «план» ще не написані.

```mermaid
classDiagram
    class Article {
        +id
        +title
        +link
        +author
        +published
        +source
        +text
    }
    class FeedSource {
        <<abstract>>
        +name
        +fetch() list~Article~
    }
    class HttpFeedSource {
        <<abstract>>
        +fetch() list~Article~
        #_parse(data) list~Article~
    }
    class RssSource
    class AtomSource
    class JsonFeedSource
    class CachedSource {
        <<план>>
    }
    FeedSource <|-- HttpFeedSource
    HttpFeedSource <|-- RssSource
    HttpFeedSource <|-- AtomSource
    HttpFeedSource <|-- JsonFeedSource
    FeedSource <|-- CachedSource
    CachedSource o-- FeedSource
    FeedSource ..> Article
    class SourceFactory {
        +create(config) FeedSource
    }
    SourceFactory ..> FeedSource : створює
    class SourceLoader {
        +load() LoadResult
    }
    SourceLoader o-- FeedSource

    class RuleParser {
        +parse(expression) dict
    }
    class CppRuleClient {
        +filter(articles, rule) list~Article~
        +deduplicate(articles, size, threshold) groups
    }
    class DuplicateMerger {
        +merge(groups) MergeResult
    }
    CppRuleClient ..> RuleParser

    class Rule {
        <<abstract, C++>>
        +matches(article) bool
    }
    class KeywordRule {
        <<C++>>
    }
    class SourceRule {
        <<C++>>
    }
    class AuthorRule {
        <<C++>>
    }
    class DateRule {
        <<C++>>
    }
    class CompositeRule {
        <<abstract, C++>>
        +add(rule)
    }
    class AndRule {
        <<C++>>
    }
    class OrRule {
        <<C++>>
    }
    class NotRule {
        <<C++>>
    }
    class RuleFactory {
        <<C++>>
        +create(json) Rule
    }
    class Deduplicator {
        <<C++>>
        +group(articles) groups
    }
    class Shingler {
        <<C++>>
        +shingles(words) set
    }
    class RuleEngine {
        <<C++>>
        +filter(articles, rule) list~id~
    }
    Rule <|-- KeywordRule
    Rule <|-- SourceRule
    Rule <|-- AuthorRule
    Rule <|-- DateRule
    Rule <|-- CompositeRule
    CompositeRule <|-- AndRule
    CompositeRule <|-- OrRule
    Rule <|-- NotRule
    CompositeRule o-- Rule
    NotRule o-- Rule
    RuleFactory ..> Rule : створює
    RuleEngine ..> Rule
    Deduplicator --> Shingler
    CppRuleClient ..> RuleEngine : REST
    CppRuleClient ..> Deduplicator : REST

    class DigestBuilder {
        +build(articles, rule, duplicates) Digest
    }
    class Digest {
        +rule
        +articles
        +render(style) str
        +to_text() str
        +to_html() str
    }
    class PlainStyle {
        +bold(text)
        +link(title, url)
    }
    class HtmlStyle
    PlainStyle <|-- HtmlStyle
    Digest ..> PlainStyle
    class DigestPublisher {
        +subscribe(channel)
        +publish(digest)
    }
    class DeliveryChannel {
        <<abstract>>
        +deliver(digest)
    }
    class ConsoleChannel
    class TelegramChannel
    DigestBuilder ..> Digest
    DigestPublisher o-- DeliveryChannel
    DeliveryChannel <|-- ConsoleChannel
    DeliveryChannel <|-- TelegramChannel
```

## Патерни

| Патерн | Група | Де | Навіщо |
|---|---|---|---|
| Adapter | структурний | `FeedSource`, `RssSource`, `AtomSource`, `JsonFeedSource` | кожен формат стрічки записує новини по-своєму, а решта програми працює тільки з `Article` |
| Observer | поведінковий | `DigestPublisher`, `DeliveryChannel` | дайджест не знає, куди його шлють; канали підписуються і отримують його самі |
| Composite | структурний | `Rule`, `CompositeRule`, `AndRule`, `OrRule`, `NotRule` (C++) | правила складаються з інших правил, і з усім деревом працюємо як з одним правилом |
| Strategy | поведінковий | `PlainStyle`, `HtmlStyle` | один і той самий дайджест виводиться в консоль простим текстом, а в Telegram з HTML-розміткою; стиль передається в `render`, і `Digest` не знає, куди його виводять |
| Decorator | структурний | `CachedSource` (план) | кеш і офлайн-режим додаються поверх будь-якого джерела без його зміни |
| Factory Method | породжувальний | `SourceFactory` | джерело потрібного типу створюється з конфігу, і код, який завантажує новини, не знає про конкретні класи |

Adapter, Observer, Factory Method, Composite і Strategy вже є в коді, Decorator буде наступним.
Окрема діаграма для кожного патерну: [docs/patterns.md](docs/patterns.md).

## Ризики

- **Українські літери в C++.** У C++ немає зручної роботи з UTF-8, тому текст розбивається на слова своєю функцією `split_words`, а в нижній регістр переводиться ще в Python.
- **Різні формати стрічок.** У RSS, Atom і JSON Feed по-різному записані дати й автори, а реальні стрічки бувають неповні.
- **Поріг для дублікатів.** Яке значення Жаккара вважати дублікатом, треба підбирати на справжніх новинах.
- **C++-сервер має бути запущений.** Якщо він вимкнений, Python не зможе відфільтрувати новини. Зараз програма пише зрозуміле повідомлення, як його запустити.
- **Обмеження Telegram.** Повідомлення до 4096 символів, тому в дайджесті поки максимум 20 новин.
- **Мережа.** Без інтернету стрічка не завантажиться, поки немає кешу.

## Що зараз працює

Кілька джерел з конфігу (RSS, Atom, JSON Feed) завантажуються паралельно → картки `Article` → C++ перевіряє правило з І / АБО / НЕ → C++ шукає дублікати → дайджест, згрупований за джерелами, зі статистикою → консоль і Telegram.

Якщо якийсь сайт не відповідає, програма пише про це в консоль і працює з рештою джерел.

<img src="docs/screenshots/telegram-digest.png" width="300" alt="Дайджест у Telegram">

## Кілька джерел

Як це працює:

**1. Список джерел у конфігу.** Не в коді, а у файлі `config/config.yaml`: назва, тип і адреса кожного джерела.

```yaml
sources:
  - name: DOU
    type: rss
    url: https://dou.ua/feed/
  - name: AIN.UA
    type: rss
    url: https://ain.ua/feed/
  - name: CPython releases
    type: atom
    url: https://github.com/python/cpython/releases.atom
  - name: JSON Feed
    type: json
    url: https://www.jsonfeed.org/feed.json
```

**2. Потрібний клас створює фабрика.** `SourceFactory` дивиться на поле `type` і створює `RssSource`, `AtomSource` або `JsonFeedSource`. Щоб додати новий формат, досить нового класу і одного рядка у фабриці (Factory Method). Завантаження сторінки спільне для всіх форматів і лежить у `HttpFeedSource`, кожен формат пише тільки свій `_parse`.

**3. Джерела завантажуються паралельно.** `SourceLoader` качає сайти одночасно в кількох потоках (`ThreadPoolExecutor`), а не по черзі, тому повільний сайт не затримує інші.

**4. Одне джерело не ламає все.** Якщо сайт не відповідає, помилка пишеться в консоль, а решта джерел працює як звичайно. Далі новини такого джерела братимуться з кешу в SQLite.

**5. Усі новини йдуть в один список.** У кожної картки `Article` є поле `source`, тому завжди видно, звідки новина. Дайджест групує новини за джерелами і внизу показує, скільки новин прийшло з кожного. C++ шукає дублікати між джерелами, і під новиною видно, на яких ще сайтах вона була.

```
config.yaml -> SourceFactory -> RssSource / AtomSource / JsonFeedSource
            -> паралельне fetch() (з кешем) -> усі Article
            -> C++: правила і дублікати -> дайджест -> Telegram
```

## Правила

Правило задається рядком у `config.yaml` (поле `match`) або через змінну `RULE`.

| Що | Приклад |
|---|---|
| слово | `python` |
| фраза | `"machine learning"` |
| джерело | `source:DOU`, `source:"CPython releases"` |
| автор | `author:hugovk` |
| дата від / до | `from:2026-11-20`, `to:2026-11-30` |
| І | `AND` або `І`, або просто два слова поруч |
| АБО | `OR` або `АБО` |
| НЕ | `NOT` або `НЕ` |
| дужки | `(python OR ШІ) AND NOT політика` |

Python розбирає рядок у дерево (`RuleParser`), а C++ з цього дерева будує об'єкти `AndRule`, `OrRule`, `NotRule`, `KeywordRule` та інші (`RuleFactory`) і перевіряє кожну новину (Composite). Слова шукаються цілими, тому `ai` не знайдеться всередині `said`.

## Дублікати

Одна новина часто є на кількох сайтах. C++ розбиває текст кожної новини на шингли (по 2 слова поспіль) і рахує коефіцієнт Жаккара для кожної пари: частку спільних шинглів серед усіх. Якщо він не менший за `threshold` з конфігу (зараз 0.5), новини потрапляють в одну групу. У дайджест іде одна новина з групи, а під нею написано, на яких ще сайтах вона була.

```yaml
dedup:
  shingle_size: 2
  threshold: 0.5
```

## Далі

- кеш і офлайн-режим (Decorator)
- найчастіші ключові слова в дайджесті
- інтерфейс у терміналі

## Запуск

Потрібні Python 3.9+, CMake і компілятор C++.

**1. Конфіг**

```
cp config/config.example.yaml config/config.yaml
```

У `config.yaml` можна змінити список джерел. Якщо файлу немає, береться `config.example.yaml`.

**2. C++-сервер**

```
cd cpp
cmake -S . -B build
cmake --build build
./build/rule_server
```

**3. Python (в іншому вікні терміналу)**

```
cd python
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m app.main
```

Налаштування через змінні оточення:

| Змінна | Що це | За замовчуванням |
|---|---|---|
| `CONFIG` | шлях до конфігу | `config/config.yaml` |
| `RULE` | правило | перше правило з конфігу |
| `CPP_URL` | адреса C++-сервера | `http://127.0.0.1:8080` |
| `TELEGRAM_BOT_TOKEN` | токен бота | не задано, тоді тільки консоль |
| `TELEGRAM_CHAT_ID` | id чату | не задано |

Наприклад:

```
RULE='(python OR ШІ) AND NOT політика' python -m app.main
```

## Тести

C++ (правила, шингли, Жаккар, дублікати):

```
cd cpp
cmake --build build
./build/engine_tests
```

Python (розбір правил, злиття дублікатів):

```
cd python
python -m unittest discover tests
```

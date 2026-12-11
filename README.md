# news-aggregator

Агрегатор новин з правилами фільтрації і дайджестом.

Програма бере новини з RSS, Atom і JSON Feed, фільтрує їх за правилами
(наприклад `(python OR ШІ) AND NOT політика`), прибирає дублікати і надсилає
дайджест у Telegram. Кожен, хто підписався на бота, задає своє правило, сайти і
як часто отримувати дайджест. Новини зберігаються в SQLite, тому без інтернету
працює те, що вже завантажилось.

## Основний сценарій

1. Програма бере стрічки з кількох сайтів (RSS, Atom, JSON Feed), список задається в `config/config.yaml`.
2. Кожну новину перетворює в картку `Article`: назва, посилання, автор, дата, текст, картинка, теги.
3. Кожна новина перевіряється правилом, наприклад `(python OR ШІ) AND NOT політика`. Перевірка на C++.
4. C++ знаходить однакові новини з різних сайтів, і з кожної групи в дайджест іде одна.
5. Новини, що лишилися, збираються в одну добірку (дайджест).
6. Дайджест надсилається в Telegram кожному підписнику за його правилом: обкладинка з кількістю новин і трьома головними заголовками та кнопка, а повний дайджест з картинками відкривається в міні-застосунку.

## Функції

- джерела RSS, Atom, JSON Feed
- фільтри за ключовими словами, джерелом, автором і датою, з І / АБО / НЕ
- пошук дублікатів і схожих новин з різних сайтів (шинглування, коефіцієнт Жаккара)
- дайджест за день або тиждень, згрупований за сайтами або темами, зі статистикою по джерелах і найчастішими словами
- бот у Telegram з підписками: у кожного своє правило, сайти і період
- картинки, теги і посилання на коментарі зі стрічок
- статистика для користувача за тиждень (`/stats`) і внутрішня статистика оновлень
- кеш у SQLite, офлайн-режим і оновлення за розкладом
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
| Інтерфейс у терміналі | Textual |
| Кеш, підписники, статистика | вбудований `sqlite3` |
| Картки статистики | Pillow, шрифт DejaVu Sans (лежить у `python/app/stats/fonts`) |
| Конфіг | PyYAML |
| Зв'язок C++ і Python | REST API |
| HTTP-сервер на C++ | cpp-httplib |
| JSON у C++ | nlohmann/json |

## Архітектура

Дві програми, які спілкуються через REST API:

- **Python** (основна програма): читає стрічки, зберігає їх у SQLite, збирає дайджест, працює як бот у Telegram з міні-застосунком і як інтерфейс у терміналі.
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
DuplicateMerger -> DigestBuilder -> Digest -> консоль, Telegram, міні-застосунок, інтерфейс у терміналі

CachedSource: зберігає новини в SQLite, а без мережі віддає збережені
NewsService: спільна логіка для python -m app.main, бота, міні-застосунку і інтерфейсу
```

Є чотири способи запуску, і всі вони використовують `NewsService`:

| Команда | Що робить |
|---|---|
| `python -m app.main` | один раз оновлює сайти і виводить дайджест у консоль (і в Telegram, якщо задано чат) |
| `python -m app.bot` | бот з підписками: сам оновлює сайти за розкладом і надсилає дайджести підписникам |
| `python -m app.ui` | інтерфейс у терміналі |
| `python -m app.web` | міні-застосунок у браузері, без Telegram |

Python розбирає рядок правила в дерево і надсилає його разом з новинами в JSON. C++ будує з дерева об'єкти правил і повертає id новин, які підійшли. Потім Python надсилає ці новини на `/dedup`, а C++ повертає групи однакових новин.

## Діаграма класів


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
        +image
        +tags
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
        -inner: FeedSource
        +fetch() list~Article~
        +status() str
    }
    class ArticleRepository {
        +save(articles)
        +since(days, sources) list~Article~
    }
    CachedSource --> ArticleRepository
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
    class DigestStyle {
        <<abstract>>
        +bold(text)
        +link(title, url)
    }
    class PlainStyle
    class HtmlStyle
    DigestStyle <|-- PlainStyle
    DigestStyle <|-- HtmlStyle
    Digest ..> DigestStyle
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

    class NewsService {
        +refresh() LoadResult
        +build_digest(rule, articles, period)
        +digest_for(subscriber)
    }
    class Subscriber {
        +chat_id
        +rule
        +sources
        +period
        +change_rule(rule)
        +toggle_source(name, names)
        +choose_period(period)
    }
    class SubscriberRepository
    class StatsRepository {
        +record_delivery(chat_id, record)
        +user_summary(chat_id) UserSummary
        +run_summary() RunSummary
    }
    class FeedwiseBot {
        +run()
    }
    class NewsApp {
        <<Textual>>
    }
    NewsService --> CachedSource
    NewsService --> CppRuleClient
    NewsService --> DigestBuilder
    NewsService --> StatsRepository
    FeedwiseBot --> NewsService
    FeedwiseBot --> SubscriberRepository
    SubscriberRepository ..> Subscriber
    NewsApp --> NewsService
```

## Патерни

| Патерн | Група | Де | Навіщо |
|---|---|---|---|
| Adapter | структурний | `FeedSource`, `RssSource`, `AtomSource`, `JsonFeedSource` | кожен формат стрічки записує новини по-своєму, а решта програми працює тільки з `Article` |
| Observer | поведінковий | `DigestPublisher`, `DeliveryChannel` | дайджест не знає, куди його шлють; канали підписуються і отримують його самі |
| Composite | структурний | `Rule`, `CompositeRule`, `AndRule`, `OrRule`, `NotRule` (C++) | правила складаються з інших правил, і з усім деревом працюємо як з одним правилом |
| Strategy | поведінковий | `DigestStyle`, `PlainStyle`, `HtmlStyle` | один і той самий дайджест виводиться в консоль простим текстом, а в Telegram з HTML-розміткою; стиль передається в `render`, і `Digest` не знає, куди його виводять |
| Decorator | структурний | `CachedSource` | кеш і офлайн-режим додаються поверх будь-якого джерела без його зміни |
| Factory Method | породжувальний | `SourceFactory` | джерело потрібного типу створюється з конфігу, і код, який завантажує новини, не знає про конкретні класи |

Усі шість патернів є в коді.
Окрема діаграма для кожного патерну: [docs/patterns.md](docs/patterns.md).

## Ризики

- **Українські літери в C++.** У C++ немає зручної роботи з UTF-8, тому текст розбивається на слова своєю функцією `split_words`, а в нижній регістр переводиться ще в Python.
- **Різні формати стрічок.** У RSS, Atom і JSON Feed по-різному записані дати й автори, а реальні стрічки бувають неповні.
- **Поріг для дублікатів.** Яке значення Жаккара вважати дублікатом, треба підбирати на справжніх новинах.
- **C++-сервер має бути запущений.** Якщо він вимкнений, Python не зможе відфільтрувати новини. Зараз програма пише зрозуміле повідомлення, як його запустити.
- **Обмеження Telegram.** Повідомлення до 4096 символів, тому в дайджесті максимум 20 новин, а довгий текст ділиться на кілька повідомлень.
- **Мережа.** Без інтернету новини беруться з SQLite, тому дайджест буде тільки з того, що вже збереглося.

## Що зараз працює

Кілька джерел з конфігу (RSS, Atom, JSON Feed) завантажуються паралельно → новини зберігаються в SQLite → C++ перевіряє правило з І / АБО / НЕ → C++ шукає дублікати → дайджест за день або тиждень, згрупований за джерелами, з найчастішими словами → Telegram, консоль або інтерфейс у терміналі.

Якщо якийсь сайт не відповідає, програма бере його збережені новини і працює далі.

<img src="docs/diagrams/miniapp.png" width="600" alt="Дайджест у Telegram">

## Кілька джерел

Як це працює:

**1. Список джерел у конфігу.** Не в коді, а у файлі `config/config.yaml`: назва, тип і адреса кожного джерела. У прикладі конфігу 76 джерел: українські ІТ-медіа (DOU, AIN.UA, dev.ua…) і новини (Українська правда, Укрінформ, NV, ТСН, ЛІГА, BBC Україна…), світові новини (BBC, The Guardian, New York Times, Al Jazeera, NPR, Euronews), технології, наука (NASA, Quanta, Phys.org), спорт (ESPN), книжки (Читомо, Book Riot, Literary Hub, Reactor), б'юті й мода (Allure, Vogue, Glamour, ELLE, Glossy), новини про зірок (People, Just Jared, HELLO!, Viva), кіно, музика, ігри, дизайн, подорожі, їжа і блоги для розробників. Нове джерело додається одним записом у конфігу.

```yaml
sources:
  - name: DOU
    type: rss
    url: https://dou.ua/feed/
  - name: Real Python
    type: atom
    url: https://realpython.com/atom.xml
  - name: Daring Fireball
    type: json
    url: https://daringfireball.net/feeds/json
```

**2. Потрібний клас створює фабрика.** `SourceFactory` дивиться на поле `type` і створює `RssSource`, `AtomSource` або `JsonFeedSource`. Щоб додати новий формат, досить нового класу і одного рядка у фабриці (Factory Method). Завантаження сторінки спільне для всіх форматів і лежить у `HttpFeedSource`, кожен формат пише тільки свій `_parse`.

**3. Джерела завантажуються паралельно.** `SourceLoader` качає сайти одночасно в кількох потоках (`ThreadPoolExecutor`), а не по черзі, тому повільний сайт не затримує інші.

**4. Одне джерело не ламає все.** Якщо сайт не відповідає, `CachedSource` віддає його новини, збережені в SQLite, а решта джерел працює як звичайно.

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
| регістр | оператори можна писати й малими: `python or rust and not політика` |
| дужки | `(python OR ШІ) AND NOT політика` |

Python розбирає рядок у дерево (`RuleParser`), а C++ з цього дерева будує об'єкти `AndRule`, `OrRule`, `NotRule`, `KeywordRule` та інші (`RuleFactory`) і перевіряє кожну новину (Composite). Слова шукаються цілими, тому `ai` не знайдеться всередині `said`.

## Дублікати

Одна новина часто є на кількох сайтах. C++ розбиває текст кожної новини на шингли (по 2 слова поспіль) і рахує коефіцієнт Жаккара для кожної пари: частку спільних шинглів серед усіх. Якщо він не менший за `threshold` з конфігу (зараз 0.5), новини потрапляють в одну групу. У дайджест іде одна новина з групи, а під нею написано, на яких ще сайтах вона була.

```yaml
dedup:
  shingle_size: 2
  threshold: 0.5
```

## Що є в стрічках, крім заголовка

| Поле | RSS | Atom | JSON Feed |
|---|---|---|---|
| картинка | `enclosure`, `media:content`, `media:thumbnail`, перший `<img>` у тексті | `link rel="enclosure"`, `media:thumbnail`, `<img>` у тексті | `image`, `banner_image` |
| теги | `category` | `category` | `tags` |
| коментарі | `comments` | `link rel="replies"` | немає |

Теги показуються під новиною і працюють у правилах (`tag:python`).

## Бот у Telegram

Кожен, хто натиснув `/start`, стає підписником зі своїми налаштуваннями. Під полем вводу є кнопки «📰 Дайджест», «⚙️ Налаштування» (там кнопками змінюються правило, сайти, період, час і групування), «📊 Статистика» і «❓ Довідка». Те саме можна робити командами:

| Команда | Що робить |
|---|---|
| `/start` | підписатися |
| `/rule (python OR ШІ) AND NOT політика` | своє правило відбору |
| `/sources` | вибрати сайти кнопками |
| `/period` | дайджест щодня чи щотижня |
| `/time 09:00` | о котрій надсилати (`/time off`: у будь-який час) |
| `/group` | групувати новини за сайтами чи за темами (тегами) |
| `/digest` | дайджест прямо зараз |
| `/stats` | статистика за тиждень: текст і 4 картки-картинки |
| `/settings` | поточні налаштування |
| `/stop` | відписатися |

Бот раз на `update.interval_minutes` оновлює всі сайти, а щохвилини перевіряє, кому вже час надіслати дайджест (з урахуванням `/time` і часового поясу `bot.timezone`).

`/stats` надсилає текст і альбом з чотирьох карток (малюються через Pillow): зекономлений час з графіком по днях, тема тижня, звідки найбільше новин і хто пише першим. У тексті видно, скільки дайджестів і новин прийшло, скільки новин бот відсіяв і скільки часу на цьому зекономлено, тему тижня (слово, яке найбільше виросло порівняно з минулим тижнем), найчастіші слова, звідки найбільше новин і який сайт пише першим, коли одна новина є на кількох сайтах.

## Міні-застосунок у Telegram

У чат приходить обкладинка дайджесту (картинка з фіолетово-синім градієнтом: дата, кількість новин і три перші заголовки) з кнопкою «Відкрити дайджест». Вона (і кнопка в меню бота) відкриває сторінку прямо в Telegram, у тому ж стилі:

- **Дайджест**: картка з градієнтом, як обкладинка, з датою і кількістю новин, під нею перемикачі і правило мітками «+» і «−», нижче список з номерами, як на обкладинці, мініатюрами і «також на»; перемикачі день/тиждень і за сайтами/за темами; правило можна змінити тут же, помилку в ньому видно одразу. Натиснув на новину, і вона відкривається тут же, у міні-застосунку: картинка, заголовок і повний текст зі стрічки (`content:encoded` у RSS, `content` в Atom, `content_html` у JSON Feed), а кнопка «Читати на сайті» відкриває оригінал у браузері Telegram.
- **Мій тиждень**: ті самі чотири картки, що в `/stats`, тільки їх можна гортати, як сторіс.
- Кнопка внизу «Надіслати в чат» надсилає дайджест у чат з ботом.
- Якщо картинка не завантажилась, замість неї плитка з літерами сайту. Поки дайджест вантажиться, видно скелет сторінки. Без мережі або коли сервер не відповідає, показується останній збережений дайджест з поміткою, а якщо його немає, екран «Спробувати ще».

Сторінку і API (`/api/digest`, `/api/stats`, `/api/rule`, `/api/send`) віддає сервер на aiohttp, який запускається разом з ботом на `127.0.0.1:8090`. Кожен запит несе `initData` від Telegram, сервер перевіряє його підпис токеном бота і бере з нього користувача, тому чужий дайджест відкрити не вийде. Telegram відкриває лише HTTPS-адреси, тому на сервері перед ботом стоїть Caddy, який сам отримує сертифікат. Адресу задає `web.url` у конфігу або змінна `WEBAPP_URL`. Якщо адреси немає, бот надсилає в чат повний текстовий дайджест. Шрифт Montserrat (ліцензія OFL) лежить у `python/app/fonts`.

Подивитися сторінку локально, без Telegram:

```
cd python
python -m app.web
```

і відкрити `http://127.0.0.1:8090`. У цьому режимі немає кнопки надсилання.

## Інтерфейс у терміналі

`python -m app.ui`: зверху підсумок і правило, нижче три вкладки. Тема спокійна, темна, з одним жовтим акцентом.

- **Стрічка**: список новин (заголовок, сайт, коли вийшла); вибрана новина розгортається: автор, початок тексту, теги, де ще була.
- **Дайджест**: дайджест як стаття, з групами і клікабельними заголовками.
- **Статистика**: звідки новини, найчастіші слова, оновлення сайтів за тиждень.

| Клавіша | Дія |
|---|---|
| `↑` `↓` (або `k` `j`) | вибрати новину |
| `Enter`, `o` або подвійний клік | відкрити новину в браузері |
| `d` | зібрати дайджест за правилом з поля зверху (або Enter у полі) |
| `r` | оновити сайти |
| `p` | день / тиждень |
| `g` | групувати за сайтами чи за темами (потім `d`) |
| `t` | надіслати дайджест у Telegram |
| `1` `2` `3` | вкладки Стрічка, Дайджест, Статистика (у Дайджесті Enter теж відкриває новину) |
| `q` | вихід |

## Запуск

Потрібні Python 3.9+, CMake і компілятор C++.

**1. Конфіг**

```
cp config/config.example.yaml config/config.yaml
```

У `config.yaml` можна змінити список джерел. Якщо файлу немає, береться `config.example.yaml`.

**2. Зібрати C++-сервер**

```
cd cpp
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build
```

Запускати його окремо не обов'язково: Python сам запустить `cpp/build/rule_server`, якщо сервер ще не працює, і зупинить його при виході. Якщо потрібно, його можна запустити і вручну: `./build/rule_server`.

**3. Python**

```
cd python
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m app.main        # дайджест у консоль
python -m app.bot         # бот (потрібен TELEGRAM_BOT_TOKEN)
python -m app.ui          # інтерфейс у терміналі
python -m app.web         # міні-застосунок у браузері, без Telegram
```

База SQLite створюється сама в `data/news.db`.

Налаштування через змінні оточення:

| Змінна | Що це | За замовчуванням |
|---|---|---|
| `CONFIG` | шлях до конфігу | `config/config.yaml` |
| `RULE` | правило | перше правило з конфігу |
| `CPP_URL` | адреса C++-сервера | `http://127.0.0.1:8080` |
| `TELEGRAM_BOT_TOKEN` | токен бота | не задано, тоді тільки консоль |
| `TELEGRAM_CHAT_ID` | id чату для `app.main` і клавіші `t` в інтерфейсі | не задано |
| `PERIOD` | `day` або `week` | `digest.period` з конфігу |

Наприклад:

```
RULE='(python OR ШІ) AND NOT політика' python -m app.main
```


## Налаштування

Налаштування читає власна бібліотека [`confkit`](python/confkit/README.md) (бонусне завдання Б4). Джерела, правила і канали доставки описані декларативно в `config/config.yaml`, а програма отримує їх як типізований об'єкт `AppConfig`.

Звідки беруться значення, від слабшого до сильнішого:

1. значення за замовчуванням у `AppConfig`;
2. файл `config/config.yaml` (або `config.example.yaml`, або шлях зі змінної `CONFIG`);
3. змінні оточення `FEEDWISE__СЕКЦІЯ__ПОЛЕ`, наприклад `FEEDWISE__DIGEST__PERIOD=week`, а також короткі `RULE` і `PERIOD`;
4. аргументи командного рядка: `python -m app.main --digest.period week --rule "tag:python"`.

Якщо значення неправильне, програма пише, яке поле і звідки воно взялося:

```
Помилка в конфігу: digest.period: має бути одне з: day, week, а не «month» (взято з: змінна FEEDWISE__DIGEST__PERIOD)
```

Бот сам перечитує `config.yaml`, якщо файл змінився: нові джерела з'являються без перезапуску.

## Запуск бота на сервері

Для сервера з Ubuntu (наприклад, безкоштовна машина Oracle Cloud) є скрипт `deploy/setup.sh`. Він ставить потрібні пакети, збирає C++, ставить Python-залежності, проганяє тести, питає токен бота і запускає бота як службу `feedwise-bot`, яка сама перезапускається після збою чи перезавантаження сервера.

```
git clone https://github.com/tetianix/news-aggregator.git
bash news-aggregator/deploy/setup.sh
```

Токен зберігається на сервері у `/etc/feedwise.env`, у репозиторій він не потрапляє.

Для міні-застосунку скрипт ставить Caddy з адресою виду `https://92-5-22-197.sslip.io` (IP машини через дефіси), відкриває порти 80 і 443 у брандмауері машини і дописує `WEBAPP_URL` у `/etc/feedwise.env`. У консолі Oracle ці порти треба ще дозволити в Security List підмережі (Ingress, TCP 80 і 443 з `0.0.0.0/0`).

| Команда | Що робить |
|---|---|
| `bash ~/news-aggregator/deploy/update.sh` | забрати нову версію з GitHub, перевірити конфіг, перезібрати, прогнати тести і перезапустити |
| `systemctl status feedwise-bot` | чи працює бот |
| `journalctl -u feedwise-bot -f` | журнал бота |

## Тести

C++ (правила, шингли, Жаккар, дублікати):

```
cd cpp
cmake --build build
./build/engine_tests
```

Python (формати стрічок, правила, дублікати, дайджест, SQLite, підписники, статистика, бібліотека конфігурацій, міні-застосунок):

```
cd python
python -m unittest discover tests
```

Спершу зберіть C++: інтеграційні й наскрізні тести (`test_cpp_server`, `test_end_to_end`) запускають `cpp/build/rule_server` і без нього пропускаються. Тести в браузері (`test_browser`) потребують Playwright, вони необов'язкові:

```
pip install playwright
python -m playwright install chromium
```

| Рівень | Що перевіряє | Файли |
|---|---|---|
| модульні | окремі класи без мережі: стрічки, правила, мітки, дайджест, обкладинка, дублікати, бібліотека конфігурацій, усі тести C++ | `test_sources`, `test_rule_parser`, `test_digest`, `test_words_and_bot`, `test_duplicate_merger`, `test_publisher`, `test_confkit`, `engine_tests` |
| інтеграційні | кілька частин разом: SQLite і кеш, справжній C++-сервер, бот з імітацією Telegram, API міні-застосунку, інтерфейс у терміналі | `test_cache`, `test_cpp_server`, `test_rule_server`, `test_bot_flow`, `test_web`, `test_tui` |
| наскрізні | локальні стрічки → C++ → дайджест → бот у Telegram, офлайн-режим; міні-застосунок у справжньому браузері | `test_end_to_end`, `test_browser` |

# Патерни

## Adapter (структурний)

Кожен формат стрічки записує новини по-своєму. Адаптер перекладає свій формат у `Article`, тому решта програми не знає, звідки прийшла новина.

```mermaid
classDiagram
    class FeedSource {
        <<abstract>>
        +fetch() list~Article~
    }
    class HttpFeedSource {
        <<abstract>>
        -_url
        -_name
        +fetch() list~Article~
        -_download() bytes
        #_parse(data) list~Article~
    }
    class RssSource {
        #_parse(data) list~Article~
    }
    class AtomSource {
        #_parse(data) list~Article~
    }
    class JsonFeedSource {
        #_parse(data) list~Article~
    }
    class Article
    FeedSource <|-- HttpFeedSource
    HttpFeedSource <|-- RssSource
    HttpFeedSource <|-- AtomSource
    HttpFeedSource <|-- JsonFeedSource
    HttpFeedSource ..> Article : створює
```

## Observer (поведінковий)

Дайджест не знає, куди його шлють. Канали підписуються на `DigestPublisher` і отримують готовий дайджест. Новий канал (email, HTML) додається без зміни інших класів.

```mermaid
classDiagram
    class DigestPublisher {
        -_channels
        +subscribe(channel)
        +publish(digest)
    }
    class DeliveryChannel {
        <<abstract>>
        +deliver(digest)
    }
    class ConsoleChannel {
        +deliver(digest)
    }
    class TelegramChannel {
        -_token
        -_chat_id
        +deliver(digest)
    }
    DigestPublisher o-- DeliveryChannel
    DeliveryChannel <|-- ConsoleChannel
    DeliveryChannel <|-- TelegramChannel
```

## Composite (структурний)

Правила І / АБО / НЕ складаються з інших правил. `RuleEngine` працює з будь-яким правилом через `matches`, не знаючи, просте воно чи складене. Дерево правил будує `RuleFactory` з JSON, який надсилає Python.

```mermaid
classDiagram
    class Rule {
        <<abstract>>
        +matches(article) bool
    }
    class KeywordRule {
        -words_
        +matches(article) bool
    }
    class CompositeRule {
        <<abstract>>
        -rules_
        +add(rule)
    }
    class AndRule {
        +matches(article) bool
    }
    class OrRule {
        +matches(article) bool
    }
    class NotRule {
        -rule_
        +matches(article) bool
    }
    class RuleFactory {
        +create(json) Rule
    }
    class RuleEngine {
        +filter(articles, rule) list~id~
    }
    Rule <|-- KeywordRule
    Rule <|-- CompositeRule
    CompositeRule <|-- AndRule
    CompositeRule <|-- OrRule
    Rule <|-- NotRule
    CompositeRule o-- Rule
    NotRule o-- Rule
    RuleEngine ..> Rule
    RuleFactory ..> Rule : створює
```

## Decorator (структурний, план)

`CachedSource` обгортає будь-яке джерело: зберігає новини і віддає збережені, коли немає мережі. Саме джерело при цьому не змінюється.

```mermaid
classDiagram
    class FeedSource {
        <<abstract>>
        +fetch() list~Article~
    }
    class RssSource
    class CachedSource {
        <<план>>
        -inner: FeedSource
        -cache: ArticleCache
        +fetch() list~Article~
    }
    class ArticleCache {
        <<план>>
        +save(articles)
        +load(source) list~Article~
    }
    FeedSource <|-- RssSource
    FeedSource <|-- CachedSource
    CachedSource o-- FeedSource
    CachedSource --> ArticleCache
```

## Factory Method (породжувальний)

Джерела описані в конфігу полем `type`. `SourceFactory` за ним створює потрібний клас, тому код, який завантажує новини, працює тільки з `FeedSource` і не знає про конкретні формати. Новий формат додається новим класом і одним рядком у фабриці.

```mermaid
classDiagram
    class SourceFactory {
        +create(config) FeedSource
    }
    class FeedSource {
        <<abstract>>
        +fetch() list~Article~
    }
    class RssSource
    class AtomSource
    class JsonFeedSource
    SourceFactory ..> FeedSource : створює
    FeedSource <|-- RssSource
    FeedSource <|-- AtomSource
    FeedSource <|-- JsonFeedSource
```

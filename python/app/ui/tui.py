import os
from datetime import datetime, timezone
from typing import List, Optional

from rich.text import Text
from textual import events, on, work
from textual.app import App, ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.binding import Binding
from textual.theme import Theme
from textual.widgets import Footer, Input, OptionList, Static, TabbedContent, TabPane
from textual.widgets.option_list import Option

from app.bridge.cpp_rule_client import RuleServerError
from app.config import PERIOD_LABELS
from app.digest.digest import Digest, topic_of
from app.filters.rule_parser import RuleSyntaxError
from app.filters.rule_view import rule_chips
from app.models.article import Article
from app.service import NewsService

FEED_LIMIT = 100
SNIPPET = 200
ACCENT = "#a8b8ff"
SOURCE = "#c9c6e8"
TAG = "#8f8ca6"
ALSO = "#8f8ca6"
MUTED = "#8f8ca6"
WANTED = "#7ee2a8"
SKIPPED = "#ff8fa3"
THEME = Theme(
    name="feedwise",
    primary="#7c6cf2",
    secondary="#4b3fb0",
    accent=ACCENT,
    foreground="#f2f2f7",
    background="#14121d",
    surface="#1f1c2e",
    panel="#2a2540",
    warning="#f3c969",
    error="#ff8fa3",
    success=WANTED,
    dark=True,
)


def when(published: Optional[datetime], now: Optional[datetime] = None) -> str:
    if published is None:
        return ""
    now = now or datetime.now(timezone.utc)
    if published.tzinfo is None:
        published = published.replace(tzinfo=timezone.utc)
    minutes = int((now - published).total_seconds() // 60)
    local = published.astimezone()
    if minutes < 1:
        return "щойно"
    if minutes < 60:
        return f"{minutes} хв тому"
    if minutes < 24 * 60:
        return f"{minutes // 60} год тому"
    if minutes < 48 * 60:
        return f"вчора {local:%H:%M}"
    return f"{local:%d.%m %H:%M}"


def snippet(text: str) -> str:
    return text if len(text) <= SNIPPET else text[:SNIPPET].rsplit(" ", 1)[0] + "…"


class NewsCard(Static, can_focus=True):
    BINDINGS = [
        Binding("down,j", "app.move(1)", "Далі", show=False),
        Binding("up,k", "app.move(-1)", "Назад", show=False),
        Binding("enter", "app.open_link", "Відкрити"),
    ]

    def __init__(self, article: Article, label: str):
        super().__init__(self._render_card(article, label, False), classes="card")
        self.article = article
        self.label = label

    @staticmethod
    def _render_card(article: Article, label: str, expanded: bool) -> Text:
        card = Text()
        card.append(article.title + "\n", style="bold")
        meta = [label, when(article.published)]
        if article.also_in:
            meta.append(f"+{len(article.also_in)}")
        card.append(" · ".join(part for part in meta if part), style=MUTED)
        if expanded:
            if article.author:
                card.append(" · " + article.author, style=MUTED)
            if article.also_in:
                card.append("\nтакож на " + ", ".join(article.also_in), style=MUTED)
            if article.text and article.text.strip() != article.title.strip():
                card.append("\n" + snippet(article.text), style="#c8c8c8")
            if article.tags:
                card.append("\n" + "  ".join(f"#{tag}" for tag in article.tags[:5]), style=TAG)
        return card

    def on_focus(self) -> None:
        self.update(self._render_card(self.article, self.label, True))

    def on_blur(self) -> None:
        self.update(self._render_card(self.article, self.label, False))

    def on_click(self, event: events.Click) -> None:
        if event.chain == 2:
            self.app.action_open_link()
        else:
            self.focus()


class NewsApp(App):
    TITLE = "Feedwise"
    SUB_TITLE = "агрегатор новин"
    CSS = """
    Screen { background: $background; }
    #bar { height: 1; margin: 1 2 0 2; }
    #brand { width: auto; text-style: bold; color: $accent; }
    #summary { width: 1fr; content-align: right middle; color: $text-muted; }
    #top { height: 1; margin: 0 2 0 2; }
    #chips { height: 1; margin: 0 2 1 2; padding: 0 1; }
    #rule-label { width: auto; color: $text-muted; }
    #rule { width: 1fr; height: 1; border: none; padding: 0 1; background: $background; }
    #rule:focus { background: $surface; }
    TabbedContent { height: 1fr; margin: 0 1; }
    Tabs { background: $background; }
    #feed { padding: 1 1 0 1; }
    .card { border-left: blank; padding: 0 1; margin: 0 0 1 0; height: auto; }
    .card:focus { border-left: tall $accent; background: $surface; }
    .empty { color: $text-muted; padding: 1 2; }
    #digest-list { border: none; padding: 1 1; height: 1fr; background: $background; }
    #digest-list > .option-list--option-highlighted { background: $surface; text-style: bold; }
    #digest-list:focus > .option-list--option-highlighted { background: $surface; }
    #stats { padding: 1 2; }
    Footer { background: $background; }
    """
    ENABLE_COMMAND_PALETTE = False
    BINDINGS = [
        Binding("d", "digest", "Зібрати дайджест"),
        Binding("r", "refresh", "Оновити сайти"),
        Binding("p", "period", "День / тиждень"),
        Binding("g", "group", "Сайти / теми"),
        Binding("t", "telegram", "Надіслати в Telegram"),
        Binding("o", "open_link", "Відкрити", show=False),
        Binding("s", "stats", "Статистика", show=False),
        Binding("1", "tab('feed-tab')", "Стрічка", show=False),
        Binding("2", "tab('digest-tab')", "Дайджест", show=False),
        Binding("3", "tab('stats-tab')", "Статистика", show=False),
        Binding("q", "quit", "Вихід"),
    ]

    def __init__(self, service: NewsService, rule: str, period: str, refresh_minutes: int = 0):
        super().__init__()
        self._refresh_minutes = refresh_minutes
        self._service = service
        self._rule = rule
        self._period = period
        self._group_by = "source"
        self._digest: Optional[Digest] = None
        self._digest_links = {}
        self._headline = ""

    def compose(self) -> ComposeResult:
        with Horizontal(id="bar"):
            yield Static("Feedwise", id="brand")
            yield Static(id="summary")
        with Horizontal(id="top"):
            yield Static("правило ›", id="rule-label")
            yield Input(value=self._rule, placeholder="наприклад (python OR ШІ) AND NOT політика", id="rule")
        yield Static(id="chips")
        with TabbedContent(initial="feed-tab"):
            with TabPane("Стрічка", id="feed-tab"):
                yield VerticalScroll(id="feed")
            with TabPane("Дайджест", id="digest-tab"):
                yield OptionList(Option(Text("Натисни d, щоб зібрати дайджест за правилом.", style=MUTED), disabled=True), id="digest-list")
            with TabPane("Статистика", id="stats-tab"):
                yield VerticalScroll(Static(id="stats"))
        yield Footer()

    def on_mount(self) -> None:
        self.register_theme(THEME)
        self.theme = THEME.name
        self._show_chips()
        self._show_all()
        self._update_stats()
        self._focus_first()
        if self._refresh_minutes > 0:
            self.set_interval(self._refresh_minutes * 60, self._refresh)

    def _show_chips(self) -> None:
        line = Text()
        try:
            chips = rule_chips(self._rule)
        except RuleSyntaxError:
            chips = []
        for chip in chips:
            line.append(("− " if chip.excluded else "+ "), style=f"bold {SKIPPED if chip.excluded else WANTED}")
            if chip.label:
                line.append(chip.label + " ", style=MUTED)
            line.append(chip.value, style="bold")
            line.append("   ")
        self.query_one("#chips", Static).update(line)

    def action_refresh(self) -> None:
        self.notify("Оновлюю сайти…")
        self._refresh()

    @work(thread=True, exclusive=True, group="refresh")
    def _refresh(self) -> None:
        result = self._service.refresh()
        self.call_from_thread(self._after_refresh, result)

    def _after_refresh(self, result) -> None:
        self.notify(f"Отримано {len(result.articles)} новин за {result.seconds:.1f} с")
        for name, error in result.errors.items():
            self.notify(f"{name}: {error}", severity="error", timeout=8)
        for name, note in result.notes.items():
            self.notify(f"{name}: {note}", severity="warning", timeout=8)
        self._show_all()
        self._update_stats()
        self._focus_first()

    def action_digest(self) -> None:
        self._rule = self.query_one("#rule", Input).value.strip()
        self._show_chips()
        self._build_digest()

    @on(Input.Submitted, "#rule")
    def rule_submitted(self) -> None:
        self.action_digest()
        self._focus_first()

    @work(thread=True, exclusive=True, group="digest")
    def _build_digest(self) -> None:
        try:
            articles = self._service.recent(self._period)
            digest, record = self._service.build_digest(self._rule, articles, self._period, self._group_by)
        except (RuleSyntaxError, RuleServerError) as error:
            self.call_from_thread(self.notify, str(error), severity="error", timeout=8)
            return
        self.call_from_thread(self._after_digest, digest, record.considered)

    def _after_digest(self, digest: Digest, considered: int) -> None:
        self._digest = digest
        by_topic = digest.group_by == "topic"
        self._fill_feed(digest.in_order(), by_topic)
        self._headline = f"дайджест {digest.total} з {considered} · дублікатів {digest.duplicates}"
        self._fill_digest(digest)
        self._update_stats()
        self._update_subtitle()
        self._focus_first()

    def _fill_digest(self, digest: Digest) -> None:
        digest_list = self.query_one("#digest-list", OptionList)
        digest_list.clear_options()
        self._digest_links = {}
        if not digest.articles:
            digest_list.add_option(Option(Text("Нічого не знайдено за цим правилом.", style=MUTED), disabled=True))
            return
        groups = {}
        for article in digest.in_order():
            groups.setdefault(topic_of(article) if digest.group_by == "topic" else article.source, []).append(article)
        number = 0
        options = []
        for name, articles in groups.items():
            header = Text()
            header.append(f"\n{name}", style=f"bold {SOURCE}")
            header.append(f"  {len(articles)}", style=MUTED)
            options.append(Option(header, disabled=True))
            for article in articles:
                number += 1
                line = Text()
                line.append(f"{number:>2}. ", style=MUTED)
                line.append(article.title)
                details = [article.source] if digest.group_by == "topic" else []
                details.append(when(article.published))
                if article.also_in:
                    details.append("також на " + ", ".join(article.also_in))
                line.append("\n\u00a0\u00a0\u00a0\u00a0" + " · ".join(part for part in details if part), style=MUTED)
                option_id = f"article-{number}"
                self._digest_links[option_id] = article
                options.append(Option(line, id=option_id))
        digest_list.add_options(options)

    @on(OptionList.OptionSelected, "#digest-list")
    def digest_selected(self, event: OptionList.OptionSelected) -> None:
        article = self._digest_links.get(event.option.id or "")
        if article and article.link:
            self.open_url(article.link)
            self.notify("Відкриваю в браузері: " + article.title[:60])

    def action_period(self) -> None:
        self._period = "week" if self._period == "day" else "day"
        self.notify(f"Період: за {PERIOD_LABELS[self._period]}")
        self._show_all()
        self._focus_first()

    def action_group(self) -> None:
        self._group_by = "topic" if self._group_by == "source" else "source"
        self.notify("Групування: " + ("за темами" if self._group_by == "topic" else "за сайтами") + ". Натисни d, щоб перезібрати дайджест")
        self._update_subtitle()

    def action_telegram(self) -> None:
        token, chat_id = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
        if not self._digest:
            self.notify("Спочатку збери дайджест (d)", severity="warning")
        elif not token or not chat_id:
            self.notify("Telegram не налаштовано: перед запуском задай TELEGRAM_BOT_TOKEN і TELEGRAM_CHAT_ID", severity="warning", timeout=8)
        else:
            self._send(token, chat_id)

    @work(exclusive=True, group="send")
    async def _send(self, token: str, chat_id: str) -> None:
        from app.delivery.telegram_channel import TelegramChannel
        try:
            await TelegramChannel(token, chat_id).deliver(self._digest)
            self.notify("Дайджест надіслано в Telegram")
        except Exception as error:
            self.notify(f"Не вдалося надіслати: {error}", severity="error", timeout=8)

    def action_stats(self) -> None:
        self._update_stats()
        self.action_tab("stats-tab")

    def action_tab(self, name: str) -> None:
        tabs = self.query_one(TabbedContent)
        if isinstance(self.focused, NewsCard):
            self._last_card = self.focused
        self.set_focus(None)
        tabs.active = name
        if name == "feed-tab":
            card = getattr(self, "_last_card", None)
            if card is not None and card.is_attached:
                self.call_after_refresh(card.focus)
            else:
                self._focus_first()
        elif name == "digest-tab":
            self.call_after_refresh(self.query_one("#digest-list", OptionList).focus)

    def action_move(self, step: int) -> None:
        cards = list(self.query(NewsCard))
        if not cards:
            return
        index = cards.index(self.focused) + step if self.focused in cards else 0
        card = cards[max(0, min(index, len(cards) - 1))]
        card.focus()
        card.scroll_visible()

    def action_open_link(self) -> None:
        if isinstance(self.focused, Input):
            return
        card = self.focused if isinstance(self.focused, NewsCard) else None
        if card is None:
            digest_list = self.query_one("#digest-list", OptionList)
            if self.focused is digest_list and digest_list.highlighted is not None:
                digest_list.action_select()
            else:
                self.notify("Вибери новину зі стрічки", severity="warning")
            return
        if not card.article.link:
            return
        self.open_url(card.article.link)
        self.notify("Відкриваю в браузері: " + card.article.title[:60])

    def _show_all(self) -> None:
        self._digest = None
        articles = self._service.recent(self._period)
        self._fill_feed(articles[:FEED_LIMIT] if len(articles) > FEED_LIMIT else articles, False)
        self._headline = f"{len(articles)} новин"
        self._update_subtitle()

    def _fill_feed(self, articles: List[Article], by_topic: bool) -> None:
        feed = self.query_one("#feed", VerticalScroll)
        feed.remove_children()
        if not articles:
            feed.mount(Static("Тут поки порожньо. Натисни r, щоб завантажити новини.", classes="empty"))
            return
        feed.mount_all(NewsCard(article, topic_of(article) if by_topic else article.source) for article in articles)
        feed.scroll_home(animate=False)

    def _focus_first(self) -> None:
        self.call_after_refresh(self._focus_first_now)

    def _focus_first_now(self) -> None:
        if self.query_one(TabbedContent).active != "feed-tab":
            return
        cards = list(self.query(NewsCard))
        if cards:
            cards[0].focus()
        else:
            self.set_focus(None)

    def _update_stats(self) -> None:
        text = Text()
        if self._digest and self._digest.per_source:
            self._bars(text, "Звідки новини в дайджесті", list(self._digest.per_source.items()), ACCENT)
            if self._digest.words:
                self._bars(text, "Часто згадують", self._digest.words, ACCENT)
            text.append(f"Прибрано дублікатів: {self._digest.duplicates}\n\n", style=ALSO)
        summary = self._service.stats.run_summary()
        average = summary.seconds / summary.runs if summary.runs else 0
        text.append("Оновлення сайтів за тиждень\n\n", style="bold")
        text.append(f"оновлень: {summary.runs} · новин: {summary.loaded} · у середньому {average:.1f} с\n")
        text.append(f"у базі зараз: {self._service.articles.count()} новин\n\n")
        if summary.per_source:
            self._bars(text, "Новин з кожного сайту", summary.per_source, ACCENT)
        for name, count in summary.errors:
            text.append(f"{name} не відповідав {count} раз(и)\n", style="bold red")
        self.query_one("#stats", Static).update(text)

    @staticmethod
    def _bars(text: Text, title: str, rows, color: str) -> None:
        text.append(title + "\n\n", style="bold")
        top = max((count for _, count in rows), default=0) or 1
        width = max((len(str(name)) for name, _ in rows), default=0) + 2
        for name, count in rows:
            text.append(f"{str(name):<{width}}")
            text.append("━" * max(1, round(32 * count / top)), style=color)
            text.append(f" {count}\n")
        text.append("\n")

    def _update_subtitle(self) -> None:
        group = "за темами" if self._group_by == "topic" else "за сайтами"
        self.query_one("#summary", Static).update(Text(f"{self._headline} · за {PERIOD_LABELS[self._period]} · {group}", style=MUTED))

import asyncio
import logging
import time
from contextlib import suppress
from datetime import timezone
from typing import Callable, List, Optional

from aiogram import Bot, Dispatcher, F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import (BotCommand, BufferedInputFile, CallbackQuery, InlineKeyboardButton,
                           InlineKeyboardMarkup, InputMediaPhoto, KeyboardButton, MenuButtonWebApp, Message,
                           ReplyKeyboardMarkup, WebAppInfo)
from aiohttp import web

from app.bot import texts
from app.bridge.cpp_rule_client import RuleServerError
from app.cache.database import now
from app.cache.users import GROUPS, PERIODS, Subscriber, SubscriberRepository, parse_time
from app.config import WebSettings
from app.delivery.telegram_channel import TelegramDigestSender
from app.filters.rule_parser import RuleParser, RuleSyntaxError
from app.service import NewsService
from app.stats.cards import StatsCards
from app.web.login import TelegramLogin
from app.web.server import MAX_RULE, MiniAppServer

log = logging.getLogger("feedwise")

COMMANDS = [
    BotCommand(command="digest", description="Дайджест зараз"),
    BotCommand(command="rule", description="Моє правило"),
    BotCommand(command="sources", description="Сайти"),
    BotCommand(command="period", description="Як часто надсилати"),
    BotCommand(command="time", description="О котрій надсилати"),
    BotCommand(command="group", description="Групувати за сайтами чи темами"),
    BotCommand(command="stats", description="Моя статистика"),
    BotCommand(command="settings", description="Мої налаштування"),
    BotCommand(command="help", description="Довідка"),
    BotCommand(command="stop", description="Відписатися"),
]


BUTTONS = {
    "digest": "📰 Дайджест",
    "settings": "⚙️ Налаштування",
    "stats": "📊 Статистика",
    "help": "❓ Довідка",
}


def main_keyboard() -> ReplyKeyboardMarkup:
    rows = [[KeyboardButton(text=BUTTONS["digest"]), KeyboardButton(text=BUTTONS["settings"])],
            [KeyboardButton(text=BUTTONS["stats"]), KeyboardButton(text=BUTTONS["help"])]]
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True, is_persistent=True)


def settings_keyboard(subscriber: Subscriber, all_sources: int) -> InlineKeyboardMarkup:
    sites = f"{len(subscriber.sources)} з {all_sources}" if subscriber.sources else f"усі {all_sources}"
    period = "щодня" if subscriber.period == "day" else "щотижня"
    when = subscriber.send_time or "будь-коли"
    group = "за сайтами" if subscriber.group_by == "source" else "за темами"
    period_icon = "📅" if subscriber.period == "day" else "📆"
    group_icon = "📑" if subscriber.group_by == "source" else "🏷"
    rows = [
        [("✏️ Змінити правило", "menu:rule")],
        [(f"🔗 Сайти: {sites}", "menu:sources"), (f"{period_icon} {period.capitalize()}", "menu:period")],
        [(f"🕘 Час: {when}", "menu:time"), (f"{group_icon} {group.capitalize()}", "menu:group")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=text, callback_data=data) for text, data in row]
                                                 for row in rows])


SOURCES_TEXT = "Вибери сайти. Якщо нічого не вибрано, беруться всі."
PERIOD_TEXT = "Як часто надсилати дайджест?"
GROUP_TEXT = "Як групувати новини в дайджесті?"


def rule_text(subscriber: Subscriber) -> str:
    return (f"<b>Твоє правило</b>\n\n{texts.rule_summary(subscriber.rule)}"
            f"Щоб змінити, напиши, наприклад:\n<code>/rule (python OR ШІ) AND NOT політика</code>")


def time_text(subscriber: Subscriber) -> str:
    current = f"о {subscriber.send_time}" if subscriber.send_time else "у будь-який час"
    return f"Зараз дайджест приходить {current}.\nЩоб змінити: /time 09:00, щоб прибрати: /time off"


class FeedwiseBot:
    def __init__(self, token: str, service: NewsService, subscribers: SubscriberRepository,
                 default_rule: str, default_period: str, interval_minutes: int, zone=timezone.utc,
                 on_tick: Optional[Callable[[], object]] = None, web_settings: Optional[WebSettings] = None):
        self.bot = Bot(token=token)
        self._token = token
        self._web = web_settings
        self.dispatcher = Dispatcher()
        self._service = service
        self._subscribers = subscribers
        self._sender = TelegramDigestSender(self.bot, web_settings.url if web_settings else "")
        self._parser = RuleParser()
        self._default_rule = default_rule
        self._default_period = default_period
        self._interval = interval_minutes * 60
        self._zone = zone
        self._on_tick = on_tick
        self._cards = StatsCards()
        self.dispatcher.include_router(self._router())

    async def run(self) -> None:
        await self.bot.set_my_commands(COMMANDS)
        runner = await self._start_web()
        updater = asyncio.create_task(self._update_loop())
        try:
            await self.dispatcher.start_polling(self.bot)
        finally:
            updater.cancel()
            if runner is not None:
                await runner.cleanup()
            await self.bot.session.close()

    async def _start_web(self) -> Optional[web.AppRunner]:
        if self._web is None:
            return None
        server = MiniAppServer(self._service, self._subscribers, TelegramLogin(self._token),
                               self._default_rule, self._default_period, self._send_digest)
        try:
            runner = await server.start(self._web.host, self._web.port)
        except OSError as error:
            log.warning("міні-застосунок не запущено: %s", error)
            return None
        log.info("міні-застосунок слухає %s:%s", self._web.host, self._web.port)
        if self._web.url:
            button = MenuButtonWebApp(text="Feedwise", web_app=WebAppInfo(url=self._web.url))
            await self.bot.set_chat_menu_button(menu_button=button)
        return runner

    async def _update_loop(self) -> None:
        last_refresh = float("-inf")
        while True:
            if self._on_tick is not None:
                try:
                    self._on_tick()
                except Exception:
                    log.exception("помилка під час перевірки конфігу")
            if time.monotonic() - last_refresh >= self._interval:
                last_refresh = time.monotonic()
                try:
                    result = await asyncio.to_thread(self._service.refresh)
                    log.info("оновлено: %s новин, помилок: %s", len(result.articles), len(result.errors))
                except Exception:
                    log.exception("помилка під час оновлення")
            await self._deliver_due()
            await asyncio.sleep(60)

    async def _deliver_due(self) -> None:
        for subscriber in self._subscribers.active():
            if not subscriber.is_due(now(), self._zone):
                continue
            try:
                sent = await self._send_digest(subscriber, scheduled=True)
            except TelegramForbiddenError:
                self._subscribers.deactivate(subscriber.chat_id)
                continue
            except TelegramBadRequest as error:
                if "chat not found" in str(error).lower():
                    self._subscribers.deactivate(subscriber.chat_id)
                    continue
                log.warning("Telegram відхилив дайджест %s: %s", subscriber.chat_id, error)
                sent = False
            except Exception:
                log.exception("не вдалося надіслати дайджест %s", subscriber.chat_id)
                sent = False
            if not sent:
                self._subscribers.mark_sent(subscriber.chat_id, now())

    async def _send_digest(self, subscriber: Subscriber, scheduled: bool = False) -> bool:
        try:
            digest, record = await asyncio.to_thread(self._service.digest_for, subscriber)
        except (RuleServerError, RuleSyntaxError) as error:
            await self.bot.send_message(subscriber.chat_id, f"Не вдалося зібрати дайджест: {texts.escape(str(error))}", parse_mode="HTML")
            return False
        await self._sender.send(subscriber.chat_id, digest)
        self._service.stats.record_delivery(subscriber.chat_id, record)
        if scheduled:
            self._subscribers.mark_sent(subscriber.chat_id, now())
        return True

    def _subscriber(self, message: Message) -> Subscriber:
        name = message.from_user.first_name if message.from_user else ""
        return self._subscribers.get_or_create(message.chat.id, name, self._default_rule, self._default_period)

    def _caller(self, callback: CallbackQuery) -> Subscriber:
        chat_id = callback.message.chat.id if callback.message else callback.from_user.id
        return self._subscribers.get_or_create(chat_id, callback.from_user.first_name, self._default_rule,
                                               self._default_period)

    @staticmethod
    async def _refresh_keyboard(callback: CallbackQuery, keyboard: InlineKeyboardMarkup) -> None:
        if isinstance(callback.message, Message):
            with suppress(TelegramBadRequest):
                await callback.message.edit_reply_markup(reply_markup=keyboard)

    def _sources_keyboard(self, subscriber: Subscriber) -> InlineKeyboardMarkup:
        rows: List[List[InlineKeyboardButton]] = []
        for index, name in enumerate(self._service.source_names):
            chosen = not subscriber.sources or name in subscriber.sources
            button = InlineKeyboardButton(text=f"{'✅' if chosen else '▫️'} {name}", callback_data=f"src:{index}")
            if rows and len(rows[-1]) < 2:
                rows[-1].append(button)
            else:
                rows.append([button])
        rows.append([InlineKeyboardButton(text="Усі сайти", callback_data="src:all")])
        return InlineKeyboardMarkup(inline_keyboard=rows)

    @staticmethod
    def _group_keyboard(subscriber: Subscriber) -> InlineKeyboardMarkup:
        buttons = [
            InlineKeyboardButton(text=f"{'✅ ' if subscriber.group_by == key else ''}{label.capitalize()}", callback_data=f"group:{key}")
            for key, label in GROUPS.items()
        ]
        return InlineKeyboardMarkup(inline_keyboard=[buttons])

    @staticmethod
    def _period_keyboard(subscriber: Subscriber) -> InlineKeyboardMarkup:
        def button(period: str, label: str) -> InlineKeyboardButton:
            mark = "✅ " if subscriber.period == period else ""
            return InlineKeyboardButton(text=f"{mark}{label}", callback_data=f"period:{period}")
        return InlineKeyboardMarkup(inline_keyboard=[[button("day", "Щодня"), button("week", "Щотижня")]])

    def _router(self) -> Router:
        router = Router()

        @router.message(CommandStart())
        async def start(message: Message) -> None:
            subscriber = self._subscriber(message)
            if not subscriber.active:
                subscriber.last_sent_at = now()
            subscriber.active = True
            self._subscribers.save(subscriber)
            await message.answer(texts.welcome(subscriber.name), parse_mode="HTML", reply_markup=main_keyboard())
            app = self._sender.keyboard()
            if app is not None:
                await message.answer("Увесь дайджест з картинками відкривається в застосунку:", reply_markup=app)

        @router.message(Command("help"))
        @router.message(F.text == BUTTONS["help"])
        async def help_command(message: Message) -> None:
            await message.answer(texts.HELP, parse_mode="HTML", reply_markup=main_keyboard())

        @router.message(Command("settings"))
        @router.message(F.text == BUTTONS["settings"])
        async def settings(message: Message) -> None:
            subscriber = self._subscriber(message)
            await message.answer(texts.settings(subscriber), parse_mode="HTML",
                                 reply_markup=settings_keyboard(subscriber, len(self._service.source_names)))

        @router.callback_query(F.data.startswith("menu:"))
        async def menu(callback: CallbackQuery) -> None:
            subscriber = self._caller(callback)
            choice = callback.data.split(":", 1)[1]
            if choice == "rule":
                await self.bot.send_message(subscriber.chat_id, rule_text(subscriber), parse_mode="HTML")
            elif choice == "sources":
                await self.bot.send_message(subscriber.chat_id, SOURCES_TEXT, reply_markup=self._sources_keyboard(subscriber))
            elif choice == "period":
                await self.bot.send_message(subscriber.chat_id, PERIOD_TEXT, reply_markup=self._period_keyboard(subscriber))
            elif choice == "group":
                await self.bot.send_message(subscriber.chat_id, GROUP_TEXT, reply_markup=self._group_keyboard(subscriber))
            elif choice == "time":
                await self.bot.send_message(subscriber.chat_id, time_text(subscriber))
            await callback.answer()

        @router.message(Command("rule"))
        async def rule(message: Message, command: CommandObject) -> None:
            subscriber = self._subscriber(message)
            if not command.args:
                await message.answer(rule_text(subscriber), parse_mode="HTML")
                return
            if len(command.args) > MAX_RULE:
                await message.answer(f"Правило задовге, максимум {MAX_RULE} символів")
                return
            if not command.args.isprintable():
                await message.answer("Правило має бути в один рядок")
                return
            try:
                self._parser.parse(command.args)
            except RuleSyntaxError as error:
                await message.answer(f"У правилі помилка: {texts.escape(str(error))}", parse_mode="HTML")
                return
            subscriber.rule = command.args.strip()
            self._subscribers.save(subscriber)
            await message.answer(f"Готово, правило змінено\n\n{texts.rule_summary(subscriber.rule)}", parse_mode="HTML")

        @router.message(Command("sources"))
        async def sources(message: Message) -> None:
            subscriber = self._subscriber(message)
            await message.answer(SOURCES_TEXT, reply_markup=self._sources_keyboard(subscriber))

        @router.callback_query(F.data.startswith("src:"))
        async def toggle_source(callback: CallbackQuery) -> None:
            subscriber = self._caller(callback)
            names = self._service.source_names
            value = callback.data.split(":", 1)[1]
            if value != "all" and (not value.isdigit() or int(value) >= len(names)):
                await callback.answer("Список сайтів змінився, відкрий /sources ще раз", show_alert=True)
                return
            if value == "all":
                subscriber.sources = []
            else:
                name = names[int(value)]
                chosen = subscriber.sources or list(names)
                chosen = [item for item in chosen if item != name] if name in chosen else chosen + [name]
                subscriber.sources = [] if len(chosen) in (0, len(names)) else [item for item in names if item in chosen]
            self._subscribers.save(subscriber)
            await callback.answer()
            await self._refresh_keyboard(callback, self._sources_keyboard(subscriber))

        @router.message(Command("period"))
        async def period(message: Message) -> None:
            subscriber = self._subscriber(message)
            await message.answer(PERIOD_TEXT, reply_markup=self._period_keyboard(subscriber))

        @router.callback_query(F.data.startswith("period:"))
        async def choose_period(callback: CallbackQuery) -> None:
            subscriber = self._caller(callback)
            value = callback.data.split(":", 1)[1]
            subscriber.period = value if value in PERIODS else "day"
            self._subscribers.save(subscriber)
            await callback.answer("Збережено")
            await self._refresh_keyboard(callback, self._period_keyboard(subscriber))

        @router.message(Command("time"))
        async def send_time(message: Message, command: CommandObject) -> None:
            subscriber = self._subscriber(message)
            if not command.args:
                await message.answer(time_text(subscriber))
                return
            if command.args.strip().lower() in ("off", "ні", "-"):
                subscriber.send_time = ""
            else:
                try:
                    subscriber.send_time = parse_time(command.args)
                except ValueError as error:
                    await message.answer(f"Не вийшло: {error}")
                    return
            self._subscribers.save(subscriber)
            await message.answer(f"Готово, дайджест приходитиме {'о ' + subscriber.send_time if subscriber.send_time else 'у будь-який час'}.")

        @router.message(Command("group"))
        async def group(message: Message) -> None:
            subscriber = self._subscriber(message)
            await message.answer(GROUP_TEXT, reply_markup=self._group_keyboard(subscriber))

        @router.callback_query(F.data.startswith("group:"))
        async def choose_group(callback: CallbackQuery) -> None:
            subscriber = self._caller(callback)
            value = callback.data.split(":", 1)[1]
            subscriber.group_by = value if value in GROUPS else "source"
            self._subscribers.save(subscriber)
            await callback.answer("Збережено")
            await self._refresh_keyboard(callback, self._group_keyboard(subscriber))

        @router.message(Command("digest"))
        @router.message(F.text == BUTTONS["digest"])
        async def digest(message: Message) -> None:
            subscriber = self._subscriber(message)
            if not subscriber.active:
                await message.answer("Підписку зупинено. Щоб знову отримувати дайджести, натисни /start.")
                return
            await message.answer("Збираю дайджест…")
            await self._send_digest(subscriber)

        @router.message(Command("stats"))
        @router.message(F.text == BUTTONS["stats"])
        async def stats(message: Message) -> None:
            summary = self._service.stats.user_summary(message.chat.id)
            await message.answer(texts.stats(summary), parse_mode="HTML")
            if summary.digests:
                cards = await asyncio.to_thread(self._cards.render, summary)
                media = [InputMediaPhoto(media=BufferedInputFile(card, f"card{index}.png")) for index, card in enumerate(cards, 1)]
                await self.bot.send_media_group(message.chat.id, media=media)

        @router.message(Command("stop"))
        async def stop(message: Message) -> None:
            subscriber = self._subscriber(message)
            subscriber.active = False
            self._subscribers.save(subscriber)
            await message.answer("Підписку зупинено. Щоб повернутися, натисни /start.")

        @router.message()
        async def other(message: Message) -> None:
            await message.answer(texts.HELP, parse_mode="HTML", reply_markup=main_keyboard())

        return router

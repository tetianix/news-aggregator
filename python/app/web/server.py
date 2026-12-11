import asyncio
import json
import time
from pathlib import Path
from typing import Awaitable, Callable, Dict, Optional

from aiohttp import web

from app.bridge.cpp_rule_client import RuleServerError
from app.cache.users import GROUPS, PERIODS, Subscriber, SubscriberRepository
from app.filters.rule_parser import RuleParser, RuleSyntaxError
from app.service import NewsService
from app.web.login import Login, LoginError, Visitor
from app.web.payload import digest_payload, summary_payload

STATIC = Path(__file__).parent / "static"
FONTS = Path(__file__).resolve().parent.parent / "fonts"
INIT_HEADER = "X-Telegram-Init-Data"
MAX_RULE = 300
SEND_PAUSE = 30


class RequestError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class MiniAppServer:
    def __init__(self, service: NewsService, subscribers: SubscriberRepository, login: Login,
                 default_rule: str, default_period: str,
                 send_digest: Optional[Callable[[Subscriber], Awaitable[bool]]] = None):
        self._service = service
        self._subscribers = subscribers
        self._login = login
        self._default_rule = default_rule
        self._default_period = default_period
        self._send_digest = send_digest
        self._parser = RuleParser()
        self._last_send: Dict[int, float] = {}

    def application(self) -> web.Application:
        app = web.Application(middlewares=[self._errors], client_max_size=16 * 1024)
        app.router.add_get("/", self._page)
        app.router.add_static("/fonts", FONTS)
        app.router.add_get("/api/digest", self._digest)
        app.router.add_get("/api/stats", self._stats)
        app.router.add_post("/api/rule", self._rule)
        app.router.add_post("/api/send", self._send)
        return app

    async def start(self, host: str, port: int) -> web.AppRunner:
        runner = web.AppRunner(self.application())
        await runner.setup()
        try:
            await web.TCPSite(runner, host, port).start()
        except OSError:
            await runner.cleanup()
            raise
        return runner

    @web.middleware
    async def _errors(self, request: web.Request, handler):
        try:
            response = await handler(request)
        except LoginError as error:
            return self._error(401, str(error))
        except RequestError as error:
            return self._error(error.status, str(error))
        except RuleSyntaxError as error:
            return self._error(400, f"Помилка в правилі: {error}")
        except RuleServerError:
            return self._error(503, "Сервер правил зараз недоступний, спробуй трохи пізніше")
        except web.HTTPRequestEntityTooLarge:
            return self._error(413, "Запит завеликий")
        response.headers["Cache-Control"] = "no-store"
        return response

    @staticmethod
    def _error(status: int, message: str) -> web.Response:
        return web.json_response({"error": message}, status=status, dumps=lambda data: json.dumps(data, ensure_ascii=False))

    @staticmethod
    def _json(data) -> web.Response:
        return web.json_response(data, dumps=lambda value: json.dumps(value, ensure_ascii=False))

    async def _page(self, request: web.Request) -> web.FileResponse:
        return web.FileResponse(STATIC / "index.html")

    def _subscriber(self, request: web.Request) -> Subscriber:
        visitor: Visitor = self._login.visitor(request.headers.get(INIT_HEADER, ""))
        return self._subscribers.get_or_create(visitor.chat_id, visitor.name, self._default_rule, self._default_period)

    async def _digest(self, request: web.Request) -> web.Response:
        subscriber = self._subscriber(request)
        period = request.query.get("period", subscriber.period)
        group_by = request.query.get("group", subscriber.group_by)
        if period not in PERIODS or group_by not in GROUPS:
            raise RequestError(400, "Невідомий період або групування")
        articles = self._service.recent(period, subscriber.sources)
        digest, _ = await asyncio.to_thread(self._service.build_digest, subscriber.rule, articles, period, group_by)
        payload = digest_payload(digest)
        payload["period_key"] = period
        payload["can_send"] = self._send_digest is not None
        return self._json(payload)

    async def _stats(self, request: web.Request) -> web.Response:
        subscriber = self._subscriber(request)
        summary = await asyncio.to_thread(self._service.stats.user_summary, subscriber.chat_id)
        return self._json(summary_payload(summary))

    async def _rule(self, request: web.Request) -> web.Response:
        subscriber = self._subscriber(request)
        try:
            body = await request.json()
        except (ValueError, UnicodeDecodeError):
            raise RequestError(400, "Очікую JSON з полем rule") from None
        rule = body.get("rule") if isinstance(body, dict) else None
        if not isinstance(rule, str) or not rule.strip():
            raise RequestError(400, "Правило не може бути порожнім")
        if len(rule) > MAX_RULE:
            raise RequestError(400, f"Правило задовге, максимум {MAX_RULE} символів")
        if not rule.isprintable():
            raise RequestError(400, "Правило має бути в один рядок")
        self._parser.parse(rule)
        subscriber.change_rule(rule)
        self._subscribers.save(subscriber)
        return self._json({"rule": subscriber.rule})

    async def _send(self, request: web.Request) -> web.Response:
        subscriber = self._subscriber(request)
        if self._send_digest is None:
            raise RequestError(409, "Надсилання працює лише через бота")
        if not subscriber.active:
            raise RequestError(409, "Підписку зупинено. Натисни /start у боті")
        now = time.monotonic()
        if now - self._last_send.get(subscriber.chat_id, -SEND_PAUSE) < SEND_PAUSE:
            raise RequestError(429, "Дайджест щойно надіслано, зачекай пів хвилини")
        self._last_send[subscriber.chat_id] = now
        try:
            sent = await self._send_digest(subscriber)
        except Exception:
            self._last_send.pop(subscriber.chat_id, None)
            raise RequestError(502, "Telegram не прийняв дайджест, спробуй пізніше") from None
        if not sent:
            self._last_send.pop(subscriber.chat_id, None)
            raise RequestError(422, "Не вдалося зібрати дайджест, перевір правило")
        return self._json({"sent": True})

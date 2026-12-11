import html.parser
import itertools
import re
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from aiogram.client.session.base import BaseSession
from aiogram.types import CallbackQuery, Chat, Message, MessageEntity, Update, User

ALLOWED_TAGS = {"b", "strong", "i", "em", "u", "ins", "s", "strike", "del", "a", "code", "pre",
                "tg-spoiler", "blockquote", "span", "tg-emoji"}
COUNTER = itertools.count(1)


class FakeSession(BaseSession):
    def __init__(self):
        super().__init__()
        self.requests: List[Tuple[str, dict]] = []
        self.failures: Dict[str, Exception] = {}

    async def close(self) -> None:
        pass

    async def stream_content(self, url, headers=None, timeout=30, chunk_size=65536, raise_for_status=True):
        yield b""

    async def make_request(self, bot, method, timeout=None):
        name = type(method).__name__
        if name in self.failures:
            raise self.failures[name]
        data = method.model_dump(exclude_none=True)
        self.requests.append((name, data))
        if name in ("SendMessage", "SendPhoto", "EditMessageReplyMarkup"):
            return Message(message_id=next(COUNTER), date=datetime.now(),
                           chat=Chat(id=data.get("chat_id", 1), type="private"))
        if name == "SendMediaGroup":
            return []
        return True

    def sent(self, name: str) -> List[dict]:
        return [data for method, data in self.requests if method == name]

    def texts(self) -> List[str]:
        return [data.get("text") or data.get("caption") or "" for method, data in self.requests
                if method in ("SendMessage", "SendPhoto")]


class TelegramHtml(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack: List[str] = []
        self.errors: List[str] = []

    def handle_starttag(self, tag, attrs):
        if tag not in ALLOWED_TAGS:
            self.errors.append(f"тег <{tag}> Telegram не підтримує")
        self.stack.append(tag)

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1] != tag:
            self.errors.append(f"зайвий </{tag}>")
        else:
            self.stack.pop()


def html_errors(text: str) -> List[str]:
    parser = TelegramHtml()
    parser.feed(text)
    parser.close()
    errors = parser.errors + [f"не закрито <{tag}>" for tag in parser.stack]
    if re.search(r"[<>]", re.sub(r"<[^>]*>", "", text)):
        errors.append("сирий < або > у тексті")
    if re.search(r"&(?!(amp|lt|gt|quot|#\d+);)", text):
        errors.append("сирий &")
    return errors


def message_update(text: str, chat_id: int = 100, first_name: str = "Таня") -> Update:
    entities = None
    if text.startswith("/"):
        entities = [MessageEntity(type="bot_command", offset=0, length=len(text.split()[0]))]
    message = Message(message_id=next(COUNTER), date=datetime.now(), chat=Chat(id=chat_id, type="private"),
                      from_user=User(id=chat_id, is_bot=False, first_name=first_name), text=text, entities=entities)
    return Update(update_id=next(COUNTER), message=message)


def callback_update(data: str, chat_id: int = 100, first_name: str = "Таня",
                    message: Optional[Message] = None) -> Update:
    if message is None:
        message = Message(message_id=next(COUNTER), date=datetime.now(), chat=Chat(id=chat_id, type="private"),
                          from_user=User(id=1, is_bot=True, first_name="FeedBot"), text="меню")
    query = CallbackQuery(id=str(next(COUNTER)), from_user=User(id=chat_id, is_bot=False, first_name=first_name),
                          chat_instance="1", message=message, data=data)
    return Update(update_id=next(COUNTER), callback_query=query)

from typing import List

from aiogram import Bot
from aiogram.types import LinkPreviewOptions

from app.delivery.base import DeliveryChannel
from app.digest.digest import Digest

MESSAGE_LIMIT = 4096


class TelegramChannel(DeliveryChannel):
    def __init__(self, token: str, chat_id: str):
        self._token = token
        self._chat_id = chat_id

    async def deliver(self, digest: Digest) -> None:
        bot = Bot(token=self._token)
        try:
            for part in self._split(digest.to_html()):
                await bot.send_message(
                    chat_id=self._chat_id,
                    text=part,
                    parse_mode="HTML",
                    link_preview_options=LinkPreviewOptions(is_disabled=True),
                )
        finally:
            await bot.session.close()

    @staticmethod
    def _split(text: str) -> List[str]:
        parts: List[str] = []
        current = ""
        for line in text.split("\n"):
            while len(line) > MESSAGE_LIMIT:
                if current:
                    parts.append(current)
                    current = ""
                parts.append(line[:MESSAGE_LIMIT])
                line = line[MESSAGE_LIMIT:]
            candidate = f"{current}\n{line}" if current else line
            if len(candidate) > MESSAGE_LIMIT:
                parts.append(current)
                current = line
            else:
                current = candidate
        if current:
            parts.append(current)
        return parts

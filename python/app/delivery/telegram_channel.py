import asyncio
from typing import List, Optional

from aiogram import Bot
from aiogram.types import BufferedInputFile, InlineKeyboardButton, InlineKeyboardMarkup, LinkPreviewOptions, WebAppInfo

from app.delivery.base import DeliveryChannel
from app.digest.cover import DigestCover, caption
from app.digest.digest import Digest

MESSAGE_LIMIT = 4096


class TelegramDigestSender:
    def __init__(self, bot: Bot, app_url: str = ""):
        self._bot = bot
        self._app_url = app_url

    async def send(self, chat_id, digest: Digest) -> None:
        if self._app_url:
            cover = await asyncio.to_thread(DigestCover().render, digest)
            await self._bot.send_photo(
                chat_id=chat_id,
                photo=BufferedInputFile(cover, "digest.png"),
                caption=caption(digest),
                parse_mode="HTML",
                reply_markup=self.keyboard(),
            )
            return
        for part in split_message(digest.to_html()):
            await self._bot.send_message(
                chat_id=chat_id,
                text=part,
                parse_mode="HTML",
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            )

    def keyboard(self) -> Optional[InlineKeyboardMarkup]:
        if not self._app_url:
            return None
        button = InlineKeyboardButton(text="Відкрити дайджест", web_app=WebAppInfo(url=self._app_url))
        return InlineKeyboardMarkup(inline_keyboard=[[button]])


class TelegramChannel(DeliveryChannel):
    def __init__(self, token: str, chat_id: str):
        self._token = token
        self._chat_id = chat_id

    async def deliver(self, digest: Digest) -> None:
        bot = Bot(token=self._token)
        try:
            await TelegramDigestSender(bot).send(self._chat_id, digest)
        finally:
            await bot.session.close()


def split_message(text: str, limit: int = MESSAGE_LIMIT) -> List[str]:
    parts: List[str] = []
    current = ""
    for line in text.split("\n"):
        while len(line) > limit:
            if current:
                parts.append(current)
                current = ""
            parts.append(line[:limit])
            line = line[limit:]
        candidate = f"{current}\n{line}" if current else line
        if len(candidate) > limit:
            parts.append(current)
            current = line
        else:
            current = candidate
    if current:
        parts.append(current)
    return parts

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from aiogram.utils.web_app import safe_parse_webapp_init_data


class LoginError(Exception):
    pass


@dataclass
class Visitor:
    chat_id: int
    name: str


class Login(ABC):
    @abstractmethod
    def visitor(self, init_data: str) -> Visitor:
        pass


FUTURE_SKEW = timedelta(minutes=5)


class TelegramLogin(Login):
    def __init__(self, token: str, max_age: timedelta = timedelta(days=1)):
        self._token = token
        self._max_age = max_age

    def visitor(self, init_data: str, moment: Optional[datetime] = None) -> Visitor:
        if not init_data:
            raise LoginError("Відкрий застосунок через бота в Telegram")
        try:
            data = safe_parse_webapp_init_data(self._token, init_data)
        except ValueError:
            raise LoginError("Підпис Telegram не збігається") from None
        if data.user is None or not 0 < data.user.id < 2 ** 52:
            raise LoginError("Telegram не передав користувача")
        moment = moment or datetime.now(timezone.utc)
        if moment - data.auth_date > self._max_age:
            raise LoginError("Дані входу застаріли, відкрий застосунок ще раз")
        if data.auth_date - moment > FUTURE_SKEW:
            raise LoginError("Дані входу з майбутнього, перевір годинник")
        return Visitor(chat_id=data.user.id, name=data.user.first_name)


class LocalLogin(Login):
    def __init__(self, chat_id: int = 0, name: str = "гість"):
        self._visitor = Visitor(chat_id, name)

    def visitor(self, init_data: str) -> Visitor:
        return self._visitor

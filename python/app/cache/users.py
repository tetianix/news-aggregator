import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from app.cache.database import Database, from_text, now, to_text

PERIODS = {"day": 1, "week": 7}
SLACK = timedelta(minutes=5)
GROUPS = {"source": "за сайтами", "topic": "за темами"}
NO_TIME = ("off", "ні", "-")
TIME = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def parse_time(value: str) -> str:
    match = TIME.match(value.strip())
    if not match:
        raise ValueError("час має бути у форматі ГГ:ХХ, наприклад 09:00")
    return f"{int(match.group(1)):02d}:{match.group(2)}"


@dataclass
class Subscriber:
    chat_id: int
    rule: str
    name: str = ""
    sources: List[str] = field(default_factory=list)
    period: str = "day"
    active: bool = True
    last_sent_at: Optional[datetime] = None
    send_time: str = ""
    group_by: str = "source"

    def subscribe(self, moment: datetime) -> None:
        if not self.active:
            self.last_sent_at = moment
        self.active = True

    def unsubscribe(self) -> None:
        self.active = False

    def change_rule(self, rule: str) -> None:
        self.rule = rule.strip()

    def choose_period(self, period: str) -> None:
        self.period = period if period in PERIODS else "day"

    def choose_group(self, group_by: str) -> None:
        self.group_by = group_by if group_by in GROUPS else "source"

    def set_send_time(self, value: str) -> None:
        self.send_time = "" if value.strip().lower() in NO_TIME else parse_time(value)

    def use_all_sources(self) -> None:
        self.sources = []

    def toggle_source(self, name: str, all_names: List[str]) -> None:
        chosen = self.sources or list(all_names)
        chosen = [item for item in chosen if item != name] if name in chosen else chosen + [name]
        self.sources = [] if len(chosen) in (0, len(all_names)) else [item for item in all_names if item in chosen]

    @property
    def period_days(self) -> int:
        return PERIODS.get(self.period, 1)

    def is_due(self, moment: datetime, zone=timezone.utc) -> bool:
        if not self.active:
            return False
        if not self.send_time:
            if self.last_sent_at is None:
                return True
            return moment - self.last_sent_at >= timedelta(days=self.period_days) - SLACK
        local = moment.astimezone(zone)
        hours, minutes = map(int, self.send_time.split(":"))
        if (local.hour, local.minute) < (hours, minutes):
            return False
        if self.last_sent_at is None:
            return True
        return (local.date() - self.last_sent_at.astimezone(zone).date()).days >= self.period_days


class SubscriberRepository:
    def __init__(self, database: Database):
        self._database = database

    def get(self, chat_id: int) -> Optional[Subscriber]:
        with self._database.transaction() as connection:
            row = connection.execute("SELECT * FROM users WHERE chat_id = ?", (chat_id,)).fetchone()
        return self._from_row(row) if row else None

    def save(self, subscriber: Subscriber) -> None:
        with self._database.transaction() as connection:
            connection.execute(
                """INSERT INTO users (chat_id, name, rule, sources, period, active, created_at, last_sent_at, send_time, group_by)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(chat_id) DO UPDATE SET name = excluded.name, rule = excluded.rule,
                   sources = excluded.sources, period = excluded.period, active = excluded.active,
                   last_sent_at = excluded.last_sent_at, send_time = excluded.send_time, group_by = excluded.group_by""",
                (subscriber.chat_id, subscriber.name, subscriber.rule,
                 json.dumps(subscriber.sources, ensure_ascii=False), subscriber.period,
                 int(subscriber.active), to_text(now()), to_text(subscriber.last_sent_at),
                 subscriber.send_time, subscriber.group_by),
            )

    def mark_sent(self, chat_id: int, moment: datetime) -> None:
        with self._database.transaction() as connection:
            connection.execute("UPDATE users SET last_sent_at = ? WHERE chat_id = ?", (to_text(moment), chat_id))

    def deactivate(self, chat_id: int) -> None:
        with self._database.transaction() as connection:
            connection.execute("UPDATE users SET active = 0 WHERE chat_id = ?", (chat_id,))

    def get_or_create(self, chat_id: int, name: str, rule: str, period: str) -> Subscriber:
        subscriber = self.get(chat_id)
        if subscriber is None:
            subscriber = Subscriber(chat_id=chat_id, name=name, rule=rule, period=period, last_sent_at=now())
            self.save(subscriber)
        return subscriber

    def active(self) -> List[Subscriber]:
        with self._database.transaction() as connection:
            rows = connection.execute("SELECT * FROM users WHERE active = 1").fetchall()
        return [self._from_row(row) for row in rows]

    @staticmethod
    def _from_row(row) -> Subscriber:
        return Subscriber(
            chat_id=row["chat_id"], name=row["name"], rule=row["rule"],
            sources=json.loads(row["sources"]), period=row["period"],
            active=bool(row["active"]), last_sent_at=from_text(row["last_sent_at"]),
            send_time=row["send_time"], group_by=row["group_by"],
        )

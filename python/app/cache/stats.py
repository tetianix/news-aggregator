import json
from collections import Counter
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Dict, List

from app.cache.database import Database, from_text, now, to_text

SECONDS_PER_SKIPPED_NEWS = 10


@dataclass
class DeliveryRecord:
    considered: int
    articles: int
    duplicates: int
    per_source: Dict[str, int]
    words: Dict[str, int]
    first_sources: Dict[str, int]


@dataclass
class UserSummary:
    days: int
    digests: int = 0
    considered: int = 0
    articles: int = 0
    duplicates: int = 0
    per_source: List = field(default_factory=list)
    words: List = field(default_factory=list)
    first_sources: List = field(default_factory=list)
    previous_words: Dict[str, int] = field(default_factory=dict)
    daily: List[int] = field(default_factory=list)

    @property
    def minutes_saved(self) -> int:
        return max(0, self.considered - self.articles) * SECONDS_PER_SKIPPED_NEWS // 60

    @property
    def filtered_share(self) -> int:
        return round(100 * (1 - self.articles / self.considered)) if self.considered else 0

    @property
    def rising_word(self) -> str:
        return self._rising()[0]

    def _rising(self):
        best, best_growth = "", 0.0
        for word, count in self.words:
            growth = count / (self.previous_words.get(word, 0) + 1)
            if count >= 2 and growth > best_growth:
                best, best_growth = word, growth
        if not best and self.words:
            best, best_growth = self.words[0][0], float(self.words[0][1])
        return best, best_growth


@dataclass
class RunSummary:
    runs: int = 0
    loaded: int = 0
    seconds: float = 0.0
    per_source: List = field(default_factory=list)
    errors: List = field(default_factory=list)


class StatsRepository:
    def __init__(self, database: Database):
        self._database = database

    def record_delivery(self, chat_id: int, record: DeliveryRecord) -> None:
        with self._database.transaction() as connection:
            connection.execute(
                "INSERT INTO deliveries VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (chat_id, to_text(now()), record.considered, record.articles, record.duplicates,
                 self._dump(record.per_source), self._dump(record.words), self._dump(record.first_sources)),
            )

    def record_run(self, seconds: float, per_source: Dict[str, int], errors: Dict[str, str]) -> None:
        with self._database.transaction() as connection:
            connection.execute(
                "INSERT INTO runs VALUES (?, ?, ?, ?, ?)",
                (to_text(now()), seconds, sum(per_source.values()), self._dump(per_source), self._dump(errors)),
            )

    def user_summary(self, chat_id: int, days: int = 7) -> UserSummary:
        current = self._deliveries(chat_id, days, 0)
        previous = self._deliveries(chat_id, days * 2, days)
        summary = UserSummary(days=days, digests=len(current), daily=[0] * days)
        today = now().astimezone().date()
        per_source, words, first_sources, previous_words = Counter(), Counter(), Counter(), Counter()
        for row in current:
            summary.considered += row["considered"]
            summary.articles += row["articles"]
            summary.duplicates += row["duplicates"]
            per_source.update(json.loads(row["per_source"]))
            words.update(json.loads(row["words"]))
            first_sources.update(json.loads(row["first_sources"]))
            age = (today - from_text(row["sent_at"]).astimezone().date()).days
            if 0 <= age < days:
                summary.daily[days - 1 - age] += row["articles"]
        for row in previous:
            previous_words.update(json.loads(row["words"]))
        summary.per_source = per_source.most_common(5)
        summary.words = words.most_common(6)
        summary.first_sources = first_sources.most_common(3)
        summary.previous_words = dict(previous_words)
        return summary

    def run_summary(self, days: int = 7) -> RunSummary:
        border = to_text(now() - timedelta(days=days))
        with self._database.transaction() as connection:
            rows = connection.execute("SELECT * FROM runs WHERE started_at >= ?", (border,)).fetchall()
        summary = RunSummary(runs=len(rows))
        per_source, errors = Counter(), Counter()
        for row in rows:
            summary.loaded += row["loaded"]
            summary.seconds += row["seconds"]
            per_source.update(json.loads(row["per_source"]))
            errors.update(json.loads(row["errors"]).keys())
        summary.per_source = per_source.most_common()
        summary.errors = errors.most_common()
        return summary

    def _deliveries(self, chat_id: int, from_days: int, to_days: int):
        start = to_text(now() - timedelta(days=from_days))
        end = to_text(now() - timedelta(days=to_days))
        with self._database.transaction() as connection:
            return connection.execute(
                "SELECT * FROM deliveries WHERE chat_id = ? AND sent_at >= ? AND sent_at <= ?",
                (chat_id, start, end),
            ).fetchall()

    @staticmethod
    def _dump(value: dict) -> str:
        return json.dumps(value, ensure_ascii=False)

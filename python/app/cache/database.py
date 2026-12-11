import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator, List, Optional

from app.models.article import Article

SCHEMA = """
CREATE TABLE IF NOT EXISTS articles (
    source TEXT NOT NULL,
    id TEXT NOT NULL,
    title TEXT NOT NULL,
    link TEXT NOT NULL,
    author TEXT NOT NULL,
    published TEXT,
    text TEXT NOT NULL,
    image TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '[]',
    comments TEXT NOT NULL DEFAULT '',
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (source, id)
);
CREATE TABLE IF NOT EXISTS users (
    chat_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL DEFAULT '',
    rule TEXT NOT NULL,
    sources TEXT NOT NULL DEFAULT '[]',
    period TEXT NOT NULL DEFAULT 'day',
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    last_sent_at TEXT,
    send_time TEXT NOT NULL DEFAULT '',
    group_by TEXT NOT NULL DEFAULT 'source'
);
CREATE TABLE IF NOT EXISTS deliveries (
    chat_id INTEGER NOT NULL,
    sent_at TEXT NOT NULL,
    considered INTEGER NOT NULL,
    articles INTEGER NOT NULL,
    duplicates INTEGER NOT NULL,
    per_source TEXT NOT NULL,
    words TEXT NOT NULL,
    first_sources TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    started_at TEXT NOT NULL,
    seconds REAL NOT NULL,
    loaded INTEGER NOT NULL,
    per_source TEXT NOT NULL,
    errors TEXT NOT NULL
);
"""

KEEP_DAYS = 30

ARTICLE_MIGRATIONS = {
    "content": "TEXT NOT NULL DEFAULT ''",
}

MIGRATIONS = {
    "send_time": "TEXT NOT NULL DEFAULT ''",
    "group_by": "TEXT NOT NULL DEFAULT 'source'",
}


def now() -> datetime:
    return datetime.now(timezone.utc)


def to_text(moment: Optional[datetime]) -> Optional[str]:
    if moment is None:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def from_text(value: Optional[str]) -> Optional[datetime]:
    return datetime.fromisoformat(value) if value else None


class Database:
    def __init__(self, path: str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(path, check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        if path != ":memory:":
            self._connection.execute("PRAGMA journal_mode=WAL")
        self._lock = threading.Lock()
        with self.transaction() as connection:
            connection.executescript(SCHEMA)
            for table, migrations in (("users", MIGRATIONS), ("articles", ARTICLE_MIGRATIONS)):
                columns = {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}
                for name, definition in migrations.items():
                    if name not in columns:
                        connection.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock, self._connection:
            yield self._connection

    def close(self) -> None:
        self._connection.close()

    def __del__(self) -> None:
        connection = getattr(self, "_connection", None)
        if connection is not None:
            connection.close()


class ArticleRepository:
    def __init__(self, database: Database):
        self._database = database

    def save(self, articles: List[Article]) -> None:
        fetched_at = to_text(now())
        rows = [
            (a.source, a.id, a.title, a.link, a.author, to_text(a.published), a.text,
             a.image, json.dumps(a.tags, ensure_ascii=False), a.comments, fetched_at, a.content)
            for a in articles
        ]
        with self._database.transaction() as connection:
            connection.executemany(
                """INSERT INTO articles (source, id, title, link, author, published, text, image, tags, comments,
                   fetched_at, content) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(source, id) DO UPDATE SET title = excluded.title, link = excluded.link,
                   author = excluded.author, published = excluded.published, text = excluded.text,
                   image = excluded.image, tags = excluded.tags, comments = excluded.comments,
                   fetched_at = excluded.fetched_at, content = excluded.content""",
                rows,
            )

    def by_source(self, source: str) -> List[Article]:
        return self._query("SELECT * FROM articles WHERE source = ? ORDER BY published DESC", (source,))

    def since(self, days: int, sources: Optional[List[str]] = None) -> List[Article]:
        border = to_text(now() - timedelta(days=days))
        articles = self._query(
            "SELECT * FROM articles WHERE COALESCE(published, fetched_at) >= ? ORDER BY published DESC",
            (border,),
        )
        if sources:
            articles = [article for article in articles if article.source in sources]
        return articles

    def prune(self, keep_days: int = KEEP_DAYS) -> int:
        border = to_text(now() - timedelta(days=keep_days))
        with self._database.transaction() as connection:
            connection.execute("DELETE FROM runs WHERE started_at < ?", (border,))
            return connection.execute("DELETE FROM articles WHERE fetched_at < ?", (border,)).rowcount

    def count(self) -> int:
        with self._database.transaction() as connection:
            return connection.execute("SELECT COUNT(*) FROM articles").fetchone()[0]

    def _query(self, sql: str, params: tuple) -> List[Article]:
        with self._database.transaction() as connection:
            rows = connection.execute(sql, params).fetchall()
        return [
            Article(
                id=row["id"], title=row["title"], link=row["link"], author=row["author"],
                published=from_text(row["published"]), source=row["source"], text=row["text"],
                image=row["image"], tags=json.loads(row["tags"]), comments=row["comments"],
                content=row["content"],
            )
            for row in rows
        ]

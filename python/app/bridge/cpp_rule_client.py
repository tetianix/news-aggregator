import json
import urllib.error
import urllib.request
from typing import List

from app.models.article import Article


class RuleServerError(RuntimeError):
    pass


MAX_TEXT = 3000
MAX_FULL_TEXT = 10000
BATCH = 300


def clean(text: str) -> str:
    return text.encode("utf-8", "replace").decode("utf-8")


def searchable(article: Article) -> str:
    return clean(f"{article.title} {article.text[:MAX_TEXT]}".lower())


def full_text(article: Article) -> str:
    body = article.content or article.text
    return clean(f"{article.title} {body[:MAX_FULL_TEXT]}".lower())


class CppRuleClient:
    def __init__(self, base_url: str):
        self._base_url = base_url.rstrip("/")

    def filter(self, articles: List[Article], rule: dict) -> List[Article]:
        batches = [articles[start:start + BATCH] for start in range(0, len(articles), BATCH)] or [[]]
        matched: List[Article] = []
        for batch in batches:
            payload = {
                "rule": rule,
                "articles": [
                    {
                        "id": str(index),
                        "text": full_text(article),
                        "source": clean(article.source.lower()),
                        "author": clean(article.author.lower()),
                        "published": article.published.date().isoformat() if article.published else "",
                        "tags": [clean(tag.lower()) for tag in article.tags],
                    }
                    for index, article in enumerate(batch)
                ],
            }
            found = set(self._post("/filter", payload).get("matched", []))
            matched.extend(article for index, article in enumerate(batch) if str(index) in found)
        return matched

    def deduplicate(self, articles: List[Article], shingle_size: int, threshold: float) -> List[List[Article]]:
        payload = {
            "shingle_size": shingle_size,
            "threshold": threshold,
            "articles": [
                {"id": str(index), "text": searchable(article)}
                for index, article in enumerate(articles)
            ],
        }
        result = self._post("/dedup", payload)
        groups = result.get("groups")
        if groups is None:
            raise RuleServerError("C++-сервер не підтримує пошук дублікатів, перезбери і перезапусти rule_server")
        return [[articles[int(index)] for index in group] for group in groups]

    def _post(self, path: str, payload: dict) -> dict:
        try:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        except RecursionError:
            raise RuleServerError("правило надто вкладене") from None
        request = urllib.request.Request(
            f"{self._base_url}{path}",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as error:
            with error:
                message = self._error_message(error)
            if error.code == 404:
                raise RuleServerError(f"C++-сервер не знає {path}: перезбери і перезапусти rule_server") from None
            raise RuleServerError(f"C++-сервер відхилив запит: {message}") from None
        except (urllib.error.URLError, OSError):
            raise RuleServerError(
                f"C++-сервер не відповідає на {self._base_url}. Запусти cpp/build/rule_server"
            ) from None
        except ValueError:
            raise RuleServerError("C++-сервер повернув незрозумілу відповідь") from None

    @staticmethod
    def _error_message(error: urllib.error.HTTPError) -> str:
        try:
            return json.loads(error.read()).get("error", str(error))
        except (ValueError, AttributeError):
            return str(error)

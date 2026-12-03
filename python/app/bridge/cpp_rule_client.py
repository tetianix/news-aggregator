import json
import urllib.error
import urllib.request
from typing import List

from app.models.article import Article


class RuleServerError(RuntimeError):
    pass


class CppRuleClient:
    def __init__(self, base_url: str):
        self._base_url = base_url.rstrip("/")

    def filter(self, articles: List[Article], rule: dict) -> List[Article]:
        payload = {
            "rule": rule,
            "articles": [
                {
                    "id": str(index),
                    "text": f"{article.title} {article.text}".lower(),
                    "source": article.source.lower(),
                    "author": article.author.lower(),
                    "published": article.published.date().isoformat() if article.published else "",
                }
                for index, article in enumerate(articles)
            ],
        }
        result = self._post("/filter", payload)
        matched = set(result["matched"])
        return [article for index, article in enumerate(articles) if str(index) in matched]

    def deduplicate(self, articles: List[Article], shingle_size: int, threshold: float) -> List[List[Article]]:
        payload = {
            "shingle_size": shingle_size,
            "threshold": threshold,
            "articles": [
                {"id": str(index), "text": f"{article.title} {article.text}".lower()}
                for index, article in enumerate(articles)
            ],
        }
        result = self._post("/dedup", payload)
        return [[articles[int(index)] for index in group] for group in result["groups"]]

    def _post(self, path: str, payload: dict) -> dict:
        request = urllib.request.Request(
            f"{self._base_url}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as error:
            message = json.loads(error.read() or b"{}").get("error", str(error))
            raise RuleServerError(f"C++-сервер відхилив запит: {message}") from None
        except urllib.error.URLError:
            raise RuleServerError(
                f"C++-сервер не відповідає на {self._base_url}. Запусти cpp/build/rule_server"
            ) from None

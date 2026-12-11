import re
from collections import Counter
from typing import List, Tuple

from app.models.article import Article

WORD = re.compile(r"[a-zа-яіїєґ0-9+#'’ʼ]+")
LINK = re.compile(r"https?://\S+|www\.\S+|\b[\w-]+(?:\.[\w-]+)*\.(?:com|org|net|io|ua|dev|ai|html?)\b\S*")
STOP_WORDS = set("""
the and for with that this from your have will what about into more than they their when
which also just like over after were been has had its are was not but you how why new now
можна буде було були який яка яке які щоб також через після цього цієї того його її їх
вони воно вона ще вже коли тому тепер дуже може більше нові новий нова нове року році
для про при під над між але або чи як що це ця ці той та так ні не на до від за зі із
is of to in on at by an be it as or we if so do no up go my me he she his her our us its
ми ти ви він їй їм ну же би б в у і й з а о й то хто де там тут все всі
article comments comment url points http https www com html read more
here get got can use using used way ways make see learn one two first last best
short couple tip tips trick tricks week today day days time click free sign check out
""".split())


class TopWords:
    def __init__(self, limit: int = 5, min_length: int = 2):
        self._limit = limit
        self._min_length = min_length

    def count(self, articles: List[Article]) -> List[Tuple[str, int]]:
        boilerplate = self._boilerplate(articles)
        counter = Counter()
        for article in articles:
            words = self._words(article.title) | (self._words(article.text) - boilerplate.get(article.source, set()))
            counter.update(word for word in words if self._useful(word))
        return counter.most_common(self._limit)

    @staticmethod
    def _words(text: str) -> set:
        return set(WORD.findall(LINK.sub(" ", (text or "").lower())))

    def _boilerplate(self, articles: List[Article]) -> dict:
        by_source = {}
        for article in articles:
            by_source.setdefault(article.source, []).append(self._words(article.text))
        result = {}
        for source, texts in by_source.items():
            if len(texts) < 3:
                continue
            counts = Counter(word for words in texts for word in words)
            result[source] = {word for word, count in counts.items() if count >= 0.6 * len(texts)}
        return result

    def _useful(self, word: str) -> bool:
        return len(word) >= self._min_length and word not in STOP_WORDS and not word.isdigit()

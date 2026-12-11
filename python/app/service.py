from typing import List, Optional, Tuple

from app.bridge.cpp_rule_client import CppRuleClient
from app.cache.cached_source import CachedSource
from app.cache.database import ArticleRepository, Database
from app.cache.stats import DeliveryRecord, StatsRepository
from app.cache.users import PERIODS, Subscriber
from app.config import PERIOD_LABELS, AppConfig, dedup_settings
from app.dedup.merger import DuplicateMerger
from app.digest.digest import Digest, DigestBuilder
from app.filters.rule_parser import RuleParser
from app.models.article import Article
from app.sources.factory import SourceFactory
from app.sources.loader import LoadResult, SourceLoader


class NewsService:
    def __init__(self, config: AppConfig, database: Database, client: CppRuleClient):
        self.articles = ArticleRepository(database)
        self.stats = StatsRepository(database)
        self._client = client
        self._parser = RuleParser()
        self._merger = DuplicateMerger()
        self.apply(config)

    def apply(self, config: AppConfig) -> None:
        factory = SourceFactory()
        self.sources = [CachedSource(factory.create({"name": item.name, "type": item.type, "url": item.url}), self.articles)
                        for item in config.sources]
        self._shingle_size, self._threshold = dedup_settings(config)
        self._builder = DigestBuilder(max_articles=config.digest.max_articles)

    @property
    def source_names(self) -> List[str]:
        return [source.name for source in self.sources]

    def refresh(self) -> LoadResult:
        result = SourceLoader(self.sources).load()
        self.stats.record_run(result.seconds, result.per_source, result.errors)
        self.articles.prune()
        return result

    def recent(self, period: str, sources: Optional[List[str]] = None) -> List[Article]:
        return self.articles.since(PERIODS.get(period, 1), sources)

    def build_digest(self, expression: str, articles: List[Article], period: str = "", group_by: str = "source") -> Tuple[Digest, DeliveryRecord]:
        rule = self._parser.parse(expression)
        matched = self._client.filter(articles, rule)
        groups = self._client.deduplicate(matched, self._shingle_size, self._threshold)
        merged = self._merger.merge(groups)
        digest = self._builder.build(merged.articles, expression, merged.duplicates, PERIOD_LABELS.get(period, ""), group_by)
        record = DeliveryRecord(
            considered=len(articles),
            articles=digest.total,
            duplicates=merged.duplicates,
            per_source=digest.per_source,
            words=dict(digest.words),
            first_sources=merged.first_sources,
        )
        return digest, record

    def digest_for(self, subscriber: Subscriber) -> Tuple[Digest, DeliveryRecord]:
        articles = self.recent(subscriber.period, subscriber.sources)
        return self.build_digest(subscriber.rule, articles, subscriber.period, subscriber.group_by)

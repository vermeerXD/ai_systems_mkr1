from __future__ import annotations

import time

from core.config import Settings
from core.models import Accuracy, Candidate, CheckResult, Extraction, Source, Usage, Verification
from llm.llm import GeminiClient, LLMClient
from pipeline.extractors import BillNumberExtractor
from pipeline.prompts import PromptBuilder
from pipeline.ranking import SourceRanker
from search.search import DuckDuckGoSearch, FallbackSearch, PageFetcher, SearchProvider, TavilySearch
from storage.storage import RunRepository

import logging

log = logging.getLogger(__name__)


class FactChecker:
    def __init__(self, llm: LLMClient, search: SearchProvider, fetcher: PageFetcher,
                 ranker: SourceRanker, repository: RunRepository,
                 prompts: PromptBuilder | None = None,
                 bills: BillNumberExtractor | None = None,
                 max_candidates: int = 8,
                 prices: tuple[float, float] = (0.0, 0.0)):
        self._llm = llm
        self._search = search
        self._fetcher = fetcher
        self._ranker = ranker
        self._repo = repository
        self._prompts = prompts or PromptBuilder()
        self._bills = bills or BillNumberExtractor()
        self._max_candidates = max_candidates
        self._prices = prices

    @classmethod
    def from_settings(cls, s: Settings) -> FactChecker:
        providers: list[SearchProvider] = [DuckDuckGoSearch(s.search_region, s.results_per_query)]
        if s.tavily_api_key:
            providers.append(TavilySearch(s.tavily_api_key, s.results_per_query))
        return cls(
            llm=GeminiClient(s.gemini_api_key, s.model, s.fallback_models),
            search=FallbackSearch(providers),
            fetcher=PageFetcher(),
            ranker=SourceRanker(),
            repository=RunRepository(s.evidence_dir),
            max_candidates=s.max_candidates,
            prices=(s.price_in_per_mtok, s.price_out_per_mtok),
        )

    def check(self, text: str, links: list[str] | tuple = (), channel: str | None = None) -> CheckResult:
        started = time.perf_counter()
        usage = Usage()

        extraction = self._extract(text, usage)
        queries = list(dict.fromkeys(self._bills.queries(text) + extraction.queries))
        candidates = self._collect_candidates(queries, list(links))
        candidates = self._refine_with_bills(text, candidates)
        candidates = self._drop_wrong_bill_cards(text, candidates)
        verification = self._verify(text, extraction, candidates, usage)

        primary = self._sources(verification.primary_ids, candidates)
        accuracy, confidence = verification.accuracy, verification.confidence
        if not primary:
            accuracy, confidence = Accuracy.NOT_CONFIRMED, min(confidence, 60)
        elif accuracy is Accuracy.DISTORTED and confidence < 60:
            accuracy = Accuracy.PARTIAL
        elif not any(s.official for s in primary):
            confidence = min(confidence, 70)

        result = CheckResult(
            post=text[:1000],
            channel=channel,
            type=extraction.type,
            claims=extraction.claims,
            queries=queries,
            candidates=[c.url for c in candidates],
            primary=primary,
            secondary=self._sources(verification.secondary_ids, candidates),
            accuracy=accuracy,
            explanation=verification.explanation,
            quote=verification.quote,
            confidence=confidence,
            tokens_in=usage.input_tokens,
            tokens_out=usage.output_tokens,
            cost_usd=usage.cost(*self._prices),
            seconds=round(time.perf_counter() - started, 1),
            model=self._llm.model,
        )
        self._repo.save(result)
        return result

    def _extract(self, text: str, usage: Usage) -> Extraction:
        return Extraction.from_dict(self._llm.complete_json(self._prompts.extract(text), usage))

    def _collect_candidates(self, queries: list[str], links: list[str]) -> list[Candidate]:
        from_post = [Candidate(url=u, query="(з поста)", from_post=True) for u in links]
        found = self._search.search(queries) if queries else []
        ranked = self._ranker.rank(from_post + found, self._max_candidates)
        return self._fetcher.fetch_all(ranked)

    def _refine_with_bills(self, text: str, candidates: list[Candidate]) -> list[Candidate]:
        if any(self._ranker.is_bill_card(c) for c in candidates):
            return candidates

        known = set(self._bills.extract(text))
        corpus = "\n".join(f"{c.url}\n{c.title}\n{c.text}" for c in candidates)
        numbers = [n for n in self._bills.most_common(corpus) if n not in known]
        if not numbers:
            return candidates

        log.warning("Другий прохід: шукаю законопроєкти %s на сайті Ради", numbers)
        queries = [q for n in numbers for q in self._bills.queries_for(n)]
        found = self._ranker.rank(self._search.search(queries), limit=3)
        extra = self._fetcher.fetch_all(found)
        return self._ranker.rank(extra + candidates, self._max_candidates)

    def _drop_wrong_bill_cards(self, text: str, candidates: list[Candidate]) -> list[Candidate]:
        targets = self._bills.extract(text)
        if not targets:
            corpus = "\n".join(f"{c.url}\n{c.title}\n{c.text}" for c in candidates
                               if not self._ranker.is_official(c.host))
            targets = self._bills.most_common(corpus, n=1)
        if not targets:
            return candidates

        kept = []
        for c in candidates:
            is_card = self._ranker.is_bill_card(c)
            if is_card and not any(n in c.text for n in targets):
                log.warning("Відкинув картку %s: номер не збігається з %s", c.url, targets)
                continue
            kept.append(c)
        return kept

    def _verify(self, text: str, extraction: Extraction,
                candidates: list[Candidate], usage: Usage) -> Verification:
        if not candidates:
            return Verification()
        prompt = self._prompts.verify(text, extraction.claims, candidates)
        return Verification.from_dict(self._llm.complete_json(prompt, usage))

    def _sources(self, ids: list[int], candidates: list[Candidate]) -> list[Source]:
        seen: set[int] = set()
        out: list[Source] = []
        for i in ids:
            if 0 <= i < len(candidates) and i not in seen:
                seen.add(i)
                out.append(self._ranker.to_source(candidates[i]))
        return out
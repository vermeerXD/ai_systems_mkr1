from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor

import trafilatura
try:
    from ddgs import DDGS
except ImportError:
    from duckduckgo_search import DDGS

from core.models import Candidate

log = logging.getLogger(__name__)


class SearchProvider(ABC):
    @abstractmethod
    def search(self, queries: list[str]) -> list[Candidate]: ...


class DuckDuckGoSearch(SearchProvider):
    def __init__(self, region: str = "ua-uk", per_query: int = 6, pause_sec: float = 1.0):
        self._region = region
        self._per_query = per_query
        self._pause = pause_sec

    def search(self, queries: list[str]) -> list[Candidate]:
        client = DDGS()
        results: list[Candidate] = []
        seen: set[str] = set()
        for q in queries:
            for raw in self._query(client, q):
                url = raw.get("href") or raw.get("url")
                if not url or url in seen:
                    continue
                seen.add(url)
                results.append(Candidate(url=url, title=raw.get("title", ""),
                                         snippet=raw.get("body", ""), query=q))
            time.sleep(self._pause)
        return results

    def _query(self, client: DDGS, query: str) -> list[dict]:
        try:
            return client.text(query, region=self._region, max_results=self._per_query) or []
        except Exception as e:
            log.warning("Пошук '%s' не вдався: %s", query, e)
            return []


class PageFetcher:
    def __init__(self, max_chars: int = 2500, workers: int = 8):
        self._max_chars = max_chars
        self._workers = workers

    def fetch(self, candidate: Candidate) -> Candidate:
        try:
            raw = trafilatura.fetch_url(candidate.url)
            text = trafilatura.extract(raw, include_comments=False) if raw else None
        except Exception:
            text = None
        candidate.text = (text or candidate.snippet or "")[: self._max_chars]
        return candidate

    def fetch_all(self, candidates: list[Candidate]) -> list[Candidate]:
        if not candidates:
            return []
        with ThreadPoolExecutor(self._workers) as pool:
            return list(pool.map(self.fetch, candidates))


class TavilySearch(SearchProvider):
    def __init__(self, api_key: str, per_query: int = 6):
        from tavily import TavilyClient
        self._client = TavilyClient(api_key=api_key)
        self._per_query = per_query

    def search(self, queries: list[str]) -> list[Candidate]:
        results: list[Candidate] = []
        seen: set[str] = set()
        for q in queries:
            try:
                resp = self._client.search(query=q, max_results=self._per_query)
            except Exception as e:
                log.warning("Tavily '%s' не вдався: %s", q, e)
                continue
            for r in resp.get("results", []):
                url = r.get("url")
                if url and url not in seen:
                    seen.add(url)
                    results.append(Candidate(url=url, title=r.get("title", ""),
                                             snippet=r.get("content", ""), query=q))
        return results


class FallbackSearch(SearchProvider):
    def __init__(self, providers: list[SearchProvider]):
        if not providers:
            raise ValueError("Потрібен хоча б один пошуковий провайдер")
        self._providers = providers

    def search(self, queries: list[str]) -> list[Candidate]:
        results: list[Candidate] = []
        seen: set[str] = set()
        for q in queries:
            for provider in self._providers:
                found = provider.search([q])
                if found:
                    for c in found:
                        if c.url not in seen:
                            seen.add(c.url)
                            results.append(c)
                    break
                log.warning("%s: нічого для '%s' → наступний провайдер", type(provider).__name__, q)
        return results
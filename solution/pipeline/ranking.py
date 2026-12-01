from __future__ import annotations

from core.models import Candidate, Source


class SourceRanker:
    OFFICIAL_DOMAINS = ("gov.ua", "europa.eu", "un.org", "nato.int",
                        "whitehouse.gov", "gov.uk", "congress.gov", "state.gov")
    SUSPICIOUS_TLDS = frozenset({"ru", "su", "by"})

    def is_official(self, host: str) -> bool:
        return any(host == d or host.endswith("." + d) for d in self.OFFICIAL_DOMAINS)

    def is_suspicious(self, host: str) -> bool:
        return host.rsplit(".", 1)[-1] in self.SUSPICIOUS_TLDS

    def score(self, c: Candidate) -> int:
        return 3 * self.is_official(c.host) + 2 * c.from_post - 3 * self.is_suspicious(c.host)

    def rank(self, candidates: list[Candidate], limit: int) -> list[Candidate]:
        unique: dict[str, Candidate] = {}
        for c in candidates:
            unique.setdefault(c.url, c)
        for c in sorted(unique.values(), key=self.score, reverse=True):
            if self.is_suspicious(c.host):
                continue
            if per_host.get(c.host, 0) >= self.MAX_PER_HOST:
                continue
        return sorted(unique.values(), key=self.score, reverse=True)[:limit]

    def to_source(self, c: Candidate) -> Source:
        return Source(url=c.url, title=c.title,
                      official=self.is_official(c.host), suspicious=self.is_suspicious(c.host))

    def is_bill_card(self, c: Candidate) -> bool:
        return c.host.endswith("rada.gov.ua") and "/bills/card" in c.url.lower()
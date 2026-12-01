from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import asdict, dataclass, field
from enum import Enum
from urllib.parse import urlparse


def host_of(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")


class Accuracy(str, Enum):
    MATCHES = "відповідає"
    PARTIAL = "частково"
    DISTORTED = "перекручено"
    NOT_CONFIRMED = "не підтверджено"

    @classmethod
    def parse(cls, value: object) -> Accuracy:
        v = str(value or "").strip().lower()
        return next((item for item in cls if item.value == v), cls.NOT_CONFIRMED)

    @property
    def icon(self) -> str:
        return {"відповідає": "🟢", "частково": "🟡", "перекручено": "🔴"}.get(self.value, "⚪️")


class Verdict(str, Enum):
    OK = "ok"
    PARTIAL = "partial"
    BAD = "bad"

    @classmethod
    def parse(cls, value: str) -> Verdict | None:
        try:
            return cls(value)
        except ValueError:
            return None


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0

    def add(self, input_tokens: int, output_tokens: int) -> None:
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens

    def cost(self, price_in_per_mtok: float, price_out_per_mtok: float) -> float:
        return round(self.input_tokens / 1e6 * price_in_per_mtok
                     + self.output_tokens / 1e6 * price_out_per_mtok, 6)


@dataclass
class Candidate:
    url: str
    title: str = ""
    snippet: str = ""
    query: str = ""
    text: str = ""
    from_post: bool = False

    @property
    def host(self) -> str:
        return host_of(self.url)

    def to_prompt(self, idx: int) -> str:
        return f"[{idx}] {self.url}\nЗаголовок: {self.title}\nТекст: {self.text or self.snippet}"


@dataclass
class Source:
    url: str
    title: str
    official: bool
    suspicious: bool

    @property
    def host(self) -> str:
        return host_of(self.url)

    @property
    def label(self) -> str:
        return (self.title or self.host)[:90]


@dataclass
class Extraction:
    type: str = "інше"
    claims: list[str] = field(default_factory=list)
    queries: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict, max_queries: int = 5) -> Extraction:
        def strings(key: str) -> list[str]:
            raw = data.get(key, [])
            return [x.strip() for x in raw if isinstance(x, str) and x.strip()] if isinstance(raw, list) else []
        return cls(
            type=str(data.get("type") or "інше"),
            claims=strings("claims")[:3],
            queries=strings("queries")[:max_queries],
        )


@dataclass
class Verification:
    primary_ids: list[int] = field(default_factory=list)
    secondary_ids: list[int] = field(default_factory=list)
    accuracy: Accuracy = Accuracy.NOT_CONFIRMED
    explanation: str = "Не вдалося знайти релевантні джерела."
    quote: str = ""
    confidence: int = 0

    @staticmethod
    def _ids(raw: object) -> list[int]:
        ids = []
        for x in raw if isinstance(raw, list) else []:
            try:
                ids.append(int(x))
            except (TypeError, ValueError):
                continue
        return ids

    @staticmethod
    def _confidence(raw: object) -> int:
        try:
            return max(0, min(100, int(float(raw))))
        except (TypeError, ValueError):
            return 0

    @classmethod
    def from_dict(cls, data: dict) -> Verification:
        if not data:
            return cls()
        return cls(
            primary_ids=cls._ids(data.get("primary"))[:2],
            secondary_ids=cls._ids(data.get("secondary"))[:3],
            accuracy=Accuracy.parse(data.get("accuracy")),
            explanation=str(data.get("explanation") or "Не вдалося знайти релевантні джерела."),
            quote=str(data.get("quote") or ""),
            confidence=cls._confidence(data.get("confidence")),
        )


@dataclass
class CheckResult:
    post: str
    channel: str | None
    type: str
    claims: list[str]
    queries: list[str]
    candidates: list[str]
    primary: list[Source]
    secondary: list[Source]
    accuracy: Accuracy
    explanation: str
    quote: str
    confidence: int
    tokens_in: int
    tokens_out: int
    cost_usd: float
    seconds: float
    model: str
    run_id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    ts: str = field(default_factory=lambda: dt.datetime.now().isoformat(timespec="seconds"))

    def to_dict(self) -> dict:
        data = asdict(self)
        data["accuracy"] = self.accuracy.value
        return data
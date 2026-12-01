from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

_DEFAULT_EVIDENCE = Path(__file__).resolve().parents[2] / "evidence"


def _float_env(name: str, default: float = 0.0) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str
    model: str
    tg_token: str
    allowed_users: frozenset[int]
    evidence_dir: Path
    price_in_per_mtok: float
    price_out_per_mtok: float
    max_candidates: int = 8
    results_per_query: int = 6
    search_region: str = "ua-uk"
    fallback_models: tuple[str, ...] = ()
    tavily_api_key: str = ""

    @classmethod
    def from_env(cls) -> Settings:
        users = frozenset(
            int(x) for x in os.getenv("ALLOWED_USERS", "").split(",") if x.strip().isdigit()
        )
        evidence = Path(os.getenv("EVIDENCE_DIR", _DEFAULT_EVIDENCE))
        evidence.mkdir(parents=True, exist_ok=True)
        return cls(
            gemini_api_key=os.getenv("GEMINI_API_KEY", ""),
            model=os.getenv("MODEL", "gemini-2.5-flash"),
            tg_token=os.getenv("TG_TOKEN", ""),
            allowed_users=users,
            evidence_dir=evidence,
            price_in_per_mtok=_float_env("PRICE_IN_PER_MTOK"),
            price_out_per_mtok=_float_env("PRICE_OUT_PER_MTOK"),
            fallback_models=tuple(
                m.strip() for m in os.getenv("MODEL_FALLBACKS", "").split(",") if m.strip()
            ),
            tavily_api_key=os.getenv("TAVILY_API_KEY", ""),
        )
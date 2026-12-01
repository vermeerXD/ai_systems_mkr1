from __future__ import annotations

import datetime as dt
import json
import threading
from pathlib import Path

from core.models import CheckResult, Verdict


class JsonlStore:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def append(self, record: dict) -> None:
        line = json.dumps(record, ensure_ascii=False) + "\n"
        with self._lock, self.path.open("a", encoding="utf-8") as f:
            f.write(line)

    def read_all(self) -> list[dict]:
        if not self.path.exists():
            return []
        records = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return records


class RunRepository(JsonlStore):
    FILE = "runs.jsonl"

    def __init__(self, evidence_dir: Path):
        super().__init__(evidence_dir / self.FILE)

    def save(self, result: CheckResult) -> None:
        self.append(result.to_dict())


class FeedbackRepository(JsonlStore):
    FILE = "feedback.jsonl"

    def __init__(self, evidence_dir: Path):
        super().__init__(evidence_dir / self.FILE)

    def add(self, run_id: str, verdict: Verdict, user_id: int | None = None) -> None:
        self.append({"run_id": run_id, "verdict": verdict.value, "user_id": user_id,
                     "ts": dt.datetime.now().isoformat(timespec="seconds")})

    def latest(self) -> dict[str, Verdict]:
        out: dict[str, Verdict] = {}
        for r in self.read_all():
            v = Verdict.parse(r.get("verdict", ""))
            if v and r.get("run_id"):
                out[r["run_id"]] = v
        return out
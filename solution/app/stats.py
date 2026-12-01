from __future__ import annotations

import argparse
from collections import Counter

from core.config import Settings
from core.models import Verdict
from storage.storage import FeedbackRepository, RunRepository


class StatsReport:
    def __init__(self, runs: RunRepository, feedback: FeedbackRepository):
        self._runs = runs
        self._feedback = feedback

    def render(self, baseline_min: float | None = None, check_min: float = 1.0) -> str:
        runs = self._runs.read_all()
        if not runs:
            return "Ще немає запусків."
        verdicts = self._feedback.latest()
        n = len(runs)
        rated = [verdicts[r["run_id"]] for r in runs if r["run_id"] in verdicts]
        c = Counter(rated)
        found = sum(bool(r["primary"]) for r in runs)
        official = sum(any(s["official"] for s in r["primary"]) for r in runs)
        avg_sec = sum(r["seconds"] for r in runs) / n
        avg_cost = sum(r["cost_usd"] for r in runs) / n
        accuracy = Counter(r["accuracy"] for r in runs)
        by_type = Counter(r["type"] for r in runs)
        precision = f"{c[Verdict.OK] / len(rated):.0%}" if rated else "—"

        lines = [
            f"Запусків: {n}, оцінено вручну: {len(rated)}", "",
            "| Показник | Значення |", "|---|---|",
            f"| Бот запропонував першоджерело | {found}/{n} ({found / n:.0%}) |",
            f"| …з них офіційне (.gov.ua тощо) | {official} |",
            f"| Правильно / Частково / Не те | {c[Verdict.OK]} / {c[Verdict.PARTIAL]} / {c[Verdict.BAD]} |",
            f"| Точність («Правильно» серед оцінених) | {precision} |",
            f"| Середній час бота | {avg_sec:.0f} с |",
            f"| Середня вартість прогону | ${avg_cost:.5f} |",
            f"| Типи постів | {dict(by_type)} |",
            f"| Оцінки постів | {dict(accuracy)} |",
        ]
        if baseline_min:
            after = avg_sec / 60 + check_min
            lines += [
                "", "| Показник | До AI | Після AI |", "|---|---|---|",
                f"| Час на 1 пост | {baseline_min:.0f} хв | {after:.1f} хв "
                f"(бот {avg_sec / 60:.1f} + перевірка {check_min:g}) |",
                f"| Економія часу | — | {1 - after / baseline_min:.0%} |",
                f"| Вартість прогону | 0 | ${avg_cost:.5f} |",
            ]
        return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--baseline-min", type=float, help="середній час ручного пошуку першоджерела, хв")
    ap.add_argument("--check-min", type=float, default=1.0, help="хв на перевірку відповіді бота")
    args = ap.parse_args()

    s = Settings.from_env()
    report = StatsReport(RunRepository(s.evidence_dir), FeedbackRepository(s.evidence_dir))
    print(report.render(args.baseline_min, args.check_min))


if __name__ == "__main__":
    main()
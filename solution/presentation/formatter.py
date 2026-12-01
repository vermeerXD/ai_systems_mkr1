from __future__ import annotations

import html
import re
from abc import ABC, abstractmethod

from core.models import CheckResult, Source


class ResultFormatter(ABC):
    @abstractmethod
    def format(self, result: CheckResult) -> str: ...


class TelegramHtmlFormatter(ResultFormatter):
    def format(self, r: CheckResult) -> str:
        if not r.candidates:
            return ("<b>Пошук не повернув жодного результату.</b>\n"
                    "Найімовірніше, пошуковик тимчасово обмежив запити. Спробуй за кілька хвилин.\n\n"
                    f"<code>id {r.run_id} · {r.seconds}s</code>")

        e = html.escape
        lines = [
            f"<b>Тип:</b> {e(r.type)}",
            f"<b>Оцінка:</b> {r.accuracy.icon} {e(r.accuracy.value)} · впевненість {r.confidence}%",
            "",
        ]
        if r.primary:
            lines += ["<b>Першоджерело:</b>", *map(self._source_line, r.primary)]
        else:
            lines.append("<b>Першоджерело не знайдено</b>")
        if r.secondary:
            lines += ["", "<b>Також пишуть:</b>", *map(self._source_line, r.secondary)]
        if r.quote:
            lines += ["", f"<i>«{e(r.quote)}»</i>"]
        lines += ["", e(r.explanation), "",
                  f"<code>id {r.run_id} · {r.seconds}s · ${r.cost_usd}</code>"]
        return "\n".join(lines)

    @staticmethod
    def _source_line(s: Source) -> str:
        tag = " 🏛" if s.official else (" ⚠️ рос./біл. ресурс" if s.suspicious else "")
        return f'• <a href="{html.escape(s.url)}">{html.escape(s.label)}</a>{tag}'


class PlainTextFormatter(ResultFormatter):
    def __init__(self):
        self._html = TelegramHtmlFormatter()

    def format(self, r: CheckResult) -> str:
        text = html.unescape(re.sub(r"<[^>]+>", "", self._html.format(r)))
        urls = "\n".join(f"  {s.url}" for s in r.primary + r.secondary)
        return f"{text}\n\nПосилання:\n{urls}" if urls else text
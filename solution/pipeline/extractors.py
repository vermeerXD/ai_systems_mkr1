from __future__ import annotations

import re
from collections import Counter


class BillNumberExtractor:
    _TRIGGER = re.compile(r"законопро[єе]кт|про[єе]кт\w*\s+закону|zakonoproi?e?kt", re.I)
    _NUMBER = re.compile(
        r"(?:№|законопро[єе]кт\w*\s*№?|zakonoproi?e?kt\w*[-_]?)\s*"
        r"(\d{4,5}(?:-[\dА-Яа-яA-Za-z]{1,3})?)",
        re.I,
    )

    def extract(self, text: str) -> list[str]:
        if not self._TRIGGER.search(text):
            return []
        return list(dict.fromkeys(self._NUMBER.findall(text)))

    def most_common(self, text: str, n: int = 2) -> list[str]:
        if not self._TRIGGER.search(text):
            return []
        return [num for num, _ in Counter(self._NUMBER.findall(text)).most_common(n)]

    @staticmethod
    def queries_for(number: str) -> list[str]:
        return [f"законопроєкт {number} site:itd.rada.gov.ua", f"законопроєкт №{number}"]

    def queries(self, text: str) -> list[str]:
        return [q for n in self.extract(text) for q in self.queries_for(n)]


class LinkExtractor:
    _URL = re.compile(r"https?://[^\s<>\"')\]]+")

    def extract(self, text: str) -> list[str]:
        return list(dict.fromkeys(self._URL.findall(text)))
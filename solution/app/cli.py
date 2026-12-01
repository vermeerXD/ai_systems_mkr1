from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from core.config import Settings
from pipeline.extractors import LinkExtractor
from pipeline.factchecker import FactChecker
from presentation.formatter import PlainTextFormatter


def main() -> None:
    logging.basicConfig(level=logging.WARNING)
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*", type=Path, help="файли з текстами постів (за замовчуванням stdin)")
    args = ap.parse_args()

    checker = FactChecker.from_settings(Settings.from_env())
    formatter, links = PlainTextFormatter(), LinkExtractor()
    texts = [f.read_text(encoding="utf-8") for f in args.files] or [sys.stdin.read()]

    for text in texts:
        result = checker.check(text, links.extract(text))
        print(formatter.format(result))
        print("-" * 60)


if __name__ == "__main__":
    main()
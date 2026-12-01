from __future__ import annotations

import json
import logging
import re
import time
from abc import ABC, abstractmethod

from google import genai
from google.genai import types

from core.models import Usage

log = logging.getLogger(__name__)


class LLMClient(ABC):
    def __init__(self, model: str):
        self.model = model

    @abstractmethod
    def complete_json(self, prompt: str, usage: Usage) -> dict: ...

    @staticmethod
    def parse_json(text: str) -> dict:
        text = (text or "").strip()
        for chunk in (text, *re.findall(r"\{.*\}", text, re.S)):
            try:
                data = json.loads(chunk)
            except json.JSONDecodeError:
                continue
            if isinstance(data, dict):
                return data
        return {}


class GeminiClient(LLMClient):
    TRANSIENT_CODES = {429, 500, 502, 503, 504}

    def __init__(self, api_key: str, model: str, fallback_models: tuple[str, ...] = (),
                 temperature: float = 0.2, rounds: int = 2, round_pause_sec: float = 3.0):
        if not api_key:
            raise ValueError("GEMINI_API_KEY не задано")
        super().__init__(model)
        self._models = [model, *[m for m in fallback_models if m and m != model]]
        self._client = genai.Client(api_key=api_key)
        self._config = types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=temperature,
        )
        self._rounds = rounds
        self._pause = round_pause_sec

    def complete_json(self, prompt: str, usage: Usage) -> dict:
        response = self._generate_with_fallback(prompt)
        self._track_usage(response, usage)
        return self.parse_json(response.text or "")

    def _generate_with_fallback(self, prompt: str):
        last_error: Exception | None = None
        for round_no in range(1, self._rounds + 1):
            for model in self._models:
                try:
                    response = self._client.models.generate_content(
                        model=model, contents=prompt, config=self._config)
                    self.model = model  # у логах буде видно, яка модель реально відповіла
                    return response
                except Exception as e:
                    code = self._code(e)
                    if code != 404 and code not in self.TRANSIENT_CODES:
                        raise
                    last_error = e
                    log.warning("%s: помилка %s → наступна модель", model, code)
            if round_no < self._rounds:
                log.warning("Жодна модель не відповіла, коло %d через %.0f с", round_no + 1, self._pause)
                time.sleep(self._pause)
        raise last_error or RuntimeError("Жодна модель не відповіла")

    @staticmethod
    def _code(error: Exception) -> int | None:
        code = getattr(error, "code", None)
        if isinstance(code, int):
            return code
        s = str(error)
        for c in (404, 429, 500, 502, 503, 504):
            if s.startswith(str(c)):
                return c
        return None

    @staticmethod
    def _track_usage(response, usage: Usage) -> None:
        meta = getattr(response, "usage_metadata", None)
        if not meta:
            return
        out = (meta.candidates_token_count or 0) + (getattr(meta, "thoughts_token_count", None) or 0)
        usage.add(meta.prompt_token_count or 0, out)
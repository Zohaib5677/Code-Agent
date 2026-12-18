from typing import Callable, Optional
from openai import OpenAI

# ── Official DeepSeek API ─────────────────────────────────────────────────────
DEEPSEEK_BASE = "https://api.deepseek.com"
MODEL = "deepseek-v4-pro"

# Off-peak pricing per million tokens (Mon-Fri outside 01:00-04:00 & 06:00-10:00 UTC)
# Peak rates are exactly 2× these. Run off-peak to halve your bill.
_PRICE_INPUT_MISS = 0.66   # cache miss
_PRICE_INPUT_HIT  = 0.022  # cache hit (~97% cheaper — kicks in on Call 2 of same run)
_PRICE_OUTPUT     = 1.98

# thinking disabled: prevents ~80K hidden reasoning tokens per call
_THINKING_OFF = {"thinking": {"type": "disabled"}}

# ── System prompts ────────────────────────────────────────────────────────────
# Short, role-specific, identical within each role → maximises prefix caching.

PLANNER_SYSTEM = """\
You are a software architect. Analyse architecture documentation and produce \
structured JSON file plans. Output valid JSON only — no markdown, no prose."""

GENERATOR_SYSTEM = """\
You are a code file generator. Output complete, production-ready files using \
ONLY this exact format — no other text anywhere:

<file path="relative/path/to/file">
[complete file content]
</file>

Start your response immediately with <file — zero preamble. \
End immediately after the last </file> — zero summary. \
No truncation. No placeholders."""


class DeepSeekClient:
    def __init__(self, api_key: str):
        self._client = OpenAI(api_key=api_key, base_url=DEEPSEEK_BASE)
        self.prompt_tokens: int = 0
        self.completion_tokens: int = 0
        # Accurate cache tracking — DeepSeek returns these separately in usage
        self.cache_hit_tokens: int = 0
        self.cache_miss_tokens: int = 0

    @property
    def cost(self) -> float:
        # Use accurate cache hit/miss counts when available, else fall back to
        # treating all prompt tokens as cache misses (conservative overestimate).
        if self.cache_hit_tokens or self.cache_miss_tokens:
            input_cost = (
                self.cache_miss_tokens / 1_000_000 * _PRICE_INPUT_MISS
                + self.cache_hit_tokens / 1_000_000 * _PRICE_INPUT_HIT
            )
        else:
            input_cost = self.prompt_tokens / 1_000_000 * _PRICE_INPUT_MISS
        return input_cost + self.completion_tokens / 1_000_000 * _PRICE_OUTPUT

    def _record_usage(self, usage) -> None:
        if not usage:
            return
        self.prompt_tokens     += usage.prompt_tokens     or 0
        self.completion_tokens += usage.completion_tokens or 0
        # DeepSeek-specific cache fields (safe getattr — absent on some responses)
        self.cache_hit_tokens  += getattr(usage, "prompt_cache_hit_tokens",  0) or 0
        self.cache_miss_tokens += getattr(usage, "prompt_cache_miss_tokens", 0) or 0

    def call(
        self,
        system: str,
        user_message: str,
        stream_cb: Optional[Callable[[str], None]] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        messages = [
            {"role": "system", "content": system},
            {"role": "user",   "content": user_message},
        ]
        common: dict = dict(
            model=MODEL,
            messages=messages,
            extra_body=_THINKING_OFF,
        )
        if max_tokens:
            common["max_tokens"] = max_tokens

        if stream_cb:
            resp = self._client.chat.completions.create(
                **common,
                stream=True,
                stream_options={"include_usage": True},
            )
            full = ""
            for chunk in resp:
                delta = chunk.choices[0].delta.content or "" if chunk.choices else ""
                if delta:
                    full += delta
                    stream_cb(delta)
                if hasattr(chunk, "usage") and chunk.usage:
                    self._record_usage(chunk.usage)
            return full

        resp = self._client.chat.completions.create(**common)
        self._record_usage(resp.usage)
        choice = resp.choices[0]
        content = choice.message.content
        if not content:
            reason = getattr(choice, "finish_reason", "unknown")
            raise RuntimeError(
                f"API returned empty content (finish_reason={reason!r}). "
                f"Possible causes: content filter, rate limit, or token cap."
            )
        return content

    def test(self) -> tuple:
        """Returns (ok: bool, detail: str)."""
        try:
            self._client.chat.completions.create(
                model=MODEL,
                messages=[{"role": "user", "content": "hi"}],
                max_tokens=5,
                extra_body=_THINKING_OFF,
            )
            return True, "OK"
        except Exception as exc:
            return False, str(exc)

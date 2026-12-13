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

    @property
    def cost(self) -> float:
        return (
            self.prompt_tokens     / 1_000_000 * _PRICE_INPUT_MISS
            + self.completion_tokens / 1_000_000 * _PRICE_OUTPUT
        )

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
                stream_options={"include_usage": True},  # exact token count in stream
            )
            full = ""
            for chunk in resp:
                delta = chunk.choices[0].delta.content or ""
                if delta:
                    full += delta
                    stream_cb(delta)
                # usage arrives on the final chunk when include_usage=True
                if hasattr(chunk, "usage") and chunk.usage:
                    self.prompt_tokens     += chunk.usage.prompt_tokens     or 0
                    self.completion_tokens += chunk.usage.completion_tokens or 0
            return full

        resp = self._client.chat.completions.create(**common)
        if resp.usage:
            self.prompt_tokens     += resp.usage.prompt_tokens     or 0
            self.completion_tokens += resp.usage.completion_tokens or 0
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

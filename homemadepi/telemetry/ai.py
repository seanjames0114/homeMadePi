"""Tokens, cost and duration of calls to Claude."""
import time

from .recorder import elapsed_ms, error, record

AI_SERVICE = "Claude AI"

# USD per million tokens: (input, output), then the rates for prompts over 100K tokens.
# Update these if you change the chat model or prices change.
AI_PRICES = {"claude-haiku-5-5": ((0.10, 0.50), (0.50, 2.50))}


def ai_usage(model: str, usage) -> dict:
    """Tokens and estimated cost of one call. Cached input is billed at 0.1x, saving it at 1.25x."""
    read = getattr(usage, "cache_read_input_tokens", 0) or 0
    write = getattr(usage, "cache_creation_input_tokens", 0) or 0
    tokens_in, cost = usage.input_tokens + read + write, None
    if model in AI_PRICES:
        rate_in, rate_out = AI_PRICES[model][1 if tokens_in > 100_000 else 0]
        cost = ((usage.input_tokens + read * 0.1 + write * 1.25) * rate_in + usage.output_tokens * rate_out) / 1_000_000
    return {"tokens_in": tokens_in, "tokens_out": usage.output_tokens, "cost": cost}


def ai_call(create, **kwargs):
    """Run client.messages.create and record its model, tokens, cost and duration."""
    model, start = kwargs.get("model"), time.perf_counter()
    try:
        response = create(**kwargs)
    except Exception as exc:
        status = getattr(exc, "status_code", None)
        record("ai", model, service=AI_SERVICE, ok=0, status=status, ms=elapsed_ms(start))
        error(AI_SERVICE, getattr(exc, "message", None) or f"{type(exc).__name__}: {exc}", exc, status=status)
        raise
    record("ai", model, service=AI_SERVICE, ms=elapsed_ms(start), **ai_usage(model, response.usage))
    return response

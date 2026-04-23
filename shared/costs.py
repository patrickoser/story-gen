"""
costs.py — Lightweight per-run cost accumulator.

Each module calls add() as it consumes API resources.
main.py calls summary() at the end to log and save cost estimates.

All rates are approximate — for reference only, not exact billing.
"""

# ── Approximate rates (USD) ──────────────────────────────────────────────────
CLAUDE_INPUT_PER_MTOK   = 3.00     # claude-sonnet-4-6
CLAUDE_OUTPUT_PER_MTOK  = 15.00    # claude-sonnet-4-6
CLAUDE_OPUS_INPUT_PER_MTOK  = 15.00   # claude-opus-4-6
CLAUDE_OPUS_OUTPUT_PER_MTOK = 75.00   # claude-opus-4-6
FLUX_DEV_PER_IMAGE      = 0.045    # fal-ai/flux/dev, 1080×1920
FLUX_GENERAL_PER_IMAGE  = 0.055    # fal-ai/flux-general (IP-Adapter), 1080×1920
FLUX_REF_PER_IMAGE      = 0.025    # fal-ai/flux/dev, 768×1024 character reference
KLING_PER_CLIP_5S       = 0.14     # fal-ai/kling-video/v1.6 standard, 5s
KLING_PER_CLIP_10S      = 0.28     # fal-ai/kling-video/v1.6 standard, 10s
EL_PER_CHAR             = 0.0003   # ElevenLabs eleven_multilingual_v2 ($0.30/1000 chars)
OPENAI_TTS_HD_PER_CHAR  = 0.00003  # OpenAI tts-1-hd ($30/1M chars)

_line_items: list[tuple[str, float, str]] = []


def add(service: str, cost: float, note: str = "") -> None:
    """Record a cost line item. Thread-safe via Python GIL."""
    _line_items.append((service, cost, note))


def summary() -> dict:
    """Return a dict with line items, per-service totals, and grand total."""
    totals: dict[str, float] = {}
    for service, cost, _ in _line_items:
        totals[service] = totals.get(service, 0.0) + cost
    return {
        "line_items": [
            {"service": s, "cost_usd": round(c, 5), "note": n}
            for s, c, n in _line_items
        ],
        "by_service": {k: round(v, 4) for k, v in sorted(totals.items())},
        "total_usd": round(sum(totals.values()), 4),
    }


def reset() -> None:
    _line_items.clear()

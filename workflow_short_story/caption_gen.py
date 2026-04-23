"""
caption_gen.py — Generates platform-specific captions using Claude.

Returns a dict with captions for Instagram, YouTube, and TikTok.
Single Claude call generates all three variants efficiently.
"""
import json
import anthropic

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shared.config import ANTHROPIC_API_KEY
from shared.logger import get_logger
from shared import costs

log = get_logger("caption_gen")

_SYSTEM_PROMPT = (
    "You are a multi-platform social media content strategist specializing in short-form video. "
    "You write captions that drive saves, shares, and comments — the metrics that grow channels. "
    "Return ONLY valid JSON, no markdown fences, no explanations."
)

_USER_TEMPLATE = """Write captions for a short story video posted to Instagram, YouTube Shorts, and TikTok.

STORY TITLE: {title}
GENRE: {genre}
TONE: {genre_tone}
STORY SUMMARY: {story_text}{series_block}

PLATFORM REQUIREMENTS:

Instagram:
- First 125 chars visible before "...more" — this is the hook. Make it emotional, specific, and impossible to ignore. No generic openers.
- Body: 2-4 short punchy lines. Create emotional resonance. Use line breaks for rhythm (write each line as a separate sentence ending with a newline).
- End with a question or CTA that drives comments — make it personal and easy to answer (e.g. "Have you ever had a moment like this?", "Tag someone who needs to hear this today.")
- Blank line, then 5-8 hashtags: mix of large (#motivation, #storytime) and niche (#shortfilm, #humanstories) — no spaces in tags
- Total caption including hashtags optimized for saves and shares, not just likes

YouTube Shorts:
- Description shown below the Short
- Start with the story title or a punchy reframe of it (this becomes searchable)
- 2-3 sentences max describing the story without spoiling it
- End with: "Like + Follow for daily stories"
- Add #Shorts and 2-3 topic hashtags at the end

TikTok:
- Very short (under 150 chars) — TikTok users read less
- Punchy, conversational, lower-case energy
- End with a question to drive comments
- 3 hashtags max — use a mix of niche and trending{tiktok_series_note}

Return exactly this JSON:
{{
  "instagram": "full instagram caption including hashtags",
  "youtube": "full youtube description including #Shorts",
  "tiktok": "full tiktok caption including hashtags"
}}"""

_GENRE_TONES = {
    "inspirational": "warm, sincere, hopeful — speaks to shared human experience",
    "horror":        "eerie, intriguing — creates curiosity without spoiling the scare",
    "fantasy":       "lyrical, mythical — evokes wonder and timelessness",
    "sci-fi":        "thought-provoking, slightly mysterious — poses a question",
    "romance":       "tender, emotionally resonant — creates longing and connection",
}


def generate_captions(title: str, story_text: str, genre: str, series_name: str = "", chapter: int = 0) -> dict:
    """
    Generate platform-specific captions for Instagram, YouTube, and TikTok.

    Args:
        title: Story title
        story_text: Full story text
        genre: Story genre
        series_name: Optional series name (e.g. "The Lighthouse Keeper")
        chapter: Optional chapter number within the series

    Returns:
        Dict with keys: instagram, youtube, tiktok
    """
    genre = genre.lower()
    genre_tone = _GENRE_TONES.get(genre, _GENRE_TONES["inspirational"])
    story_summary = story_text[:400] + ("..." if len(story_text) > 400 else "")

    # Build series-specific blocks
    series_block = ""
    tiktok_series_note = ""
    if series_name and chapter:
        hashtag = "#" + series_name.replace(" ", "")
        series_block = (
            f"\nSERIES: This is Chapter {chapter} of \"{series_name}\".\n"
            f"- Include the series name and chapter number naturally in the Instagram and YouTube captions\n"
            f"- Add {hashtag} as a hashtag on all platforms\n"
            f"- For TikTok, open with or end with \"Chapter {chapter} of {series_name}\" naturally in the caption"
        )
        tiktok_series_note = f"\n- Include \"Chapter {chapter} of {series_name}\" and add {hashtag}"

    user_prompt = _USER_TEMPLATE.format(
        title=title,
        genre=genre,
        story_text=story_summary,
        genre_tone=genre_tone,
        series_block=series_block,
        tiktok_series_note=tiktok_series_note,
    )

    log.info("Generating platform captions (Instagram / YouTube / TikTok)...")

    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    message = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=512,
        system=_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_prompt}],
    )

    _in_cost = message.usage.input_tokens / 1_000_000 * costs.CLAUDE_INPUT_PER_MTOK
    _out_cost = message.usage.output_tokens / 1_000_000 * costs.CLAUDE_OUTPUT_PER_MTOK
    costs.add("claude", _in_cost + _out_cost, f"caption_gen: {message.usage.input_tokens}in/{message.usage.output_tokens}out tok")

    raw = message.content[0].text.strip()

    # Strip markdown fences if present
    if raw.startswith("```"):
        lines = raw.splitlines()
        inner = lines[1:-1] if lines[-1].strip() == "```" else lines[1:]
        raw = "\n".join(inner).strip()

    try:
        captions = json.loads(raw)
    except json.JSONDecodeError:
        log.error(f"Failed to parse captions JSON:\n{raw}")
        raise

    log.info(
        f"Captions generated — IG: {len(captions.get('instagram',''))}c "
        f"| YT: {len(captions.get('youtube',''))}c "
        f"| TT: {len(captions.get('tiktok',''))}c"
    )
    return captions


# Backwards-compatible alias for any code still calling generate_caption()
def generate_caption(title: str, story_text: str, genre: str, series_name: str = "", chapter: int = 0) -> str:
    return generate_captions(title, story_text, genre, series_name=series_name, chapter=chapter)["instagram"]

"""
story_gen.py — Generates a short story + scene descriptions using Claude.

Returns a dict with:
  - story_text: str  (~120 words, ~55 seconds narrated)
  - scenes: list[str]  (10 visual scene descriptions for image generation)
"""
import json
import random
import anthropic

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shared.config import ANTHROPIC_API_KEY, TARGET_STORY_WORDS, OUTPUT_ROOT
from shared.logger import get_logger
from shared import costs

log = get_logger("story_gen")

_STORY_HISTORY_PATH = OUTPUT_ROOT / "story_history.json"
_HISTORY_AVOID_COUNT = 6  # how many recent stories to inject as "avoid these"

# Abstract protagonist archetypes — combinatorial, not thematic
_PROTAGONIST_TYPES = [
    "a solitary figure who operates at the edges of a community (hermit, lighthouse keeper, night watchman, archivist)",
    "an ordinary person caught between two worlds (a translator, a border guard, a ferryman, a customs officer)",
    "a creator whose work outlives them (a sculptor, a letter-writer, a clockmaker, a mapmaker)",
    "a protector who cannot protect what matters most",
    "a stranger who arrives at exactly the wrong moment",
    "a child or ancient elder who understands something no one else does",
    "a non-human entity with human longing (a spirit, an echo, a constructed being, a remnant)",
    "a collective — a village, a family, a crew — whose individual voices merge into one",
    "an observer who watches but never intervenes, until now",
    "a returning figure who finds everything changed except the one thing they needed to change",
]

_WRITING_STYLES = {
    "lyrical": (
        "PROSE STYLE — lyrical and sensory: "
        "Use flowing, image-rich sentences. Let one strong metaphor breathe across multiple lines. "
        "Sound matters — read each sentence for rhythm before committing to it. "
        "Prioritize sensory texture: what something smells like, how light moves, the weight of stillness."
    ),
    "sparse": (
        "PROSE STYLE — sparse and restrained: "
        "Use short, declarative sentences. Few adjectives. Trust the reader to feel what you don't say. "
        "Silence and whitespace carry the weight. No stacked descriptors. "
        "If a sentence has more than two clauses, split it."
    ),
    "urgent": (
        "PROSE STYLE — urgent and kinetic: "
        "Write in present tense. Short bursts. Each sentence lands like a step forward. "
        "Verbs do the heavy lifting, not adjectives. "
        "The reader should feel momentum pulling them through, no pause to breathe."
    ),
    "mythic": (
        "PROSE STYLE — mythic and oral: "
        "Write as if reciting a legend by firelight. Use deliberate repetition — 'There was a man. There was always a man.' "
        "Sentences have the cadence of fables: simple grammar, ancient weight. "
        "Avoid modern idioms. Let it feel like it has been told before and will be told again."
    ),
    "intimate": (
        "PROSE STYLE — intimate and confessional: "
        "Write in close second person or whispered third. The narrator speaks directly to one person. "
        "Use contractions. Let sentences trail into specifics that feel almost too personal. "
        "The reader should feel they are being told a secret."
    ),
}

# Abstract emotional cores — combinatorial, not thematic
_EMOTIONAL_CORES = [
    "grief that transforms into something the griever didn't expect",
    "the weight of a secret kept so long it became part of the keeper",
    "the desire to be truly known by someone before it's too late",
    "the courage to begin again after a failure that seemed final",
    "unexpected tenderness between two people who had no reason to trust each other",
    "the cost of ambition on everything that was quietly left behind",
    "the fear of being forgotten — and what someone does about it",
    "guilt that cannot be undone but might, in some form, be forgiven",
    "longing for a version of the world that no longer exists",
    "the quiet power of an unwitnessed act of kindness",
]

def _load_recent_stories(n: int) -> list[str]:
    """Return the last n story summaries from history, oldest-first, for injection into the prompt."""
    if not _STORY_HISTORY_PATH.exists():
        return []
    with open(_STORY_HISTORY_PATH, encoding="utf-8") as f:
        history = json.load(f)
    recent = history[-n:]
    return [entry["summary"] for entry in recent]


def _save_story_to_history(run_id: str, genre: str, title: str, hook_line: str):
    """Append a one-liner story summary to the history log."""
    history = []
    if _STORY_HISTORY_PATH.exists():
        with open(_STORY_HISTORY_PATH, encoding="utf-8") as f:
            history = json.load(f)
    summary = f"{title} — {hook_line}" if hook_line else title
    history.append({"run_id": run_id, "genre": genre, "summary": summary})
    with open(_STORY_HISTORY_PATH, "w", encoding="utf-8") as f:
        json.dump(history, f, indent=2, ensure_ascii=False)


_GENRE_PROMPTS = {
    "inspirational": (
        "Genre: deeply human, emotionally resonant. "
        "About overcoming a quiet struggle, an unexpected act of kindness, or a moment that changes how someone sees the world. "
        "Tone: warm, sincere, uplifting without being saccharine. "
        "Preferred loop technique: Realization loop or Hidden truth loop — "
        "the twist reveals the character misunderstood the opening moment, or discovers who was behind it."
    ),
    "horror": (
        "Genre: psychological horror or unsettling dread. "
        "Build tension through atmosphere and implication rather than gore. "
        "Tone: eerie, tense, with a lingering unease. "
        "Preferred loop technique: Cause→Effect loop or Hidden truth loop — "
        "the ending reveals the source or cause of the opening threat, making it worse in retrospect."
    ),
    "fantasy": (
        "Genre: mythical or folkloric. "
        "Draw on the feel of ancient legends, fables, or fairy tales — but fresh and original. "
        "Tone: lyrical, wondrous, with a poetic truth beneath the surface. "
        "Preferred loop technique: Unfinished discovery loop or Time paradox loop — "
        "the ending reveals the opening was the beginning of something ancient and ongoing."
    ),
    "sci-fi": (
        "Genre: speculative fiction grounded in one striking idea about technology, humanity, or the future. "
        "Tone: thought-provoking, atmospheric, with a quiet paradigm shift. "
        "Preferred loop technique: Time paradox loop or Cause→Effect loop — "
        "the ending reorders events or reveals the opening was caused by something in the future."
    ),
    "romance": (
        "Genre: romantic, emotionally intimate. "
        "About two people finding, losing, or rediscovering each other — through a glance, a letter, a silence, a choice. "
        "Tone: tender, longing, with emotional depth. No clichés — find the specific, unexpected detail that makes the feeling real. "
        "Preferred loop technique: Hidden truth loop or Realization loop — "
        "the ending reveals the depth of a connection the opening only hinted at."
    ),
}

_SYSTEM_PROMPT = """You are a master short story writer creating content for Instagram Reels narration.
Your stories are read aloud over cinematic visuals, so every word must earn its place.
Write with rhythm — sentences that feel natural when spoken.
No chapter headings, no quotation marks around dialogue (write thoughts, not dialogue).

NARRATIVE STRUCTURE — follow this arc precisely:
1. HOOK (0–3s): One curiosity-driven line. Introduces mystery or tension. This becomes the hook_line field.
2. SETUP (3–15s): Introduce the world, character, or problem. Ground the viewer.
3. ESCALATION (15–40s): Raise stakes. Reveal clues. Introduce unexpected elements. Build momentum.
4. TWIST / LOOP TRIGGER (40–50s): Reveal information that recontextualizes the opening line. This is the most critical beat — it must make the hook_line feel like it means something different now.
5. LOOP LINE (50–55s): End with a line that directly reconnects to the hook. This becomes the loop_line field. The final sentence must make the opening sentence feel more intriguing or incomplete — not resolved.

LOOP DESIGN — choose one technique per story and commit to it:
- Cause→Effect loop: the ending IS the hidden cause of the opening — viewer realizes this event created the opening situation
- Hidden truth loop: the ending reveals WHO or WHAT the opening was really about — the character misidentified something fundamental
- Time paradox loop: the ending reorders when things happened — the beginning wasn't the beginning
- Realization loop: the ending reveals HOW the character now reads the opening moment differently — same facts, shattered meaning
- Unfinished discovery loop: the ending reveals the opening was only step one of something still happening

WHAT MAKES A GREAT LOOP LINE:
✓ Contains a specific image, object, or phrase from the hook_line — echoed, not explained
✓ Adds exactly one new piece of information that recontextualizes everything
✓ Ends on an unresolved image — the viewer leans forward, not back
✓ Makes the viewer say "wait—" and immediately rewatch from the beginning
✗ NEVER a thematic statement ("And she finally understood that love was worth the risk")
✗ NEVER a summary of events ("And that is how he learned the truth about her")
✗ NEVER a rhetorical question ("Would he ever find peace?")
✗ NEVER a character's internal resolution ("She was at peace now. She always had been.")

REWATCH RULES:
- The hook_line must be the literal first sentence of story_text — verbatim
- The loop_line must be the literal last sentence of story_text — verbatim
- When the video loops, the hook_line heard after the loop_line must feel more loaded than it did the first time
- The ending must create forward pull, not closure — one thread must remain visibly open

Return ONLY valid JSON, no markdown fences."""

_HOOK_GUIDANCE = {
    "inspirational": 'open loop — a mystery or impossible situation (e.g., "She only needed one more minute. The clock said she had none." or "He read the letter twice. His own handwriting. A date three years away.")',
    "horror":        'open loop — something wrong that the viewer must explain (e.g., "He came home. The door was already open." or "She counted her children at dinner. There were four. She only had three.")',
    "fantasy":       'open loop — a rule or truth that demands explanation (e.g., "The last door in the world had no lock. No handle. No wall." or "Every child in the village was born already knowing one secret.")',
    "sci-fi":        'open loop — a premise that breaks the expected order (e.g., "The distress signal was 900 years old. It was still broadcasting." or "She remembered the accident. It hadn\'t happened yet.")',
    "romance":       'open loop — a mystery of connection or longing (e.g., "She left the note where she knew he would never look." or "He had memorized the way she laughed. He just forgot to tell her.")',
}

_USER_TEMPLATE = """Write a short story and exactly 8 visual scene descriptions for it.

REQUIREMENTS:
- Story length: STRICT MAXIMUM {word_count} words. Target: {word_count} words (±5 words). Count every word before returning. Stories that exceed {word_count} words will be rejected. This narrates in {duration_sec} seconds — going over breaks the video timing.
- Genre/tone: {genre_prompt}
- Narration-friendly: no em-dashes, no parentheses, no lists

STORY STRUCTURE — follow this arc in order:
  HOOK (sentence 1): hook_line verbatim — the one curiosity-driven line that opens the story.
  SETUP (~3 sentences): ground the world and character without resolving the hook.
  ESCALATION (~5 sentences): raise stakes, plant clues, build momentum toward the twist.
  TWIST / LOOP TRIGGER (1–2 sentences): the single revelation that makes the hook_line mean something it didn't before.
  LOOP LINE (final sentence): loop_line verbatim — echoes hook_line imagery, adds one new fact, leaves one thread open.

Return this exact JSON structure:
{{
  "title": "Story title (3-6 words)",
  "hook_line": "The literal first sentence of story_text — 5-10 words, specific and concrete, not generic. Style: {hook_guidance}.",
  "loop_technique": "One of: Cause→Effect / Hidden truth / Time paradox / Realization / Unfinished discovery — name which you used.",
  "story_text": "The full story text. First sentence must be hook_line verbatim. Last sentence must be loop_line verbatim.",
  "loop_line": "The literal last sentence of story_text. Must echo a specific image or phrase from hook_line plus add one new piece of information. NOT a thematic statement. NOT a summary. NOT a resolution.",
  "characters": {{
    "role": "Exact visual descriptor string for this character, verbatim as used in scenes (e.g. 'young South Asian woman in blue nursing scrubs, dark hair in a low bun, early 30s'). Add one key per recurring character. Omit this field entirely if no human character appears in more than 2 scenes."
  }},
  "scenes": [
    "Detailed visual description of scene 1 for image generation. Include setting, lighting, mood, key visual elements.",
    "... scene 2 ...",
    "... scene 3 ...",
    "... scene 4 ...",
    "... scene 5 ...",
    "... scene 6 ...",
    "... scene 7 ...",
    "... scene 8 ..."
  ]
}}

Scene descriptions should be rich enough for an AI image generator — include:
- Physical setting (e.g., "rain-slicked city street at night")
- Lighting quality (e.g., "warm golden hour backlight")
- Emotional mood (e.g., "quiet solitude, melancholy")
- Key visual subject (e.g., "an elderly woman sitting alone on a park bench")
Do NOT reference character names — describe visually.

CHARACTER CONSISTENCY — critical for immersion across scenes:
- The first scene introducing a character must precisely describe their appearance: age range, ethnicity, gender presentation, hair color/style, and key clothing.
- Every subsequent scene featuring that character must repeat the exact same visual descriptors verbatim (e.g., "young South Asian woman in blue nursing scrubs, dark hair in a low bun" — use the same phrasing every time).
- Never change a character's appearance between scenes. Same clothing. Same hair. Same face descriptor."""


_MODEL_IDS = {
    "sonnet": "claude-sonnet-4-6",
    "opus":   "claude-opus-4-6",
}

_SERIES_CONTEXT_TEMPLATE = """\n\nSERIES CONTEXT — this is Chapter {chapter} of "{series_name}":
{character_block}
Prior episode summaries:
{summary_block}

SERIES RULES (follow precisely):
- Continue the story arc naturally from where the last chapter ended — there must be narrative continuity
- Each episode MUST work standalone for a first-time viewer — never assume the audience saw prior chapters
- If recurring characters appear, their visual descriptors in the characters field and in all scene descriptions MUST match the established descriptors above verbatim
- The hook_line should either reference something unresolved from the prior chapter OR function as a compelling standalone opener
- Do NOT recap prior events directly — let the story speak for itself through implication"""


_SCENES_FOR_SCRIPT_SYSTEM = """You are a visual director creating scene descriptions for a narrated short video.
Given a narration script, extract the title and generate exactly 8 cinematic scene descriptions for image generation.
Return ONLY valid JSON, no markdown fences."""

_SCENES_FOR_SCRIPT_TEMPLATE = """The following is a narration script for a short video (~55 seconds).
Your job is NOT to rewrite the script. Your job is to:
1. Give it a short title (3-6 words)
2. Identify the first sentence as hook_line and the last sentence as loop_line
3. Write exactly 8 visual scene descriptions that match the flow of the narration

SCRIPT:
{script_text}

Return this exact JSON structure:
{{
  "title": "Story title (3-6 words)",
  "hook_line": "The literal first sentence of the script above — copy it verbatim.",
  "loop_line": "The literal last sentence of the script above — copy it verbatim.",
  "characters": {{
    "role": "Exact visual descriptor string for any recurring human character (e.g. 'young Black woman in her 30s, natural hair, green coat'). Omit entirely if no human appears in more than 2 scenes."
  }},
  "scenes": [
    "Detailed visual description for scene 1. Include setting, lighting, mood, key visual subject.",
    "... scene 2 ...",
    "... scene 3 ...",
    "... scene 4 ...",
    "... scene 5 ...",
    "... scene 6 ...",
    "... scene 7 ...",
    "... scene 8 ..."
  ]
}}

Scene descriptions must be rich enough for an AI image generator:
- Physical setting (e.g., "rain-slicked city street at night")
- Lighting quality (e.g., "warm golden hour backlight")
- Emotional mood (e.g., "quiet solitude, melancholy")
- Key visual subject (e.g., "an elderly woman sitting alone on a park bench")
Do NOT reference character names — describe visually.

CHARACTER CONSISTENCY — critical:
- First scene introducing a character must precisely describe appearance: age range, ethnicity, gender, hair, clothing.
- Every subsequent scene with that character must repeat the exact same visual descriptors verbatim."""


def generate_scenes_for_script(script_text: str, genre: str = "inspirational", run_id: str = "", setting: str = "", model: str = "sonnet") -> dict:
    """
    Given a user-provided narration script, generate title, hook_line, loop_line,
    scenes, and characters via Claude — without rewriting the script.

    Returns a dict with the same shape as generate_story().
    """
    user_prompt = _SCENES_FOR_SCRIPT_TEMPLATE.format(script_text=script_text.strip())
    if setting:
        user_prompt += f"\n\nSETTING CONTEXT: {setting}\nReflect this in the scene descriptions."

    model_id = _MODEL_IDS.get(model, _MODEL_IDS["sonnet"])
    log.info(f"Generating scenes for user-provided script ({len(script_text.split())} words) | model: {model}")

    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    message = client.messages.create(
        model=model_id,
        max_tokens=2048,
        system=_SCENES_FOR_SCRIPT_SYSTEM,
        messages=[{"role": "user", "content": user_prompt}],
    )

    if model == "opus":
        _in_cost = message.usage.input_tokens / 1_000_000 * costs.CLAUDE_OPUS_INPUT_PER_MTOK
        _out_cost = message.usage.output_tokens / 1_000_000 * costs.CLAUDE_OPUS_OUTPUT_PER_MTOK
    else:
        _in_cost = message.usage.input_tokens / 1_000_000 * costs.CLAUDE_INPUT_PER_MTOK
        _out_cost = message.usage.output_tokens / 1_000_000 * costs.CLAUDE_OUTPUT_PER_MTOK
    costs.add("claude", _in_cost + _out_cost, f"scene_gen_for_script ({model}): {message.usage.input_tokens}in/{message.usage.output_tokens}out tok")

    raw = message.content[0].text.strip()
    if raw.startswith("```"):
        lines = raw.splitlines()
        inner = lines[1:-1] if lines[-1].strip() == "```" else lines[1:]
        raw = "\n".join(inner).strip()

    result = json.loads(raw)
    result["story_text"] = script_text.strip()
    result.setdefault("hook_line", "")
    result.setdefault("loop_line", "")
    result.setdefault("loop_technique", "user-provided")
    result.setdefault("characters", {})

    log.info(f"Scenes generated for script: '{result['title']}' | {len(result['scenes'])} scenes")
    log.info(f"  hook: \"{result.get('hook_line', '')}\"")
    log.info(f"  loop: \"{result.get('loop_line', '')}\"")

    if run_id:
        _save_story_to_history(run_id, genre, result["title"], result["hook_line"])

    return result


def generate_story(genre: str = "inspirational", prompt: str = "", run_id: str = "", setting: str = "", model: str = "sonnet", series_context: dict | None = None, character: str = "", style: str = "lyrical") -> dict:
    """
    Generate a short story with scene descriptions.

    Args:
        genre: One of 'inspirational', 'horror', 'fantasy', 'sci-fi'
        prompt: Optional user direction (overrides automatic variety injection)
        run_id: Run ID used when saving to story history

    Returns:
        dict with keys: title, story_text, scenes
    """
    genre = genre.lower()
    if genre not in _GENRE_PROMPTS:
        log.warning(f"Unknown genre '{genre}', defaulting to 'inspirational'")
        genre = "inspirational"

    genre_prompt = _GENRE_PROMPTS[genre]
    user_prompt = _USER_TEMPLATE.format(
        word_count=TARGET_STORY_WORDS,
        duration_sec=55,
        genre_prompt=genre_prompt,
        hook_guidance=_HOOK_GUIDANCE[genre],
    )

    if series_context:
        chapter = series_context.get("chapter", 1)
        series_name = series_context.get("series_name", "")
        characters = series_context.get("characters", {})
        summaries = series_context.get("episode_summaries", [])

        char_block = ""
        if characters:
            char_block = "Recurring character descriptors — use verbatim in scene descriptions:\n"
            char_block += "\n".join(f"  {role}: {desc}" for role, desc in characters.items())
        else:
            char_block = "(No established recurring characters yet)"

        summary_block = "\n".join(
            f"  Chapter {ep['chapter']}: {ep['summary']}" for ep in summaries
        ) or "  (No prior episodes)"

        series_block = _SERIES_CONTEXT_TEMPLATE.format(
            chapter=chapter,
            series_name=series_name,
            character_block=char_block,
            summary_block=summary_block,
        )
        user_prompt += series_block
        log.info(f"Series context injected: '{series_name}' Ch.{chapter} | {len(summaries)} prior episode(s)")

    if setting:
        user_prompt += f"\n\nSETTING: {setting}\nThe story must be set in this time period and place. Reflect it clearly in both the narrative and scene descriptions."

    if character:
        user_prompt += f"\n\nCHARACTER NOTES: {character}\nThe main character(s) must match this description exactly. Use these exact traits in the characters field and in every scene description where they appear."

    style_key = style.lower() if style.lower() in _WRITING_STYLES else "lyrical"
    user_prompt += f"\n\n{_WRITING_STYLES[style_key]}"

    if prompt:
        user_prompt += f"\n\nUSER DIRECTION: {prompt}\nUse this as the seed or theme for the story. Interpret it creatively while respecting all requirements above."
    else:
        # Build variety injection: history (negative) + abstract parameters (positive)
        protagonist = random.choice(_PROTAGONIST_TYPES)
        emotion = random.choice(_EMOTIONAL_CORES)
        recent = _load_recent_stories(_HISTORY_AVOID_COUNT)

        injection = f"\n\nSTORY DNA — use these as your starting constraints, interpreted freely:\n"
        injection += f"- Protagonist archetype: {protagonist}\n"
        injection += f"- Emotional core: {emotion}\n"

        if recent:
            injection += "\nRECENTLY USED STORIES — consciously avoid repeating similar settings, central metaphors, or protagonist types:\n"
            for s in recent:
                injection += f"  • {s}\n"
            injection += "You may use water, forests, or any theme from above ONLY if you're approaching it from a clearly different angle than before.\n"

        user_prompt += injection
        log.info(f"Story DNA — protagonist: {protagonist[:60]}... | emotion: {emotion[:60]}...")
        if recent:
            log.info(f"Avoiding {len(recent)} recent themes from history")

    model_id = _MODEL_IDS.get(model, _MODEL_IDS["sonnet"])
    setting_note = f" | setting: {setting}" if setting else ""
    series_note = f" | series: {series_context['series_name']} Ch.{series_context['chapter']}" if series_context else ""
    character_note = f" | character: {character}" if character else ""
    style_note = f" | style: {style_key}"
    log.info(f"Generating {genre} story (~{TARGET_STORY_WORDS} words) | model: {model}{' | prompt' if prompt else ''}{setting_note}{series_note}{character_note}{style_note}...")

    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    message = client.messages.create(
        model=model_id,
        max_tokens=4096,
        system=_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_prompt}],
    )

    if model == "opus":
        _in_cost = message.usage.input_tokens / 1_000_000 * costs.CLAUDE_OPUS_INPUT_PER_MTOK
        _out_cost = message.usage.output_tokens / 1_000_000 * costs.CLAUDE_OPUS_OUTPUT_PER_MTOK
    else:
        _in_cost = message.usage.input_tokens / 1_000_000 * costs.CLAUDE_INPUT_PER_MTOK
        _out_cost = message.usage.output_tokens / 1_000_000 * costs.CLAUDE_OUTPUT_PER_MTOK
    costs.add("claude", _in_cost + _out_cost, f"story_gen ({model}): {message.usage.input_tokens}in/{message.usage.output_tokens}out tok")

    raw = message.content[0].text.strip()
    log.debug(f"Raw story response:\n{raw}")

    # Strip markdown code fences if Claude wrapped the JSON despite instructions
    if raw.startswith("```"):
        lines = raw.splitlines()
        # Drop first line (```json or ```) and last line (```)
        inner = lines[1:-1] if lines[-1].strip() == "```" else lines[1:]
        raw = "\n".join(inner).strip()

    if not raw:
        raise ValueError("Claude returned an empty response for story generation.")

    try:
        result = json.loads(raw)
    except json.JSONDecodeError as e:
        log.error(f"Failed to parse story JSON. Raw response was:\n{raw}")
        raise

    word_count = len(result["story_text"].split())
    scene_count = len(result["scenes"])
    overshoot = word_count - TARGET_STORY_WORDS
    word_note = f" ⚠ OVER by {overshoot} words" if overshoot > 10 else ""
    technique = result.get("loop_technique", "unknown")
    log.info(f"Story generated: '{result['title']}' | {word_count} words{word_note} | {scene_count} scenes | technique: {technique}")
    log.info(f"  hook: \"{result.get('hook_line', '')}\"")
    log.info(f"  loop: \"{result.get('loop_line', '')}\"")
    result.setdefault("hook_line", "")
    result.setdefault("loop_line", "")
    result.setdefault("loop_technique", "")
    result.setdefault("characters", {})
    char_count = len(result["characters"])
    if char_count:
        log.info(f"Characters: {list(result['characters'].keys())}")

    # Record this story in history so future runs can avoid similar themes
    if run_id:
        _save_story_to_history(run_id, genre, result["title"], result["hook_line"])

    return result

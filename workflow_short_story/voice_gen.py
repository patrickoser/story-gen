"""
voice_gen.py — Generates TTS narration via ElevenLabs or OpenAI TTS.

Usage controlled by --tts flag in main.py:
  --tts elevenlabs   (default) — best quality, ~$0.13-0.21 per story; returns SRT captions
  --tts openai       (budget)  — very good quality, ~$0.01 per story; no SRT

Returns (mp3_path, duration_seconds, srt_path_or_None).
"""
import base64
import subprocess
from math import ceil
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shared.config import (
    ELEVENLABS_API_KEY, ELEVENLABS_VOICE_ID,
    OPENAI_API_KEY, AUDIO_DIR,
)
from shared.logger import get_logger
from shared import costs

log = get_logger("voice_gen")

# --- ElevenLabs voice settings per genre ---
_EL_VOICE_SETTINGS = {
    "inspirational": {"stability": 0.55, "similarity_boost": 0.80, "style": 0.25, "use_speaker_boost": True},
    "horror":        {"stability": 0.70, "similarity_boost": 0.75, "style": 0.10, "use_speaker_boost": False},
    "fantasy":       {"stability": 0.50, "similarity_boost": 0.75, "style": 0.30, "use_speaker_boost": True},
    "sci-fi":        {"stability": 0.65, "similarity_boost": 0.80, "style": 0.15, "use_speaker_boost": True},
}

# --- OpenAI voice selection per genre ---
_OPENAI_VOICES = {
    "inspirational": "nova",    # warm, friendly
    "horror":        "onyx",    # deep, serious
    "fantasy":       "fable",   # expressive, storytelling
    "sci-fi":        "echo",    # neutral, clean
}

# Words per caption line (controls subtitle grouping)
_WORDS_PER_LINE = 5


def _get_audio_duration(mp3_path: Path) -> float:
    """Use ffprobe to get the duration of an audio file in seconds."""
    result = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(mp3_path),
        ],
        capture_output=True,
        text=True,
    )
    return float(result.stdout.strip())


def _srt_timestamp(seconds: float) -> str:
    """Convert seconds to SRT timestamp format HH:MM:SS,mmm."""
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds % 1) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _alignment_to_srt(alignment, srt_path: Path) -> Path:
    """
    Convert ElevenLabs character-level alignment data to an SRT subtitle file.

    Groups characters into words, then words into caption lines of ~_WORDS_PER_LINE words.
    """
    chars = alignment.characters
    starts = alignment.character_start_times_seconds
    ends = alignment.character_end_times_seconds

    # Build word list with timing
    words = []
    current_word = ""
    word_start = None
    word_end = None

    for ch, s, e in zip(chars, starts, ends):
        if ch == " " or ch == "\n":
            if current_word:
                words.append((current_word, word_start, word_end))
                current_word = ""
                word_start = None
        else:
            if word_start is None:
                word_start = s
            current_word += ch
            word_end = e

    if current_word:
        words.append((current_word, word_start, word_end))

    # Group words into caption chunks
    chunks = []
    for i in range(0, len(words), _WORDS_PER_LINE):
        group = words[i:i + _WORDS_PER_LINE]
        text = " ".join(w[0] for w in group)
        t_start = group[0][1]
        t_end = group[-1][2]
        chunks.append((text, t_start, t_end))

    # Write SRT
    lines = []
    for idx, (text, t_start, t_end) in enumerate(chunks, start=1):
        lines.append(str(idx))
        lines.append(f"{_srt_timestamp(t_start)} --> {_srt_timestamp(t_end)}")
        lines.append(text)
        lines.append("")

    srt_path.write_text("\n".join(lines), encoding="utf-8")
    log.info(f"Captions saved: {srt_path.name} ({len(chunks)} lines)")
    return srt_path


def _generate_elevenlabs(story_text: str, genre: str, output_path: Path) -> Path | None:
    """Generate audio via ElevenLabs with timestamps. Returns SRT path."""
    if not ELEVENLABS_API_KEY or not ELEVENLABS_VOICE_ID:
        raise EnvironmentError(
            "ELEVENLABS_API_KEY and ELEVENLABS_VOICE_ID must be set in .env to use --tts elevenlabs."
        )

    from elevenlabs.client import ElevenLabs
    from elevenlabs import VoiceSettings

    voice_settings = _EL_VOICE_SETTINGS.get(genre, _EL_VOICE_SETTINGS["inspirational"])
    log.info(f"Generating narration with ElevenLabs (voice: {ELEVENLABS_VOICE_ID}, genre: {genre})...")

    client = ElevenLabs(api_key=ELEVENLABS_API_KEY)
    response = client.text_to_speech.convert_with_timestamps(
        voice_id=ELEVENLABS_VOICE_ID,
        text=story_text,
        model_id="eleven_multilingual_v2",
        voice_settings=VoiceSettings(**voice_settings),
        output_format="mp3_44100_128",
    )

    # Decode base64 audio and write MP3
    audio_bytes = base64.b64decode(response.audio_base_64)
    output_path.write_bytes(audio_bytes)
    costs.add("elevenlabs", len(story_text) * costs.EL_PER_CHAR, f"{len(story_text)} chars")

    # Generate SRT from alignment data
    srt_path = output_path.with_suffix(".srt")
    try:
        _alignment_to_srt(response.alignment, srt_path)
        return srt_path
    except Exception as e:
        log.warning(f"Could not generate SRT from ElevenLabs alignment: {e}")
        return None


def _generate_openai(story_text: str, genre: str, output_path: Path) -> None:
    """Generate audio via OpenAI TTS (no timestamps available)."""
    if not OPENAI_API_KEY:
        raise EnvironmentError(
            "OPENAI_API_KEY must be set in .env to use --tts openai."
        )

    from openai import OpenAI

    voice = _OPENAI_VOICES.get(genre, "nova")
    log.info(f"Generating narration with OpenAI TTS (voice: {voice}, genre: {genre})...")

    client = OpenAI(api_key=OPENAI_API_KEY)
    response = client.audio.speech.create(
        model="tts-1-hd",
        voice=voice,
        input=story_text,
        response_format="mp3",
    )

    with open(output_path, "wb") as f:
        f.write(response.content)
    costs.add("elevenlabs", len(story_text) * costs.OPENAI_TTS_HD_PER_CHAR, f"{len(story_text)} chars (tts-1-hd)")


def generate_narration(
    story_text: str,
    genre: str,
    run_id: str,
    provider: str = "elevenlabs",
) -> tuple[Path, float, Path | None]:
    """
    Generate TTS narration for the full story text.

    Args:
        story_text: The complete story text to narrate
        genre: Genre to select appropriate voice/settings
        run_id: Unique run identifier
        provider: 'elevenlabs' or 'openai'

    Returns:
        Tuple of (mp3_path, duration_seconds, srt_path_or_None)
        srt_path is None when provider is 'openai' (no timestamp data available)
    """
    output_path = AUDIO_DIR / f"{run_id}_narration_{provider}.mp3"
    srt_path = None

    if provider == "openai":
        _generate_openai(story_text, genre, output_path)
    else:
        srt_path = _generate_elevenlabs(story_text, genre, output_path)

    duration = _get_audio_duration(output_path)
    log.info(f"Narration saved: {output_path.name} ({duration:.1f}s)")
    return output_path, duration, srt_path

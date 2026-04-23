"""
Centralized configuration loader.
Reads from .env file at the project root and exposes typed settings.
"""
import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env from project root (two levels up from this file)
_root = Path(__file__).resolve().parent.parent
load_dotenv(_root / ".env", override=True)


def _require(key: str) -> str:
    val = os.getenv(key)
    if not val:
        raise EnvironmentError(
            f"Required environment variable '{key}' is not set. "
            f"Copy .env.example to .env and fill it in."
        )
    return val


def _get(key: str, default: str = "") -> str:
    return os.getenv(key, default)


# --- API Keys ---
ANTHROPIC_API_KEY: str = _require("ANTHROPIC_API_KEY")
FAL_KEY: str = _require("FAL_KEY")
ELEVENLABS_API_KEY: str = _get("ELEVENLABS_API_KEY")   # optional if using --tts openai
ELEVENLABS_VOICE_ID: str = _get("ELEVENLABS_VOICE_ID") # optional if using --tts openai
OPENAI_API_KEY: str = _get("OPENAI_API_KEY")           # optional if using --tts elevenlabs
RUNWAYML_API_SECRET: str = _get("RUNWAYML_API_SECRET") # optional — only needed for ai-video mode

# --- Discord ---
DISCORD_BOT_TOKEN: str = _require("DISCORD_BOT_TOKEN")
DISCORD_REVIEW_CHANNEL_ID: int = int(_require("DISCORD_REVIEW_CHANNEL_ID"))

# --- Instagram / Meta ---
INSTAGRAM_ACCOUNT_ID: str = _get("INSTAGRAM_ACCOUNT_ID")
META_ACCESS_TOKEN: str = _get("META_ACCESS_TOKEN")

# --- YouTube ---
YOUTUBE_CLIENT_ID: str = _get("YOUTUBE_CLIENT_ID")
YOUTUBE_CLIENT_SECRET: str = _get("YOUTUBE_CLIENT_SECRET")
YOUTUBE_TOKEN_FILE: str = _get("YOUTUBE_TOKEN_FILE", str(_root / "output" / "youtube_token.json"))

# --- Google Drive ---
GOOGLE_DRIVE_TOKEN_FILE: str = _get("GOOGLE_DRIVE_TOKEN_FILE", str(_root / "output" / "drive_token.json"))
GOOGLE_DRIVE_FOLDER_NAME: str = _get("GOOGLE_DRIVE_FOLDER_NAME", "Social AI Videos")

# --- TikTok ---
TIKTOK_CLIENT_KEY: str = _get("TIKTOK_CLIENT_KEY")
TIKTOK_CLIENT_SECRET: str = _get("TIKTOK_CLIENT_SECRET")
TIKTOK_ACCESS_TOKEN: str = _get("TIKTOK_ACCESS_TOKEN")

# --- Pipeline Defaults ---
DEFAULT_MODE: str = _get("DEFAULT_MODE", "ken-burns")
DEFAULT_GENRE: str = _get("DEFAULT_GENRE", "fantasy")
DEFAULT_TTS: str = _get("DEFAULT_TTS", "elevenlabs")

# --- Output Paths ---
OUTPUT_ROOT: Path = _root / "output"
STORIES_DIR: Path = OUTPUT_ROOT / "stories"
IMAGES_DIR: Path = OUTPUT_ROOT / "images"
AUDIO_DIR: Path = OUTPUT_ROOT / "audio"
FINAL_DIR: Path = OUTPUT_ROOT / "final"
CAPTIONS_DIR: Path = OUTPUT_ROOT / "captions"
SERIES_REGISTRY_FILE: Path = OUTPUT_ROOT / "series_registry.json"

# Ensure output dirs exist at import time
for _d in (STORIES_DIR, IMAGES_DIR, AUDIO_DIR, FINAL_DIR, CAPTIONS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# --- Video / Reel Specs ---
VIDEO_WIDTH: int = 1080
VIDEO_HEIGHT: int = 1920
TARGET_DURATION_SEC: int = 55  # target narration duration; 5s buffer under YouTube's 60s Shorts limit
WORDS_PER_MINUTE: int = 165     # ElevenLabs actual narration pace (recalibrated; ~150 WPM was undershooting)
TARGET_STORY_WORDS: int = int(TARGET_DURATION_SEC / 60 * WORDS_PER_MINUTE)  # ~151 words

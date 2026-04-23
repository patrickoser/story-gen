"""
image_gen.py — Generates scene images using Flux 2 via fal.ai.

Generates all scene images concurrently for speed.
Output: 1080x1920 PNG files (9:16 portrait for Instagram Reels).

Character consistency: recurring characters are anchored via verbatim visual
descriptors prepended to each scene prompt. No IP-Adapter — text anchoring
alone produces reliable, photorealistic consistency on flux/dev.
"""
import asyncio
import os
import urllib.request
from pathlib import Path

_CONCURRENCY = 3   # max simultaneous fal.ai requests
_MAX_RETRIES = 3   # retries per scene on timeout/error

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shared.config import FAL_KEY, IMAGES_DIR, VIDEO_WIDTH, VIDEO_HEIGHT
from shared.logger import get_logger
from shared import costs

log = get_logger("image_gen")

# fal.ai uses an env var for auth
os.environ["FAL_KEY"] = FAL_KEY

import fal_client

_GENRE_STYLE_KEYWORDS = {
    "inspirational": "cinematic, warm natural lighting, photorealistic, emotional, golden hour, documentary style",
    "horror": "dark atmospheric, chiaroscuro lighting, fog, muted desaturated colors, cinematic thriller, ominous",
    "fantasy": "live-action fantasy film, cinematic photography, dramatic lighting, ultra-detailed, atmospheric, practical effects, photorealistic",
    "sci-fi": "futuristic, neon accent lighting, clean minimalist, cinematic sci-fi, photorealistic, atmospheric haze",
    "romance": "cinematic, soft warm lighting, photorealistic, intimate, shallow depth of field, golden hour, emotionally resonant",
}

_NEGATIVE_PROMPT = (
    "illustration, digital painting, anime, cartoon, sketch, drawing, painted, "
    "watercolor, oil painting, 2D, flat design, concept art, Artstation, comic book"
)


def _build_prompt(scene_description: str, genre: str, characters: dict, setting: str = "") -> str:
    style = _GENRE_STYLE_KEYWORDS.get(genre, _GENRE_STYLE_KEYWORDS["inspirational"])
    char_anchor = ""
    if characters:
        descriptors = "; ".join(characters.values())
        char_anchor = f"CHARACTER REFERENCE — maintain exact appearance: {descriptors}. "
    setting_clause = f" Set in {setting}." if setting else ""
    return (
        f"RAW photograph. "
        f"{char_anchor}"
        f"{scene_description}.{setting_clause} "
        f"{style}. "
        f"Vertical 9:16 composition, portrait orientation. "
        f"No text, no watermarks, no borders."
    )


async def _generate_one(
    scene_description: str,
    genre: str,
    characters: dict,
    setting: str,
    output_path: Path,
    semaphore: asyncio.Semaphore,
) -> Path:
    prompt = _build_prompt(scene_description, genre, characters, setting)
    log.debug(f"Generating image: {output_path.name}")

    if output_path.exists():
        log.info(f"Skipping {output_path.name} (already exists)")
        return output_path

    for attempt in range(1, _MAX_RETRIES + 1):
        try:
            async with semaphore:
                result = await fal_client.run_async(
                    "fal-ai/flux/dev",
                    arguments={
                        "prompt": prompt,
                        "negative_prompt": _NEGATIVE_PROMPT,
                        "image_size": {
                            "width": VIDEO_WIDTH,
                            "height": VIDEO_HEIGHT,
                        },
                        "num_inference_steps": 28,
                        "guidance_scale": 5.0,
                        "num_images": 1,
                        "output_format": "png",
                        "enable_safety_checker": True,
                    },
                )
            image_url = result["images"][0]["url"]
            urllib.request.urlretrieve(image_url, output_path)
            costs.add("flux_images", costs.FLUX_DEV_PER_IMAGE, output_path.name)
            log.info(f"Saved: {output_path.name}")
            return output_path
        except Exception as e:
            if attempt < _MAX_RETRIES:
                wait = attempt * 5
                log.warning(f"{output_path.name} attempt {attempt} failed ({e}), retrying in {wait}s...")
                await asyncio.sleep(wait)
            else:
                log.error(f"{output_path.name} failed after {_MAX_RETRIES} attempts: {e}")
                raise


async def _generate_all(
    scenes: list[str],
    genre: str,
    characters: dict,
    setting: str,
    run_dir: Path,
) -> list[Path]:
    semaphore = asyncio.Semaphore(_CONCURRENCY)
    tasks = [
        _generate_one(scene, genre, characters, setting, run_dir / f"scene_{i+1:02d}.png", semaphore)
        for i, scene in enumerate(scenes)
    ]
    return await asyncio.gather(*tasks)


def generate_images(scenes: list[str], genre: str, run_id: str, characters: dict | None = None, setting: str = "") -> list[Path]:
    """
    Generate one image per scene concurrently using fal-ai/flux/dev.

    Character consistency is achieved via text anchoring: each scene prompt
    is prepended with verbatim character descriptors from the story JSON.

    Args:
        scenes: List of visual scene description strings
        genre: Genre for style keywords
        run_id: Unique run identifier (timestamp string)
        characters: Dict of {role: visual_descriptor} from story_gen

    Returns:
        List of Paths to generated PNG files, in scene order
    """
    run_dir = IMAGES_DIR / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    characters = characters or {}
    char_label = list(characters.keys()) or "none"
    setting_label = f", setting: {setting}" if setting else ""
    log.info(f"Generating {len(scenes)} images concurrently (genre: {genre}, characters: {char_label}{setting_label})...")
    paths = asyncio.run(_generate_all(scenes, genre, characters, setting, run_dir))
    log.info(f"All {len(paths)} images generated in {run_dir}")
    return list(paths)

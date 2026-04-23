"""
kling_gen.py — AI video mode using Kling v1.6 via fal.ai.

Animates each scene image into a 5-second video clip using Kling image-to-video,
then concatenates with narration audio into the final Reel.

Cheaper than RunwayML (~$0.14/clip vs ~$0.50) and uses the same fal-client
already set up for image generation — no new API key needed.
"""
import subprocess
import sys
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shared.config import FAL_KEY, FINAL_DIR
from shared.logger import get_logger
from shared import costs

import os
os.environ["FAL_KEY"] = FAL_KEY

import fal_client

log = get_logger("kling_gen")

_CONCURRENCY = 2    # Kling is slower per job; keep concurrency lower
_CLIP_DURATION_DEFAULT = "5"   # all clips except the last
_CLIP_DURATION_LAST = "10"     # last clip lingers — fills the gap to match audio length


def _animate_scene(image_path: Path, scene_description: str, clip_index: int, is_last: bool = False) -> tuple[int, str]:
    """Upload image to fal storage, submit to Kling, return (index, video_url)."""
    motion_prompt = scene_description[:200] + " — slow cinematic camera movement"
    duration = _CLIP_DURATION_LAST if is_last else _CLIP_DURATION_DEFAULT

    log.debug(f"Uploading scene {clip_index + 1} image to fal storage...")
    image_url = fal_client.upload_file(str(image_path))

    log.info(f"Submitting scene {clip_index + 1} to Kling ({duration}s)...")
    result = fal_client.run(
        "fal-ai/kling-video/v1.6/standard/image-to-video",
        arguments={
            "image_url": image_url,
            "prompt": motion_prompt,
            "duration": duration,
            "negative_prompt": "blur, distort, low quality, shaky camera, fast movement",
            "cfg_scale": 0.5,
        },
    )

    video_url = result["video"]["url"]
    clip_cost = costs.KLING_PER_CLIP_10S if is_last else costs.KLING_PER_CLIP_5S
    costs.add("kling", clip_cost, f"scene {clip_index + 1} ({duration}s)")
    log.info(f"Scene {clip_index + 1} ready: {video_url[:60]}...")
    return clip_index, video_url


def _generate_all_clips(image_paths: list[Path], scenes: list[str]) -> list[str]:
    """Submit all scenes to Kling concurrently using a thread pool.

    Last clip uses 10s duration so the final scene lingers, filling the gap
    to match audio length without stream_loop replaying scene 1.
    """
    last_idx = len(image_paths) - 1
    video_urls = [None] * len(image_paths)
    with ThreadPoolExecutor(max_workers=_CONCURRENCY) as executor:
        futures = {
            executor.submit(_animate_scene, img, scene, i, i == last_idx): i
            for i, (img, scene) in enumerate(zip(image_paths, scenes))
        }
        for future in as_completed(futures):
            idx, url = future.result()
            video_urls[idx] = url
    return video_urls


def _download_clip(url: str, out_path: Path) -> Path:
    """Download a video clip from a URL."""
    urllib.request.urlretrieve(url, out_path)
    return out_path


def _concat_clips(clip_paths: list[Path], out_path: Path) -> Path:
    """Simple FFmpeg concat (no crossfade — Kling clips already have motion)."""
    list_file = out_path.parent / "concat_list.txt"
    with open(list_file, "w") as f:
        for p in clip_paths:
            f.write(f"file '{p.as_posix()}'\n")

    cmd = [
        "ffmpeg", "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", str(list_file),
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-preset", "fast",
        "-crf", "18",
        str(out_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg concat failed:\n{result.stderr}")
    return out_path


def _add_audio(video_path: Path, audio_path: Path, out_path: Path) -> Path:
    """Mix narration audio into the concatenated video. Video and audio should be close in length."""
    cmd = [
        "ffmpeg", "-y",
        "-i", str(video_path),
        "-i", str(audio_path),
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-preset", "fast",
        "-crf", "18",
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",
        "-map", "0:v:0",
        "-map", "1:a:0",
        str(out_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg audio mix failed:\n{result.stderr}")
    return out_path


def generate_kling_video(
    image_paths: list[Path],
    scenes: list[str],
    audio_path: Path,
    run_id: str,
    audio_duration: float = 0.0,
    genre: str = "inspirational",
) -> Path:
    """
    Generate an AI video using Kling v1.6 via fal.ai (image-to-video per scene).

    Args:
        image_paths: Ordered list of scene image Paths
        scenes: Scene description strings (used as motion prompts)
        audio_path: Path to the narration MP3
        run_id: Unique run identifier
        audio_duration: Narration duration in seconds
        genre: Story genre

    Returns:
        Path to the final assembled MP4
    """
    log.info(f"Submitting {len(image_paths)} scenes to Kling v1.6 via fal.ai...")

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)

        # Animate all scenes concurrently via thread pool
        video_urls = _generate_all_clips(image_paths, scenes)

        # Download all clips
        clip_paths = []
        for i, url in enumerate(video_urls):
            clip_out = tmp / f"clip_{i:02d}.mp4"
            log.debug(f"Downloading clip {i + 1}...")
            _download_clip(url, clip_out)
            clip_paths.append(clip_out)

        # Concatenate clips
        silent_video = tmp / "silent_video.mp4"
        _concat_clips(clip_paths, silent_video)

        # Add narration
        with_audio = tmp / "with_audio.mp4"
        _add_audio(silent_video, audio_path, with_audio)

        import shutil
        final_path = FINAL_DIR / f"{run_id}_kling.mp4"
        shutil.copy2(with_audio, final_path)

    log.info(f"Kling video saved: {final_path.name}")
    return final_path

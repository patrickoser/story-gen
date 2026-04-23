"""
video_gen.py — AI video mode using RunwayML Gen-3.

Takes scene images and animates each into a short video clip,
then concatenates with narration audio into the final Reel.

This mode is slower and more expensive than Ken Burns (~$0.50-2 per video)
but produces actual motion video content.
"""
import subprocess
import time
import tempfile
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shared.config import RUNWAYML_API_SECRET, FINAL_DIR
from shared.logger import get_logger

log = get_logger("video_gen")

_CLIP_DURATION = 5   # seconds per RunwayML clip (5 or 10)
_POLL_INTERVAL = 5   # seconds between status checks
_MAX_WAIT = 300      # max seconds to wait per clip

_FONT_BOLD = "C:/Windows/Fonts/impact.ttf"

_CTA_TEXT = {
    "inspirational": "Comment MORE if you want Part 2",
    "horror":        "Comment PART 2 if you dare",
    "fantasy":       "Comment CONTINUE to hear more",
    "sci-fi":        "Comment NEXT for what comes after",
}


def _escape_drawtext(text: str) -> str:
    text = text.replace("\\", "\\\\")
    text = text.replace("'", "\u2019")
    text = text.replace(":", "\\:")
    return text


def _add_cta_overlay(video_path: Path, audio_duration: float, genre: str, out_path: Path) -> Path:
    """Burn CTA text into the last 5 seconds of the video."""
    cta_start = max(0.0, audio_duration - 5.0)
    cta_text = _CTA_TEXT.get(genre, _CTA_TEXT["inspirational"])
    cta_escaped = _escape_drawtext(cta_text)

    font_arg = ""
    if Path(_FONT_BOLD).exists():
        font_arg = f"fontfile='{_FONT_BOLD.replace(':', chr(92) + ':')}': "

    vf = (
        f"drawtext={font_arg}"
        f"text='{cta_escaped}':"
        f"enable='between(t,{cta_start:.3f},{audio_duration:.3f})':"
        f"fontsize=44:fontcolor=white:"
        f"x=(w-text_w)/2:y=h*0.84:"
        f"box=1:boxcolor=black@0.60:boxborderw=12"
    )

    cmd = [
        "ffmpeg", "-y",
        "-i", str(video_path),
        "-vf", vf,
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-preset", "fast",
        "-crf", "18",
        "-c:a", "copy",
        str(out_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg CTA overlay failed:\n{result.stderr}")
    return out_path


def _animate_scene(client, image_path: Path, scene_description: str, clip_index: int) -> str:
    """Submit one image to RunwayML and return the task ID."""
    import base64

    with open(image_path, "rb") as f:
        image_b64 = base64.b64encode(f.read()).decode("utf-8")
    image_data_uri = f"data:image/png;base64,{image_b64}"

    # Craft a motion prompt from the scene description (first 200 chars)
    motion_prompt = scene_description[:200] + " — slow cinematic camera movement"

    task = client.image_to_video.create(
        model="gen3a_turbo",
        prompt_image=image_data_uri,
        prompt_text=motion_prompt,
        duration=_CLIP_DURATION,
        ratio="768:1280",
    )
    log.debug(f"Submitted scene {clip_index+1} to RunwayML, task ID: {task.id}")
    return task.id


def _wait_for_clip(client, task_id: str, clip_index: int) -> str:
    """Poll RunwayML until the task completes and return the output video URL."""
    waited = 0
    while waited < _MAX_WAIT:
        task = client.tasks.retrieve(task_id)
        if task.status == "SUCCEEDED":
            url = task.output[0]
            log.info(f"Scene {clip_index+1} ready: {url[:60]}...")
            return url
        elif task.status in ("FAILED", "CANCELLED"):
            raise RuntimeError(f"RunwayML task {task_id} failed with status: {task.status}")
        log.debug(f"Scene {clip_index+1} status: {task.status} (waited {waited}s)")
        time.sleep(_POLL_INTERVAL)
        waited += _POLL_INTERVAL

    raise TimeoutError(f"RunwayML task {task_id} did not complete within {_MAX_WAIT}s")


def _download_clip(url: str, out_path: Path) -> Path:
    """Download a video clip from a URL."""
    import urllib.request
    urllib.request.urlretrieve(url, out_path)
    return out_path


def _concat_clips(clip_paths: list[Path], out_path: Path) -> Path:
    """Simple FFmpeg concat (no crossfade — RunwayML clips already have motion)."""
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
    """Add narration audio over the concatenated video."""
    cmd = [
        "ffmpeg", "-y",
        "-i", str(video_path),
        "-i", str(audio_path),
        "-c:v", "copy",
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


def generate_ai_video(
    image_paths: list[Path],
    scenes: list[str],
    audio_path: Path,
    run_id: str,
    audio_duration: float = 0.0,
    genre: str = "inspirational",
) -> Path:
    """
    Generate an AI video using RunwayML (image-to-video per scene).

    Args:
        image_paths: Ordered list of scene image Paths
        scenes: Scene description strings (used as motion prompts)
        audio_path: Path to the narration MP3
        run_id: Unique run identifier
        audio_duration: Narration duration in seconds (for CTA timing)
        genre: Used to select CTA text

    Returns:
        Path to the final assembled MP4

    Raises:
        EnvironmentError: If RUNWAYML_API_SECRET is not set
    """
    if not RUNWAYML_API_SECRET:
        raise EnvironmentError(
            "RUNWAYML_API_SECRET is not set in .env. "
            "This key is required for --mode ai-video."
        )

    import runwayml
    client = runwayml.RunwayML(api_key=RUNWAYML_API_SECRET)

    log.info(f"Submitting {len(image_paths)} scenes to RunwayML Gen-3...")

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)

        # Submit all scenes (sequential to avoid rate limits)
        task_ids = []
        for i, (img_path, scene) in enumerate(zip(image_paths, scenes)):
            task_id = _animate_scene(client, img_path, scene, i)
            task_ids.append(task_id)
            time.sleep(2)  # brief pause between submissions

        # Wait for and download all clips
        clip_paths = []
        for i, task_id in enumerate(task_ids):
            url = _wait_for_clip(client, task_id, i)
            clip_out = tmp / f"clip_{i:02d}.mp4"
            _download_clip(url, clip_out)
            clip_paths.append(clip_out)

        # Concatenate clips
        silent_video = tmp / "silent_video.mp4"
        _concat_clips(clip_paths, silent_video)

        # Add narration
        with_audio = tmp / "with_audio.mp4"
        _add_audio(silent_video, audio_path, with_audio)

        # Burn CTA overlay
        final_path = FINAL_DIR / f"{run_id}_ai_video.mp4"
        if audio_duration > 0:
            _add_cta_overlay(with_audio, audio_duration, genre, final_path)
        else:
            import shutil
            shutil.copy2(with_audio, final_path)

    log.info(f"AI video saved: {final_path.name}")
    return final_path

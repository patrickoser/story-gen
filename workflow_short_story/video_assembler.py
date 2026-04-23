"""
video_assembler.py — Ken Burns mode video assembly.

Takes a list of scene images + a narration audio file and produces
a final MP4 video using FFmpeg's zoompan filter for cinematic pan/zoom effects.

Each scene gets equal screen time based on the audio duration.
Scenes alternate between zoom-in and zoom-out for visual variety.
"""
import subprocess
import tempfile
import math
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shared.config import FINAL_DIR, VIDEO_WIDTH, VIDEO_HEIGHT
from shared.logger import get_logger

log = get_logger("video_assembler")

# FFmpeg zoompan settings
_FPS = 25
_ZOOM_RATE = 0.0015      # zoom speed (lower = slower/subtler)
_ZOOM_MAX = 1.35         # max zoom level
_FADE_DUR = 0.4          # crossfade duration in seconds


def _ken_burns_filter(duration_sec: float, scene_index: int) -> str:
    """
    Build an FFmpeg zoompan + scale filter string for one scene.

    Alternates between zoom-in (even index) and zoom-out (odd index).
    Pan drifts slightly for additional motion.
    """
    n_frames = math.ceil((duration_sec + _FADE_DUR) * _FPS)  # must cover full clip incl. crossfade overlap
    zoom_start = 1.0
    zoom_end = _ZOOM_MAX

    if scene_index % 2 == 0:
        # Zoom in — start at 1.0, move to zoom_end
        zoom_expr = f"min(zoom+{_ZOOM_RATE:.4f},{_ZOOM_MAX:.2f})"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"
    else:
        # Zoom out — start at zoom_end, move toward 1.0
        zoom_expr = f"max(zoom-{_ZOOM_RATE:.4f},{zoom_start:.2f})"
        x_expr = "iw/2-(iw/zoom/2)"
        y_expr = "ih/2-(ih/zoom/2)"

    # zoompan produces frames at the original image resolution, then we scale down
    filter_str = (
        f"zoompan=z='{zoom_expr}':x='{x_expr}':y='{y_expr}'"
        f":d={n_frames}:s={VIDEO_WIDTH}x{VIDEO_HEIGHT}:fps={_FPS},"
        f"scale={VIDEO_WIDTH}:{VIDEO_HEIGHT}:force_original_aspect_ratio=decrease,"
        f"pad={VIDEO_WIDTH}:{VIDEO_HEIGHT}:(ow-iw)/2:(oh-ih)/2:black"
    )
    return filter_str


def _build_scene_clip(image_path: Path, duration_sec: float, scene_index: int, out_path: Path) -> Path:
    """Render a single scene image to a video clip with Ken Burns effect."""
    kb_filter = _ken_burns_filter(duration_sec, scene_index)

    cmd = [
        "ffmpeg", "-y",
        "-loop", "1",
        "-i", str(image_path),
        "-vf", kb_filter,
        "-t", str(duration_sec + _FADE_DUR),  # slight extra for crossfade overlap
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-preset", "fast",
        "-crf", "18",
        str(out_path),
    ]

    log.debug(f"Rendering scene {scene_index+1}: {image_path.name}")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg scene render failed:\n{result.stderr}")
    return out_path


def _concatenate_with_crossfade(clip_paths: list[Path], out_path: Path) -> Path:
    """Concatenate clips with crossfade transitions using FFmpeg filter_complex."""
    n = len(clip_paths)

    # Build input args
    inputs = []
    for p in clip_paths:
        inputs += ["-i", str(p)]

    # Build filter_complex for xfade transitions
    filter_parts = []
    current_label = "[0:v]"
    offset = 0.0

    # We need duration of each clip to calculate offsets
    # Use ffprobe to get durations
    durations = []
    for p in clip_paths:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(p)],
            capture_output=True, text=True
        )
        durations.append(float(r.stdout.strip()))

    for i in range(1, n):
        offset += durations[i - 1] - _FADE_DUR
        next_label = f"[v{i}]" if i < n - 1 else "[outv]"
        filter_parts.append(
            f"{current_label}[{i}:v]xfade=transition=fade:duration={_FADE_DUR}:offset={offset:.3f}{next_label}"
        )
        current_label = f"[v{i}]"

    # If only 1 clip, no xfade needed
    if n == 1:
        filter_parts = ["[0:v]copy[outv]"]

    filter_complex = ";".join(filter_parts)

    cmd = [
        "ffmpeg", "-y",
        *inputs,
        "-filter_complex", filter_complex,
        "-map", "[outv]",
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-preset", "fast",
        "-crf", "18",
        str(out_path),
    ]

    log.debug("Concatenating clips with crossfade...")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg concatenation failed:\n{result.stderr}")
    return out_path


def _add_audio(video_path: Path, audio_path: Path, out_path: Path) -> Path:
    """Mix narration audio over the video, trimming/padding to match audio duration."""
    cmd = [
        "ffmpeg", "-y",
        "-i", str(video_path),
        "-i", str(audio_path),
        "-c:v", "copy",
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",   # stop when audio ends
        "-map", "0:v:0",
        "-map", "1:a:0",
        str(out_path),
    ]

    log.debug("Adding narration audio...")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg audio mix failed:\n{result.stderr}")
    return out_path



def assemble_ken_burns(
    image_paths: list[Path],
    audio_path: Path,
    audio_duration: float,
    run_id: str,
    genre: str = "inspirational",
) -> Path:
    """
    Assemble a Ken Burns video from scene images + narration audio.

    Args:
        image_paths: Ordered list of scene image Paths
        audio_path: Path to the narration MP3
        audio_duration: Duration of the narration in seconds
        run_id: Unique run identifier
        genre: Story genre (reserved for future use)

    Returns:
        Path to the final assembled MP4
    """
    n_scenes = len(image_paths)
    scene_duration = audio_duration / n_scenes
    log.info(f"Assembling Ken Burns video: {n_scenes} scenes × {scene_duration:.1f}s each")

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)

        # Step 1: Render each scene to a clip
        clip_paths = []
        for i, img_path in enumerate(image_paths):
            clip_out = tmp / f"clip_{i:02d}.mp4"
            _build_scene_clip(img_path, scene_duration, i, clip_out)
            clip_paths.append(clip_out)

        # Step 2: Concatenate clips with crossfade
        silent_video = tmp / "silent_video.mp4"
        _concatenate_with_crossfade(clip_paths, silent_video)

        # Step 3: Add narration audio
        with_audio = tmp / "with_audio.mp4"
        _add_audio(silent_video, audio_path, with_audio)

        # Step 4: Copy to final output
        import shutil
        final_path = FINAL_DIR / f"{run_id}_ken_burns.mp4"
        shutil.copy2(with_audio, final_path)

    log.info(f"Ken Burns video saved: {final_path.name}")
    return final_path

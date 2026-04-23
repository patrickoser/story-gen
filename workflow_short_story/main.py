"""
main.py — Short Story Reel pipeline orchestrator.

Usage:
    python main.py
    python main.py --mode ken-burns --genre inspirational --tts elevenlabs
    python main.py --mode ai-video --genre horror
    python main.py --platforms youtube tiktok

Workflow:
    1. Generate short story + hook + scene descriptions (Claude)
    2. Generate scene images (Flux 2 via fal.ai)
    3. Generate voice narration (ElevenLabs)
    4. Assemble video with hook/CTA overlays (Ken Burns or RunwayML)
    5. Generate platform captions (Claude → YouTube / TikTok / Instagram)
    6. Send to Discord for review
    7. If approved → publish to YouTube + TikTok; open folder for manual Instagram upload
"""
import argparse
import json
import os
import subprocess
import sys
import traceback
from datetime import datetime, timezone, timedelta
from pathlib import Path

_EST = timezone(timedelta(hours=-5))
_POST_HOURS_EST = (13, 20)  # 1pm and 8pm EST
_SCHEDULE_REGISTRY = Path(__file__).resolve().parent.parent / "output" / "schedule_registry.json"


def _load_registry() -> list[datetime]:
    """Load future claimed slots from registry."""
    if not _SCHEDULE_REGISTRY.exists():
        return []
    with open(_SCHEDULE_REGISTRY) as f:
        entries = json.load(f)
    now_utc = datetime.now(timezone.utc)
    return [datetime.fromisoformat(e) for e in entries if datetime.fromisoformat(e) > now_utc]


def _save_registry(slots: list[datetime]):
    _SCHEDULE_REGISTRY.parent.mkdir(parents=True, exist_ok=True)
    with open(_SCHEDULE_REGISTRY, "w") as f:
        json.dump([s.isoformat() for s in slots], f)


def _next_available_slot() -> datetime:
    """Return the next unclaimed default slot (1pm or 8pm EST), claiming it in the registry."""
    claimed = _load_registry()
    now_est = datetime.now(_EST)
    for day_offset in range(3):
        day = now_est + timedelta(days=day_offset)
        for hour in _POST_HOURS_EST:
            candidate = day.replace(hour=hour, minute=0, second=0, microsecond=0)
            candidate_utc = candidate.astimezone(timezone.utc)
            if candidate > now_est + timedelta(minutes=10) and candidate_utc not in claimed:
                claimed.append(candidate_utc)
                _save_registry(claimed)
                return candidate_utc
    # Fallback: 3 days out
    fallback = (now_est + timedelta(days=3)).replace(hour=_POST_HOURS_EST[0], minute=0, second=0, microsecond=0)
    fallback_utc = fallback.astimezone(timezone.utc)
    claimed.append(fallback_utc)
    _save_registry(claimed)
    return fallback_utc


def _parse_schedule_time(value: str) -> datetime:
    """
    Parse a user-specified EST time into a UTC datetime for today or tomorrow.
    Accepts: "6", "17", "9:30", "22:30"
    """
    if ":" in value:
        hour, minute = int(value.split(":")[0]), int(value.split(":")[1])
    else:
        hour, minute = int(value), 0
    now_est = datetime.now(_EST)
    candidate = now_est.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate <= now_est + timedelta(minutes=10):
        candidate += timedelta(days=1)
    return candidate.astimezone(timezone.utc)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shared.config import (
    DEFAULT_MODE, DEFAULT_GENRE, DEFAULT_TTS,
    STORIES_DIR, CAPTIONS_DIR,
    YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET,
    TIKTOK_ACCESS_TOKEN,
)
from shared.logger import get_logger
from shared import costs
from shared import series as series_mod

from story_gen import generate_story, generate_scenes_for_script
from image_gen import generate_images
from voice_gen import generate_narration
from video_assembler import assemble_ken_burns
from video_gen import generate_ai_video
from kling_gen import generate_kling_video
from caption_gen import generate_captions
from reviewer import send_for_review
from drive_uploader import upload_to_drive
from youtube_publisher import publish_to_youtube, create_series_playlist, add_video_to_playlist
from tiktok_publisher import publish_to_tiktok

log = get_logger("main")

VALID_MODES = ("ken-burns", "ai-video", "kling")
VALID_GENRES = ("inspirational", "horror", "fantasy", "sci-fi", "romance")
VALID_TTS = ("elevenlabs", "openai")
VALID_PLATFORMS = ("youtube", "tiktok")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Social AI Video Gen — Short Story Reel Pipeline"
    )
    parser.add_argument(
        "--mode",
        choices=VALID_MODES,
        default=DEFAULT_MODE,
        help=f"Video assembly mode (default: {DEFAULT_MODE})",
    )
    parser.add_argument(
        "--genre",
        choices=VALID_GENRES,
        default=DEFAULT_GENRE,
        help=f"Story genre (default: {DEFAULT_GENRE})",
    )
    parser.add_argument(
        "--tts",
        choices=VALID_TTS,
        default=DEFAULT_TTS,
        help=f"TTS provider (default: {DEFAULT_TTS})",
    )
    parser.add_argument(
        "--platforms",
        nargs="+",
        choices=VALID_PLATFORMS,
        default=list(VALID_PLATFORMS),
        help="Platforms to publish to after approval (default: all)",
    )
    parser.add_argument(
        "--prompt",
        default="",
        help="Optional story direction or theme (e.g. 'a soldier who comes home to find everything changed')",
    )
    parser.add_argument(
        "--resume",
        default="",
        metavar="RUN_ID",
        help="Resume a failed run by ID (e.g. --resume 20260310_152337). Skips steps already completed.",
    )
    parser.add_argument(
        "--model",
        choices=("sonnet", "opus"),
        default="sonnet",
        help="Claude model for story generation (default: sonnet). Use 'opus' for higher quality (~$0.10 more per run).",
    )
    parser.add_argument(
        "--setting",
        default="",
        help="Optional time period or place setting (e.g. 'medieval', 'modern day', 'Victorian London', 'feudal Japan')",
    )
    parser.add_argument(
        "--character",
        default="",
        metavar="NOTES",
        help="Optional character notes for the main character(s) (e.g. 'Black man in his 50s', 'elderly East Asian woman', 'a married couple in their 40s', 'two brothers, one in his 30s and one a teenager')",
    )
    parser.add_argument(
        "--style",
        default="lyrical",
        choices=["lyrical", "sparse", "urgent", "mythic", "intimate"],
        help="Prose style for story generation. lyrical (default): flowing, sensory. sparse: short declarative, minimal descriptors. urgent: present tense, kinetic. mythic: fable/oral tradition. intimate: confessional, second-person or close third.",
    )
    parser.add_argument(
        "--schedule",
        nargs="?",
        const="auto",
        default=None,
        metavar="HH or HH:MM",
        help=(
            "Schedule publish instead of posting immediately. "
            "Bare --schedule uses the next unclaimed default slot (1pm or 8pm EST), "
            "queuing a second video to the following slot automatically. "
            "Optionally specify an EST time: --schedule 17 (5pm) or --schedule 22:30 (10:30pm)."
        ),
    )
    parser.add_argument(
        "--series",
        default="",
        metavar="SERIES_NAME",
        help="Assign this video to a named series (e.g. --series \"The Lighthouse Keeper\"). Creates the series on first use; auto-increments chapter number.",
    )
    parser.add_argument(
        "--assign-series",
        default="",
        metavar="SERIES_NAME",
        dest="assign_series",
        help="Retroactively assign an existing run to a series. Requires --run-id. Does not re-run the pipeline.",
    )
    parser.add_argument(
        "--run-id",
        default="",
        metavar="RUN_ID",
        dest="run_id",
        help="Run ID to use with --assign-series (e.g. 20260310_152337).",
    )
    parser.add_argument(
        "--chapter",
        type=int,
        default=0,
        help="Override chapter number when using --series or --assign-series (default: auto-incremented).",
    )
    parser.add_argument(
        "--script",
        default="",
        metavar="PATH",
        help="Path to a .txt file containing a pre-written narration script. Skips Claude story generation; Claude only generates title and scene descriptions from the provided text.",
    )
    return parser.parse_args()


def _save_run_data(run_id: str, data: dict):
    """Save run metadata to output/stories/ for auditing."""
    path = STORIES_DIR / f"{run_id}_run.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    log.debug(f"Run data saved: {path.name}")


def _log_costs(run_id: str, run_data: dict):
    """Log cost summary and save to run JSON."""
    summary = costs.summary()
    by_svc = "  ".join(f"{k}: ${v:.4f}" for k, v in summary["by_service"].items())
    log.info(f"=== Estimated run cost: ${summary['total_usd']:.4f} | {by_svc} ===")
    run_data["cost_estimate"] = summary
    _save_run_data(run_id, run_data)
    costs.reset()


def _assign_to_series(series_name: str, run_id: str, chapter_override: int = 0) -> None:
    """
    Retroactively assign an existing run to a series.

    Loads the run JSON, registers it in the series registry, and adds the
    video to the YouTube playlist (creating one if needed).
    """
    run_json = STORIES_DIR / f"{run_id}_run.json"
    if not run_json.exists():
        raise FileNotFoundError(f"No run data found for '{run_id}'. Check output/stories/")
    with open(run_json, encoding="utf-8") as f:
        run_data = json.load(f)

    genre = run_data.get("genre", "inspirational")
    title = run_data.get("title", run_id)
    story_text = run_data.get("story_text", "")
    characters = run_data.get("characters", {})

    existing_series = series_mod.get_series(series_name)
    chapter = chapter_override or series_mod.next_chapter(series_name)

    # Update title in run_data to include series prefix if not already set
    series_title = f"{series_name} | Chapter {chapter}: {title}"

    # Playlist management
    playlist_id = existing_series.get("youtube_playlist_id", "") if existing_series else ""
    yt_video_id = ""
    yt_url = run_data.get("published", {}).get("youtube", "")
    if yt_url and "/shorts/" in yt_url:
        yt_video_id = yt_url.split("/shorts/")[-1].split("?")[0]

    if yt_video_id and YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET:
        try:
            if not playlist_id:
                playlist_id = create_series_playlist(series_name)
                log.info(f"Created YouTube playlist for '{series_name}': {playlist_id}")
            add_video_to_playlist(yt_video_id, playlist_id)
        except Exception as e:
            log.error(f"YouTube playlist operation failed: {e}")

    series_mod.add_episode(
        series_name=series_name,
        genre=genre,
        run_id=run_id,
        chapter=chapter,
        title=series_title,
        story_text=story_text,
        characters=characters,
        youtube_playlist_id=playlist_id,
    )

    # Update run data with series info
    run_data["series_name"] = series_name
    run_data["chapter"] = chapter
    run_data["title"] = series_title
    run_data.setdefault("published", {})
    if playlist_id:
        run_data["published"]["youtube_playlist"] = f"https://www.youtube.com/playlist?list={playlist_id}"

    with open(run_json, "w", encoding="utf-8") as f:
        json.dump(run_data, f, indent=2, ensure_ascii=False)

    log.info(f"Run {run_id} assigned to series '{series_name}' as Chapter {chapter}.")
    if playlist_id:
        log.info(f"YouTube playlist: https://www.youtube.com/playlist?list={playlist_id}")


def run_pipeline(mode: str, genre: str, tts: str, platforms: list[str], prompt: str = "", resume_id: str = "", schedule: str | None = None, setting: str = "", model: str = "sonnet", series_name: str = "", chapter_override: int = 0, character: str = "", script_path: str = "", style: str = "lyrical"):
    # ── Resume: load existing run data ───────────────────────────────────────
    if resume_id:
        run_id = resume_id
        run_json = STORIES_DIR / f"{run_id}_run.json"
        if not run_json.exists():
            raise FileNotFoundError(f"No run data found for ID '{run_id}'. Check output/stories/")
        with open(run_json, encoding="utf-8") as f:
            run_data = json.load(f)
        # Restore pipeline settings from the original run
        mode = run_data.get("mode", mode)
        genre = run_data.get("genre", genre)
        tts = run_data.get("tts", tts)
        platforms = run_data.get("platforms", platforms)
        setting = run_data.get("setting", setting)
        model = run_data.get("model", model)
        series_name = run_data.get("series_name", series_name)
        chapter_override = run_data.get("chapter", chapter_override)
        log.info(
            f"=== Resuming pipeline run {run_id} | mode={mode} | genre={genre} | "
            f"tts={tts} | model={model} | platforms={','.join(platforms)}"
            + (f" | setting={setting}" if setting else "")
            + (f" | series={series_name} Ch.{chapter_override}" if series_name else "") + " ==="
        )
    else:
        run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        run_data = {
            "run_id": run_id, "mode": mode, "genre": genre, "tts": tts,
            "platforms": platforms, "setting": setting, "model": model,
        }
        if series_name:
            run_data["series_name"] = series_name
        log.info(
            f"=== Starting pipeline run {run_id} | mode={mode} | genre={genre} | "
            f"tts={tts} | model={model} | platforms={','.join(platforms)}"
            + (f" | setting={setting}" if setting else "")
            + (f" | series={series_name}" if series_name else "") + " ==="
        )

    # ── Series setup ──────────────────────────────────────────────────────────
    chapter = chapter_override or (series_mod.next_chapter(series_name) if series_name else 0)
    series_context = series_mod.get_series_context(series_name) if series_name else None
    if series_name and not resume_id:
        run_data["chapter"] = chapter
        _save_run_data(run_id, run_data)

    # ── Step 1: Story generation ──────────────────────────────────────────────
    if "story_text" in run_data:
        log.info("[1/7] Story already generated — skipping.")
        story = {
            "title": run_data["title"],
            "hook_line": run_data.get("hook_line", ""),
            "loop_line": run_data.get("loop_line", ""),
            "story_text": run_data["story_text"],
            "scenes": run_data["scenes"],
            "characters": run_data.get("characters", {}),
        }
    elif script_path:
        script_file = Path(script_path)
        if not script_file.exists():
            raise FileNotFoundError(f"Script file not found: {script_path}")
        script_text = script_file.read_text(encoding="utf-8").strip()
        if not script_text:
            raise ValueError(f"Script file is empty: {script_path}")
        log.info(f"[1/7] Using provided script ({len(script_text.split())} words) — generating scenes only...")
        story = generate_scenes_for_script(script_text, genre=genre, run_id=run_id, setting=setting, model=model)
    else:
        log.info("[1/7] Generating story...")
        story = generate_story(genre, prompt=prompt, run_id=run_id, setting=setting, model=model, series_context=series_context, character=character, style=style)

        # Prefix title with series name + chapter when applicable
        raw_title = story["title"]
        display_title = f"{series_name} | Chapter {chapter}: {raw_title}" if series_name else raw_title

        run_data.update({
            "title": display_title,
            "hook_line": story.get("hook_line", ""),
            "loop_line": story.get("loop_line", ""),
            "story_text": story["story_text"],
            "scenes": story["scenes"],
            "characters": story.get("characters", {}),
        })
        story["title"] = display_title
        _save_run_data(run_id, run_data)

    # ── Step 2: Image generation ──────────────────────────────────────────────
    # generate_images skips individual scenes that already exist on disk
    log.info("[2/7] Generating scene images...")
    image_paths = generate_images(story["scenes"], genre, run_id, characters=story.get("characters", {}), setting=setting)
    run_data["image_paths"] = [str(p) for p in image_paths]
    _save_run_data(run_id, run_data)

    # ── Step 3: Voice narration ───────────────────────────────────────────────
    if "audio_path" in run_data and Path(run_data["audio_path"]).exists():
        log.info("[3/7] Narration already generated — skipping.")
        audio_path = Path(run_data["audio_path"])
        audio_duration = run_data["audio_duration_sec"]
        srt_path = Path(run_data["srt_path"]) if run_data.get("srt_path") else None
    else:
        log.info(f"[3/7] Generating voice narration ({tts})...")
        audio_path, audio_duration, srt_path = generate_narration(
            story["story_text"], genre, run_id, provider=tts
        )
        run_data["audio_path"] = str(audio_path)
        run_data["audio_duration_sec"] = audio_duration
        run_data["srt_path"] = str(srt_path) if srt_path else None
        _save_run_data(run_id, run_data)

    # ── Step 4: Video assembly ────────────────────────────────────────────────
    if "video_path" in run_data and Path(run_data["video_path"]).exists():
        log.info("[4/7] Video already assembled — skipping.")
        video_path = Path(run_data["video_path"])
    else:
        if mode == "ken-burns":
            log.info("[4/7] Assembling Ken Burns video...")
            video_path = assemble_ken_burns(
                image_paths, audio_path, audio_duration, run_id,
                genre=genre,
            )
        elif mode == "kling":
            log.info("[4/7] Generating AI video via Kling (fal.ai)...")
            video_path = generate_kling_video(
                image_paths, story["scenes"], audio_path, run_id,
                audio_duration=audio_duration, genre=genre,
            )
        else:
            log.info("[4/7] Generating AI video via RunwayML...")
            video_path = generate_ai_video(
                image_paths, story["scenes"], audio_path, run_id,
                audio_duration=audio_duration, genre=genre,
            )
        run_data["video_path"] = str(video_path)
        _save_run_data(run_id, run_data)

    # ── Step 5: Caption generation ────────────────────────────────────────────
    if "captions" in run_data:
        log.info("[5/7] Captions already generated — skipping.")
        captions = run_data["captions"]
    else:
        log.info("[5/7] Generating platform captions...")
        captions = generate_captions(
            story["title"], story["story_text"], genre,
            series_name=series_name, chapter=chapter,
        )
        run_data["captions"] = captions
        _save_run_data(run_id, run_data)

    # Save Instagram caption to output/captions/ for easy desktop copy-paste
    caption_path = CAPTIONS_DIR / f"{run_id}_instagram.txt"
    if not caption_path.exists():
        caption_path.write_text(captions.get("instagram", ""), encoding="utf-8")
        log.info(f"Instagram caption saved: {caption_path.name}")

    # ── Step 6: Discord review ────────────────────────────────────────────────
    log.info("[6/7] Sending to Discord for review...")
    approved = send_for_review(video_path, captions["instagram"], story["title"])
    run_data["approved"] = approved
    _save_run_data(run_id, run_data)

    if not approved:
        log.info("Content rejected. Video saved at: %s", video_path)
        _log_costs(run_id, run_data)
        log.info("=== Pipeline complete (rejected) ===")
        return

    log.info("Instagram caption (copy for manual upload):")
    log.info(captions.get("instagram", ""))

    # ── Step 7: Multi-platform publish ────────────────────────────────────────
    if schedule is None:
        publish_at = None
    elif schedule == "auto":
        # Reuse the slot claimed on a prior resume attempt; don't double-claim
        if run_data.get("scheduled_at"):
            publish_at = datetime.fromisoformat(run_data["scheduled_at"])
            log.info(f"Reusing previously claimed schedule slot: {publish_at.astimezone(_EST).strftime('%Y-%m-%d %H:%M EST')}")
        else:
            publish_at = _next_available_slot()
            run_data["scheduled_at"] = publish_at.isoformat()
            _save_run_data(run_id, run_data)
    else:
        publish_at = _parse_schedule_time(schedule)
    if publish_at:
        log.info(f"[7/7] Scheduling publish at {publish_at.astimezone(_EST).strftime('%Y-%m-%d %H:%M EST')}...")
    else:
        log.info("[7/7] Publishing to platforms...")
    published = {}

    if "youtube" in platforms:
        if YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET:
            try:
                yt_url = publish_to_youtube(video_path, story["title"], captions["youtube"], publish_at=publish_at)
                published["youtube"] = yt_url
                log.info(f"  YouTube: {yt_url}")

                # Series playlist management
                if series_name and "/shorts/" in yt_url:
                    yt_video_id = yt_url.split("/shorts/")[-1].split("?")[0]
                    try:
                        existing_series = series_mod.get_series(series_name)
                        playlist_id = existing_series.get("youtube_playlist_id", "") if existing_series else ""
                        if not playlist_id:
                            playlist_id = create_series_playlist(series_name)
                        add_video_to_playlist(yt_video_id, playlist_id)
                        playlist_url = f"https://www.youtube.com/playlist?list={playlist_id}"
                        published["youtube_playlist"] = playlist_url
                        log.info(f"  YouTube playlist: {playlist_url}")

                        # Register episode in series registry
                        series_mod.add_episode(
                            series_name=series_name,
                            genre=genre,
                            run_id=run_id,
                            chapter=chapter,
                            title=story["title"],
                            story_text=story["story_text"],
                            characters=story.get("characters", {}),
                            youtube_playlist_id=playlist_id,
                        )
                        log.info(f"  Series registry updated: '{series_name}' Ch.{chapter}")
                    except Exception as e:
                        log.error(f"  Series playlist/registry failed: {e}")
            except Exception as e:
                log.error(f"  YouTube publish failed: {e}")
        else:
            log.info("  YouTube: credentials not configured — skipping.")

    if "tiktok" in platforms:
        if TIKTOK_ACCESS_TOKEN:
            try:
                tt_id = publish_to_tiktok(video_path, captions["tiktok"], publish_at=publish_at)
                published["tiktok"] = tt_id
                log.info(f"  TikTok: published (publish_id={tt_id})")
            except Exception as e:
                log.error(f"  TikTok publish failed: {e}")
        else:
            log.info("  TikTok: credentials not configured — skipping.")

    run_data["published"] = published
    _save_run_data(run_id, run_data)

    # Upload to Google Drive for easy phone access (Instagram manual upload)
    try:
        drive_url = upload_to_drive(video_path, story["title"])
        published["drive"] = drive_url
        log.info(f"  Drive: {drive_url}")
    except Exception as e:
        log.error(f"  Drive upload failed: {e}")
        log.info(f"  Instagram (manual): {video_path}")
        try:
            subprocess.Popen(["explorer", "/select,", str(video_path)])
        except Exception:
            pass

    _log_costs(run_id, run_data)
    if published:
        log.info(f"=== Pipeline complete! Published to: {', '.join(published.keys())} ===")
    else:
        log.info(f"=== Pipeline complete! Video saved for manual upload: {video_path} ===")


def main():
    args = _parse_args()
    try:
        # Retroactive series assignment — no pipeline re-run
        if args.assign_series:
            if not args.run_id:
                log.error("--assign-series requires --run-id (e.g. --run-id 20260310_152337)")
                sys.exit(1)
            _assign_to_series(args.assign_series, args.run_id, chapter_override=args.chapter)
            return

        run_pipeline(
            args.mode, args.genre, args.tts, args.platforms,
            prompt=args.prompt, resume_id=args.resume, schedule=args.schedule,
            setting=args.setting, model=args.model,
            series_name=args.series, chapter_override=args.chapter,
            character=args.character, script_path=args.script, style=args.style,
        )
    except EnvironmentError as e:
        log.error(f"Configuration error: {e}")
        sys.exit(1)
    except KeyboardInterrupt:
        log.info("Pipeline interrupted by user.")
        sys.exit(0)
    except Exception:
        log.error(f"Pipeline failed:\n{traceback.format_exc()}")
        sys.exit(1)


if __name__ == "__main__":
    main()

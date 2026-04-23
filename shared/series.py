"""
series.py — Series/chapter registry management.

Tracks multi-episode story arcs: episode list, shared character descriptors,
and YouTube playlist ID per series. Used by main.py and story_gen.py.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from shared.config import SERIES_REGISTRY_FILE


def load_registry() -> dict:
    if not SERIES_REGISTRY_FILE.exists():
        return {}
    return json.loads(SERIES_REGISTRY_FILE.read_text(encoding="utf-8"))


def save_registry(registry: dict) -> None:
    SERIES_REGISTRY_FILE.parent.mkdir(parents=True, exist_ok=True)
    SERIES_REGISTRY_FILE.write_text(json.dumps(registry, indent=2, ensure_ascii=False), encoding="utf-8")


def get_series(series_name: str) -> dict | None:
    """Return the series dict or None if it doesn't exist yet."""
    return load_registry().get(series_name)


def next_chapter(series_name: str) -> int:
    """Return the next chapter number (1 for a new series)."""
    series = get_series(series_name)
    if not series:
        return 1
    return series["episode_count"] + 1


def get_series_context(series_name: str) -> dict | None:
    """
    Return a context dict for story_gen to build a continuation episode.

    Returns None if the series doesn't exist yet (first episode).
    """
    series = get_series(series_name)
    if not series:
        return None
    return {
        "series_name": series_name,
        "chapter": series["episode_count"] + 1,
        "genre": series.get("genre", ""),
        "characters": series.get("characters", {}),
        "episode_summaries": [
            {
                "chapter": ep["chapter"],
                "title": ep["title"],
                "summary": ep["summary"],
            }
            for ep in series.get("episodes", [])
        ],
    }


def _make_summary(story_text: str) -> str:
    """Extract a short summary from story text (first 2 sentences, max 200 chars)."""
    sentences = story_text.replace("\n", " ").split(". ")
    summary = ". ".join(sentences[:2]).strip()
    if not summary.endswith("."):
        summary += "."
    return summary[:200]


def add_episode(
    series_name: str,
    genre: str,
    run_id: str,
    chapter: int,
    title: str,
    story_text: str,
    characters: dict,
    youtube_playlist_id: str = "",
) -> None:
    """
    Register a new episode in the series registry.

    Creates the series entry if it doesn't exist. Updates shared character
    descriptors with any new entries from this episode. If youtube_playlist_id
    is provided it is stored on the series (overwrites if already set).
    """
    registry = load_registry()

    if series_name not in registry:
        registry[series_name] = {
            "series_name": series_name,
            "genre": genre,
            "episode_count": 0,
            "youtube_playlist_id": youtube_playlist_id,
            "characters": {},
            "episodes": [],
        }

    series = registry[series_name]

    # Merge character descriptors — latest episode wins for new/updated chars
    series["characters"].update(characters)

    if youtube_playlist_id:
        series["youtube_playlist_id"] = youtube_playlist_id

    # Avoid duplicate registration on --resume
    existing_runs = {ep["run_id"] for ep in series["episodes"]}
    if run_id not in existing_runs:
        series["episodes"].append(
            {
                "run_id": run_id,
                "chapter": chapter,
                "title": title,
                "summary": _make_summary(story_text),
            }
        )

    series["episode_count"] = len(series["episodes"])
    save_registry(registry)

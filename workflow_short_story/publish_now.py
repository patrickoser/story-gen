"""
publish_now.py — Manually publish an existing video to YouTube.

Usage:
    python publish_now.py output/final/YOUR_VIDEO.mp4
    python publish_now.py output/final/YOUR_VIDEO.mp4 --title "Custom Title"
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from youtube_publisher import publish_to_youtube
from shared.logger import get_logger

log = get_logger("publish_now")


def main():
    parser = argparse.ArgumentParser(description="Publish existing video to YouTube")
    parser.add_argument("video", help="Path to the MP4 file")
    parser.add_argument("--title", default="", help="Video title (default: filename stem)")
    parser.add_argument("--description", default="", help="YouTube description")
    args = parser.parse_args()

    video_path = Path(args.video)
    if not video_path.exists():
        print(f"Error: File not found: {video_path}")
        sys.exit(1)

    title = args.title or video_path.stem.replace("_", " ").title()
    description = args.description or f"{title}\n\n#Shorts #Story"

    print(f"Uploading: {video_path.name}")
    print(f"Title:     {title}")

    url = publish_to_youtube(video_path, title, description)
    print(f"\nPublished: {url}")


if __name__ == "__main__":
    main()

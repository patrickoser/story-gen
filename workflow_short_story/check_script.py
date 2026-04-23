"""
check_script.py — Check the word count and estimated duration of a narration script.

Usage:
    python check_script.py path/to/script.txt
    python check_script.py "C:\\Users\\patri\\Desktop\\my_script.txt"
"""
import sys
from pathlib import Path

WPM = 165          # ElevenLabs actual narration pace
TARGET_SEC = 55    # ideal duration
MIN_SEC = 40       # below this feels rushed
MAX_SEC = 60       # above this exceeds YouTube Shorts limit


def check_script(path: str) -> None:
    file = Path(path)
    if not file.exists():
        print(f"Error: file not found — {path}")
        sys.exit(1)

    text = file.read_text(encoding="utf-8").strip()
    if not text:
        print(f"Error: file is empty — {path}")
        sys.exit(1)

    words = text.split()
    word_count = len(words)
    duration_sec = word_count / WPM * 60

    if duration_sec < MIN_SEC:
        status = f"TOO SHORT  — add ~{int((MIN_SEC - duration_sec) / 60 * WPM)} words to reach {MIN_SEC}s"
    elif duration_sec > MAX_SEC:
        status = f"TOO LONG   — remove ~{int((duration_sec - MAX_SEC) / 60 * WPM)} words to stay under {MAX_SEC}s (YouTube Shorts limit)"
    elif duration_sec > TARGET_SEC:
        status = f"OK         — slightly over target ({TARGET_SEC}s) but within Shorts limit"
    else:
        status = f"GOOD       — within ideal range ({MIN_SEC}–{TARGET_SEC}s)"

    print(f"File      : {file.name}")
    print(f"Words     : {word_count}")
    print(f"Duration  : ~{duration_sec:.0f}s  ({duration_sec/60:.2f} min)")
    print(f"Status    : {status}")
    print()
    print(f"Reference : {MIN_SEC}s = ~{int(MIN_SEC/60*WPM)} words | {TARGET_SEC}s = ~{int(TARGET_SEC/60*WPM)} words | {MAX_SEC}s = ~{int(MAX_SEC/60*WPM)} words")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python check_script.py <path/to/script.txt>")
        sys.exit(1)
    check_script(sys.argv[1])

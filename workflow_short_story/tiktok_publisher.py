"""
tiktok_publisher.py — Uploads videos to TikTok via Content Posting API v2.

Setup (one-time):
  1. TikTok Developer portal (developers.tiktok.com) → Create app
  2. Request "Content Posting API" scope and get approved
  3. Complete OAuth2 flow to get access token
  4. Add TIKTOK_ACCESS_TOKEN to .env

Gracefully skips if TIKTOK_ACCESS_TOKEN is not set.

TikTok API docs: https://developers.tiktok.com/doc/content-posting-api-get-started
"""
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shared.config import TIKTOK_ACCESS_TOKEN
from shared.logger import get_logger

log = get_logger("tiktok_publisher")

_API_BASE = "https://open.tiktokapis.com/v2"
_CHUNK_SIZE = 10 * 1024 * 1024   # 10 MB chunks
_POLL_INTERVAL = 5                # seconds between status polls
_MAX_WAIT = 300                   # max seconds to wait for publish


def publish_to_tiktok(video_path: Path, caption: str, publish_at: datetime | None = None) -> str:
    """
    Upload a video to TikTok using the Content Posting API.

    Args:
        video_path: Path to the MP4 file
        caption: TikTok caption (≤150 chars, including hashtags)
        publish_at: Optional UTC datetime to schedule the post. If None, publishes immediately.

    Returns:
        TikTok publish_id

    Raises:
        EnvironmentError: If TIKTOK_ACCESS_TOKEN is not configured
        RuntimeError: If TikTok API returns an error
    """
    if not TIKTOK_ACCESS_TOKEN:
        raise EnvironmentError(
            "TIKTOK_ACCESS_TOKEN must be set in .env to publish to TikTok."
        )

    video_size = video_path.stat().st_size
    headers = {
        "Authorization": f"Bearer {TIKTOK_ACCESS_TOKEN}",
        "Content-Type": "application/json; charset=UTF-8",
    }

    log.info(f"Initiating TikTok upload ({video_size / 1024 / 1024:.1f} MB)...")

    # Phase 1: Initialize the upload
    post_info: dict = {
        "title": caption[:150],
        "privacy_level": "PUBLIC_TO_EVERYONE",
        "disable_duet": False,
        "disable_comment": False,
        "disable_stitch": False,
    }
    if publish_at:
        ts = int(publish_at.astimezone(timezone.utc).timestamp())
        post_info["scheduled_publish_time"] = ts
        log.info(f"Scheduling TikTok post at {publish_at.strftime('%Y-%m-%d %H:%M UTC')} (ts={ts})")

    init_payload = {
        "post_info": post_info,
        "source_info": {
            "source": "FILE_UPLOAD",
            "video_size": video_size,
            "chunk_size": _CHUNK_SIZE,
            "total_chunk_count": max(1, -(-video_size // _CHUNK_SIZE)),  # ceil division
        },
    }

    resp = requests.post(
        f"{_API_BASE}/post/publish/video/init/",
        headers=headers,
        json=init_payload,
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()

    if data.get("error", {}).get("code") not in ("ok", None, ""):
        err = data.get("error", {})
        raise RuntimeError(f"TikTok init failed: {err.get('message', data)}")

    publish_id = data["data"]["publish_id"]
    upload_url = data["data"]["upload_url"]
    log.debug(f"TikTok publish_id: {publish_id}")

    # Phase 2: Upload video in chunks
    with open(video_path, "rb") as f:
        chunk_index = 0
        offset = 0
        while True:
            chunk = f.read(_CHUNK_SIZE)
            if not chunk:
                break

            chunk_end = offset + len(chunk) - 1
            upload_headers = {
                "Content-Type": "video/mp4",
                "Content-Range": f"bytes {offset}-{chunk_end}/{video_size}",
                "Content-Length": str(len(chunk)),
            }

            log.debug(f"Uploading chunk {chunk_index + 1}: bytes {offset}-{chunk_end}")
            upload_resp = requests.put(
                upload_url,
                headers=upload_headers,
                data=chunk,
                timeout=120,
            )
            upload_resp.raise_for_status()

            offset += len(chunk)
            chunk_index += 1

    log.info("TikTok video upload complete. Waiting for publish...")

    # Phase 3: Poll until published
    status_payload = {"publish_id": publish_id}
    elapsed = 0

    while elapsed < _MAX_WAIT:
        time.sleep(_POLL_INTERVAL)
        elapsed += _POLL_INTERVAL

        status_resp = requests.post(
            f"{_API_BASE}/post/publish/status/fetch/",
            headers=headers,
            json=status_payload,
            timeout=30,
        )
        status_resp.raise_for_status()
        status_data = status_resp.json()

        status = status_data.get("data", {}).get("status", "")
        log.debug(f"TikTok publish status: {status} ({elapsed}s)")

        if status == "PUBLISH_COMPLETE":
            log.info(f"TikTok post published successfully (publish_id: {publish_id})")
            return publish_id
        elif status in ("FAILED", "PUBLISH_FAILED"):
            reason = status_data.get("data", {}).get("fail_reason", "unknown")
            raise RuntimeError(f"TikTok publish failed: {reason}")
        # PROCESSING_UPLOAD, PROCESSING_DOWNLOAD — continue polling

    raise TimeoutError(f"TikTok publish timed out after {_MAX_WAIT}s (publish_id: {publish_id})")

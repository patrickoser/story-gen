"""
publisher.py — Posts the approved video to Instagram as a Reel.

Uses the Meta Graph API Content Publishing endpoint.
Requires INSTAGRAM_ACCOUNT_ID and META_ACCESS_TOKEN in .env.

Instagram Reel publishing flow:
  1. Create a video media container (upload URL provided by Meta)
  2. Upload the video file to the provided URL
  3. Poll the container status until FINISHED
  4. Publish the container → live post
"""
import time
import requests
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shared.config import INSTAGRAM_ACCOUNT_ID, META_ACCESS_TOKEN
from shared.logger import get_logger

log = get_logger("publisher")

_GRAPH_BASE = "https://graph.facebook.com/v21.0"
_POLL_INTERVAL = 10   # seconds between container status checks
_MAX_WAIT = 600        # 10 minutes max wait for container processing


def _create_container(video_path: Path, caption: str) -> tuple[str, str]:
    """
    Step 1: Create a video media container on Instagram.
    Returns (container_id, upload_url).
    """
    url = f"{_GRAPH_BASE}/{INSTAGRAM_ACCOUNT_ID}/media"
    params = {
        "media_type": "REELS",
        "video_url": "",          # Will be overridden by upload URL flow
        "caption": caption,
        "share_to_feed": "true",
        "access_token": META_ACCESS_TOKEN,
    }

    # For file upload, use the resumable upload approach
    # First, request an upload URL
    init_params = {
        "media_type": "REELS",
        "caption": caption,
        "share_to_feed": "true",
        "access_token": META_ACCESS_TOKEN,
    }

    r = requests.post(url, params=init_params)
    r.raise_for_status()
    data = r.json()

    if "error" in data:
        raise RuntimeError(f"Instagram container creation failed: {data['error']}")

    container_id = data["id"]
    upload_url = data.get("uri", "")
    log.debug(f"Container created: {container_id}")
    return container_id, upload_url


def _upload_video_from_url(video_path: Path, caption: str) -> str:
    """
    Create media container using a publicly accessible URL approach.
    For local files, we use the Graph API's direct upload.

    NOTE: Instagram requires a publicly accessible video URL for Reels.
    This implementation uses a two-phase approach:
    1. POST to /media with video file bytes (direct upload)
    2. Poll for status

    Returns container_id.
    """
    # Direct upload to Instagram container
    # Meta requires the video to be publicly accessible — for local files,
    # we need to either host it or use the resumable upload API.
    # This implementation uses the resumable upload API.

    upload_session_url = "https://rupload.facebook.com/video-upload/v21.0"
    file_size = video_path.stat().st_size

    # Phase 1: Start upload session
    headers = {
        "Authorization": f"OAuth {META_ACCESS_TOKEN}",
        "offset": "0",
        "file_size": str(file_size),
    }
    session_name = f"ig_reel_{video_path.stem}"
    r = requests.post(
        f"{upload_session_url}/{session_name}",
        headers=headers,
    )
    r.raise_for_status()
    upload_data = r.json()

    if not upload_data.get("success"):
        raise RuntimeError(f"Failed to start upload session: {upload_data}")

    video_id = upload_data.get("video_id")
    log.debug(f"Upload session started, video_id: {video_id}")

    # Phase 2: Upload the file
    with open(video_path, "rb") as f:
        upload_headers = {
            "Authorization": f"OAuth {META_ACCESS_TOKEN}",
            "offset": "0",
            "file_size": str(file_size),
            "Content-Type": "application/octet-stream",
        }
        r = requests.post(
            f"{upload_session_url}/{session_name}",
            headers=upload_headers,
            data=f,
        )
        r.raise_for_status()

    log.info(f"Video uploaded successfully ({file_size / 1024 / 1024:.1f}MB)")

    # Phase 3: Create the media container referencing the uploaded video
    container_url = f"{_GRAPH_BASE}/{INSTAGRAM_ACCOUNT_ID}/media"
    container_params = {
        "media_type": "REELS",
        "video_id": video_id,
        "caption": caption,
        "share_to_feed": "true",
        "access_token": META_ACCESS_TOKEN,
    }
    r = requests.post(container_url, params=container_params)
    r.raise_for_status()
    data = r.json()

    if "error" in data:
        raise RuntimeError(f"Container creation failed: {data['error']}")

    return data["id"]


def _poll_container_status(container_id: str) -> bool:
    """
    Step 2: Poll until the container status is FINISHED.
    Returns True on success, raises on failure.
    """
    status_url = f"{_GRAPH_BASE}/{container_id}"
    waited = 0

    while waited < _MAX_WAIT:
        r = requests.get(
            status_url,
            params={
                "fields": "status_code,status",
                "access_token": META_ACCESS_TOKEN,
            },
        )
        r.raise_for_status()
        data = r.json()

        status_code = data.get("status_code", "")
        log.debug(f"Container {container_id} status: {status_code} (waited {waited}s)")

        if status_code == "FINISHED":
            return True
        elif status_code == "ERROR":
            raise RuntimeError(f"Instagram video processing failed: {data}")
        elif status_code in ("IN_PROGRESS", "PUBLISHED"):
            pass

        time.sleep(_POLL_INTERVAL)
        waited += _POLL_INTERVAL

    raise TimeoutError(f"Container {container_id} did not finish within {_MAX_WAIT}s")


def _publish_container(container_id: str) -> str:
    """
    Step 3: Publish the container and return the post ID.
    """
    publish_url = f"{_GRAPH_BASE}/{INSTAGRAM_ACCOUNT_ID}/media_publish"
    r = requests.post(
        publish_url,
        params={
            "creation_id": container_id,
            "access_token": META_ACCESS_TOKEN,
        },
    )
    r.raise_for_status()
    data = r.json()

    if "error" in data:
        raise RuntimeError(f"Instagram publish failed: {data['error']}")

    post_id = data["id"]
    log.info(f"Published to Instagram! Post ID: {post_id}")
    return post_id


def publish_to_instagram(video_path: Path, caption: str) -> str:
    """
    Upload and publish a Reel to Instagram.

    Args:
        video_path: Path to the final MP4 file (must be H.264, 9:16, max 1GB)
        caption: Instagram caption text with hashtags

    Returns:
        Instagram post ID

    Raises:
        EnvironmentError: If Instagram credentials are not configured
        RuntimeError: If the API returns an error
    """
    if not INSTAGRAM_ACCOUNT_ID or not META_ACCESS_TOKEN:
        raise EnvironmentError(
            "INSTAGRAM_ACCOUNT_ID and META_ACCESS_TOKEN must be set in .env "
            "to publish to Instagram. See README for setup instructions."
        )

    log.info(f"Publishing Reel to Instagram: {video_path.name}")

    container_id = _upload_video_from_url(video_path, caption)
    log.info(f"Container ID: {container_id} — waiting for processing...")

    _poll_container_status(container_id)
    log.info("Video processing complete. Publishing...")

    post_id = _publish_container(container_id)
    return post_id

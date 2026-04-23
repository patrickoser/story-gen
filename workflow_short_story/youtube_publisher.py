"""
youtube_publisher.py — Uploads videos to YouTube as Shorts via YouTube Data API v3.

Setup (one-time):
  1. Google Cloud Console → New Project → Enable "YouTube Data API v3"
  2. APIs & Services → Credentials → OAuth 2.0 Client ID → Desktop app
  3. Add YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET to .env
  4. First run opens a browser for Google auth; token saved to YOUTUBE_TOKEN_FILE

Gracefully skips if YOUTUBE_CLIENT_ID is not set.
"""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shared.config import YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, YOUTUBE_TOKEN_FILE
from shared.logger import get_logger

log = get_logger("youtube_publisher")

# youtube.force-ssl covers both uploads and playlist management
_SCOPES = ["https://www.googleapis.com/auth/youtube.force-ssl"]


def _get_credentials():
    """Load or refresh OAuth credentials, running the browser flow if needed."""
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from google.auth.transport.requests import Request

    token_path = Path(YOUTUBE_TOKEN_FILE)
    creds = None

    if token_path.exists():
        with open(token_path) as f:
            token_data = json.load(f)
        creds = Credentials.from_authorized_user_info(token_data, _SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            client_config = {
                "installed": {
                    "client_id": YOUTUBE_CLIENT_ID,
                    "client_secret": YOUTUBE_CLIENT_SECRET,
                    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                    "token_uri": "https://oauth2.googleapis.com/token",
                    "redirect_uris": ["http://localhost"],
                }
            }
            flow = InstalledAppFlow.from_client_config(client_config, _SCOPES)
            creds = flow.run_local_server(port=0)

        # Save token for next run
        token_path.parent.mkdir(parents=True, exist_ok=True)
        with open(token_path, "w") as f:
            f.write(creds.to_json())

    return creds


def publish_to_youtube(video_path: Path, title: str, description: str, publish_at: datetime | None = None) -> str:
    """
    Upload a video to YouTube as a Short.

    Args:
        video_path: Path to the MP4 file
        title: Video title (≤100 chars)
        description: Full YouTube description (should include #Shorts)
        publish_at: Optional UTC datetime to schedule the post. If None, publishes immediately.

    Returns:
        YouTube Short URL (https://youtube.com/shorts/{video_id})

    Raises:
        EnvironmentError: If YOUTUBE_CLIENT_ID is not configured
    """
    if not YOUTUBE_CLIENT_ID or not YOUTUBE_CLIENT_SECRET:
        raise EnvironmentError(
            "YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET must be set in .env to publish to YouTube."
        )

    try:
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload
    except ImportError:
        raise EnvironmentError(
            "YouTube publisher requires: pip install google-api-python-client google-auth-oauthlib google-auth-httplib2"
        )

    log.info(f"Uploading to YouTube Shorts: '{title}'...")

    creds = _get_credentials()
    youtube = build("youtube", "v3", credentials=creds)

    # Ensure #Shorts is in title and description for reliable Shorts classification
    if "#Shorts" not in title and "#shorts" not in title:
        title = title + " #Shorts"
    if "#Shorts" not in description and "#shorts" not in description:
        description = description + "\n\n#Shorts"

    status_body: dict = {"selfDeclaredMadeForKids": False}
    if publish_at:
        # Scheduled: upload as private, YouTube makes it public at publishAt
        status_body["privacyStatus"] = "private"
        status_body["publishAt"] = publish_at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        log.info(f"Scheduling YouTube post at {status_body['publishAt']}")
    else:
        status_body["privacyStatus"] = "public"

    body = {
        "snippet": {
            "title": title[:100],
            "description": description,
            "categoryId": "22",   # People & Blogs
            "tags": ["shorts", "story", "shortfilm"],
        },
        "status": status_body,
    }

    media = MediaFileUpload(str(video_path), mimetype="video/mp4", resumable=True)

    request = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media,
    )

    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            log.debug(f"YouTube upload progress: {int(status.progress() * 100)}%")

    video_id = response["id"]
    url = f"https://youtube.com/shorts/{video_id}"
    log.info(f"YouTube Short published: {url}")
    return url


def create_series_playlist(series_name: str, description: str = "") -> str:
    """
    Create a public YouTube playlist for a series.

    Args:
        series_name: Display name for the playlist (e.g. "The Lighthouse Keeper")
        description: Optional playlist description

    Returns:
        playlist_id string (e.g. "PLxxxxxxxxxxxxxxxx")
    """
    if not YOUTUBE_CLIENT_ID or not YOUTUBE_CLIENT_SECRET:
        raise EnvironmentError("YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET must be set in .env")

    try:
        from googleapiclient.discovery import build
    except ImportError:
        raise EnvironmentError(
            "YouTube publisher requires: pip install google-api-python-client google-auth-oauthlib google-auth-httplib2"
        )

    creds = _get_credentials()
    youtube = build("youtube", "v3", credentials=creds)

    body = {
        "snippet": {
            "title": series_name,
            "description": description or f"All chapters of {series_name} — a short story series.",
        },
        "status": {"privacyStatus": "public"},
    }

    response = youtube.playlists().insert(part="snippet,status", body=body).execute()
    playlist_id = response["id"]
    playlist_url = f"https://www.youtube.com/playlist?list={playlist_id}"
    log.info(f"YouTube playlist created: '{series_name}' → {playlist_url}")
    return playlist_id


def add_video_to_playlist(video_id: str, playlist_id: str) -> None:
    """
    Add a video to an existing YouTube playlist.

    Args:
        video_id: YouTube video ID (e.g. "dQw4w9WgXcQ")
        playlist_id: Playlist ID (e.g. "PLxxxxxxxxxxxxxxxx")
    """
    if not YOUTUBE_CLIENT_ID or not YOUTUBE_CLIENT_SECRET:
        raise EnvironmentError("YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET must be set in .env")

    try:
        from googleapiclient.discovery import build
    except ImportError:
        raise EnvironmentError(
            "YouTube publisher requires: pip install google-api-python-client google-auth-oauthlib google-auth-httplib2"
        )

    creds = _get_credentials()
    youtube = build("youtube", "v3", credentials=creds)

    body = {
        "snippet": {
            "playlistId": playlist_id,
            "resourceId": {
                "kind": "youtube#video",
                "videoId": video_id,
            },
        }
    }

    youtube.playlistItems().insert(part="snippet", body=body).execute()
    log.info(f"Video {video_id} added to playlist {playlist_id}")

"""
drive_uploader.py — Uploads approved videos to Google Drive for easy phone access.

Uses the same OAuth client credentials as youtube_publisher.py (same Google Cloud project)
but a separate token file and scope, so YouTube auth is not affected.

Setup (one-time):
  1. Google Cloud Console → same project → Enable "Google Drive API"
  2. No new OAuth client needed — reuses YOUTUBE_CLIENT_ID / YOUTUBE_CLIENT_SECRET
  3. First run opens a browser for Drive auth; token saved to output/drive_token.json
  4. Install Google Drive app on your phone with notifications on
"""
import json
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shared.config import (
    YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET,
    GOOGLE_DRIVE_TOKEN_FILE, GOOGLE_DRIVE_FOLDER_NAME,
)
from shared.logger import get_logger

log = get_logger("drive_uploader")

_SCOPES = ["https://www.googleapis.com/auth/drive.file"]


def _get_credentials():
    """Load or refresh Drive OAuth credentials, running the browser flow if needed."""
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from google.auth.transport.requests import Request

    token_path = Path(GOOGLE_DRIVE_TOKEN_FILE)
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

        token_path.parent.mkdir(parents=True, exist_ok=True)
        with open(token_path, "w") as f:
            f.write(creds.to_json())

    return creds


def _get_or_create_folder(service, folder_name: str) -> str:
    """Find or create a Drive folder by name. Returns folder ID."""
    query = (
        f"name='{folder_name}' "
        f"and mimeType='application/vnd.google-apps.folder' "
        f"and trashed=false"
    )
    results = service.files().list(q=query, fields="files(id, name)").execute()
    files = results.get("files", [])

    if files:
        return files[0]["id"]

    folder_metadata = {
        "name": folder_name,
        "mimeType": "application/vnd.google-apps.folder",
    }
    folder = service.files().create(body=folder_metadata, fields="id").execute()
    log.info(f"Created Drive folder: '{folder_name}'")
    return folder["id"]


def upload_to_drive(video_path: Path, title: str) -> str:
    """
    Upload a video to Google Drive in the configured folder.

    Args:
        video_path: Path to the MP4 file
        title: Video title (used as filename in Drive)

    Returns:
        Shareable Google Drive URL

    Raises:
        EnvironmentError: If YOUTUBE_CLIENT_ID is not configured
    """
    if not YOUTUBE_CLIENT_ID or not YOUTUBE_CLIENT_SECRET:
        raise EnvironmentError(
            "YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET must be set in .env for Drive upload. "
            "Also enable Google Drive API in Google Cloud Console."
        )

    try:
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload
    except ImportError:
        raise EnvironmentError(
            "Drive uploader requires: pip install google-api-python-client google-auth-oauthlib google-auth-httplib2"
        )

    log.info(f"Uploading to Google Drive: '{title}'...")

    creds = _get_credentials()
    service = build("drive", "v3", credentials=creds)

    folder_id = _get_or_create_folder(service, GOOGLE_DRIVE_FOLDER_NAME)

    file_metadata = {
        "name": f"{title}.mp4",
        "parents": [folder_id],
    }

    media = MediaFileUpload(str(video_path), mimetype="video/mp4", resumable=True)

    request = service.files().create(
        body=file_metadata,
        media_body=media,
        fields="id,webViewLink",
    )

    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            log.debug(f"Drive upload progress: {int(status.progress() * 100)}%")

    # Make file accessible to anyone with the link (for easy phone download)
    service.permissions().create(
        fileId=response["id"],
        body={"type": "anyone", "role": "reader"},
    ).execute()

    url = response["webViewLink"]
    log.info(f"Drive upload complete: {url}")
    return url

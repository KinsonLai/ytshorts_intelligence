"""YouTube video uploader with OAuth 2.0 authentication.

Handles the full browser-based OAuth flow, token persistence,
and resumable video upload with custom metadata (title, description,
tags, privacy setting).
"""

from __future__ import annotations

import json
from pathlib import Path

# ------------------------------------------------------------------
# optional dependency: google-api-python-client
# ------------------------------------------------------------------
try:
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    from google_auth_oauthlib.flow import InstalledAppFlow
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    HAS_GOOGLE_API = True
except ImportError:
    HAS_GOOGLE_API = False

# ------------------------------------------------------------------
# constants
# ------------------------------------------------------------------
SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
TOKEN_PATH = Path(__file__).parent.parent / ".youtube_token.json"
CLIENT_SECRETS_PATH = Path(__file__).parent.parent / "client_secrets.json"


class YouTubeUploader:
    """Authenticate with YouTube and upload public / private videos.

    Requires a ``client_secrets.json`` file downloaded from the
    Google Cloud Console (Desktop App OAuth 2.0 client).

    Parameters
    ----------
    progress_callback : callable, optional
        Called with status strings during auth and upload.
    """

    def __init__(self, progress_callback=None):
        self.progress = progress_callback or (lambda msg: None)
        self._credentials = None

    # ------------------------------------------------------------------
    # authentication
    # ------------------------------------------------------------------

    def authenticate(self):
        """Open the system browser for Google OAuth consent.

        Saves the resulting refresh token to .youtube_token.json so
        subsequent runs skip the browser step.
        """
        if not HAS_GOOGLE_API:
            raise RuntimeError(
                "Google API libraries not installed.  Run: "
                "pip install google-api-python-client google-auth-oauthlib"
            )
        if not CLIENT_SECRETS_PATH.exists():
            raise FileNotFoundError(
                f"Missing {CLIENT_SECRETS_PATH}\n"
                "Download it from Google Cloud Console > Credentials > "
                "OAuth 2.0 Client ID > Desktop App"
            )

        self.progress("Opening browser for YouTube login...")
        flow = InstalledAppFlow.from_client_secrets_file(
            str(CLIENT_SECRETS_PATH), SCOPES
        )
        self._credentials = flow.run_local_server(port=0)

        # persist for next launch
        with open(TOKEN_PATH, "w", encoding="utf-8") as handle:
            handle.write(self._credentials.to_json())
        self.progress("Login successful!")

    def _ensure_credentials(self):
        """Load or refresh credentials.  Calls authenticate() if needed."""
        if self._credentials:
            return

        if TOKEN_PATH.exists():
            with open(TOKEN_PATH, "r", encoding="utf-8") as handle:
                self._credentials = Credentials.from_authorized_user_info(
                    json.load(handle), SCOPES
                )

        if (not self._credentials or not self._credentials.valid):
            if (self._credentials and self._credentials.expired
                    and self._credentials.refresh_token):
                self._credentials.refresh(Request())
                # persist refreshed token
                with open(TOKEN_PATH, "w", encoding="utf-8") as handle:
                    handle.write(self._credentials.to_json())
            else:
                self.authenticate()

    # ------------------------------------------------------------------
    # upload
    # ------------------------------------------------------------------

    def upload_video(self, file_path: str, title: str,
                      description: str, tags: str,
                      privacy="public", category="22") -> dict:
        """Upload a video file to YouTube.

        Returns a dict with ``video_id`` and ``url`` keys.
        """
        if not HAS_GOOGLE_API:
            raise RuntimeError("Google API libraries not installed")
        self._ensure_credentials()

        youtube = build("youtube", "v3", credentials=self._credentials)

        tags_list = [
            t.strip() for t in tags.split(",") if t.strip()
        ][:20]  # YouTube limit

        body = {
            "snippet": {
                "title": title[:100],
                "description": description[:5000],
                "tags": tags_list,
                "categoryId": category,
            },
            "status": {
                "privacyStatus": privacy,
                "selfDeclaredMadeForKids": False,
            },
        }

        self.progress(f"Uploading: {Path(file_path).name}...")

        media = MediaFileUpload(
            file_path,
            mimetype="video/*",
            chunksize=256 * 1024 * 1024,  # 256 MB chunks
            resumable=True,
        )
        request = youtube.videos().insert(
            part="snippet,status",
            body=body,
            media_body=media,
        )

        # resumable-upload loop
        response = None
        while response is None:
            status, response = request.next_chunk()
            if status:
                pct = int(status.progress() * 100)
                self.progress(f"Uploading... {pct}%")

        video_id = response["id"]
        video_url = f"https://www.youtube.com/watch?v={video_id}"
        self.progress(f"Upload complete: {video_url}")

        return {"video_id": video_id, "url": video_url}

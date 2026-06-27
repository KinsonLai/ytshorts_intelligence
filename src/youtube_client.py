"""Thin wrapper around the YouTube Data API v3.

Provides search, video details, and comment retrieval with
automatic config loading and pagination support.
"""

import requests

from src.config import load_config


class YouTubeClient:
    """Minimal client for YouTube Data API v3 read operations."""

    BASE_URL = "https://www.googleapis.com/youtube/v3"

    def __init__(self):
        self.config = load_config()
        self.api_key = self.config["youtube"]["api_key"]

    # ------------------------------------------------------------------
    # public API
    # ------------------------------------------------------------------

    def search_videos(self, query=None, max_results=None, order="viewCount",
                      page_token=None, published_after=None):
        """Search YouTube for videos matching *query*.

        Supports pagination, recency filtering, and throttling via maxResults.
        """
        if query is None:
            query = self.config["youtube"]["search"]["query"]
        if max_results is None:
            max_results = self.config["youtube"]["search"]["max_results"]

        params = {
            "part": "snippet",
            "q": query,
            "type": "video",
            "order": order,
            "maxResults": min(max_results, 50),
            "key": self.api_key,
        }
        if page_token:
            params["pageToken"] = page_token
        if published_after:
            params["publishedAfter"] = published_after

        response = requests.get(f"{self.BASE_URL}/search", params=params)
        response.raise_for_status()
        return response.json()

    def get_video_details(self, video_id: str):
        """Return snippet + statistics for a single video."""
        params = {
            "part": "snippet,statistics,contentDetails",
            "id": video_id,
            "key": self.api_key,
        }
        response = requests.get(f"{self.BASE_URL}/videos", params=params)
        response.raise_for_status()
        return response.json()

    def get_comments(self, video_id: str, max_results=None) -> list[dict]:
        """Fetch top-level comments for a video, sorted by relevance."""
        if max_results is None:
            max_results = self.config["youtube"]["max_comments"]

        params = {
            "part": "snippet",
            "videoId": video_id,
            "maxResults": min(max_results, 100),
            "order": "relevance",
            "textFormat": "plainText",
            "key": self.api_key,
        }
        response = requests.get(f"{self.BASE_URL}/commentThreads", params=params)
        response.raise_for_status()
        data = response.json()

        comments = []
        for item in data.get("items", []):
            snippet = item["snippet"]["topLevelComment"]["snippet"]
            comments.append({
                "author": snippet.get("authorDisplayName", ""),
                "text": snippet.get("textDisplay", ""),
                "like_count": snippet.get("likeCount", 0),
            })
        return comments

    def get_video_transcript(self, video_id: str) -> str:
        """Attempt to retrieve the auto-generated caption track."""
        try:
            from youtube_transcript_api import YouTubeTranscriptApi
            transcript = YouTubeTranscriptApi.get_transcript(video_id)
            return " ".join(part["text"] for part in transcript)
        except Exception:
            return ""

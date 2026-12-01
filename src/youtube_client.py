"""Small wrapper around the YouTube Data API v3.

Every call goes through `_get`, which counts quota units so we always know
how much of the free 10,000 units/day we have used.
"""

import os
import time

import requests
from dotenv import load_dotenv

load_dotenv()

BASE_URL = "https://www.googleapis.com/youtube/v3"


class YouTubeClient:
    def __init__(self, api_key: str | None = None):
        self.api_key = api_key or os.environ["YOUTUBE_API_KEY"]
        self.units_used = 0

    def _get(self, endpoint: str, params: dict, cost: int = 1) -> dict:
        """Call an endpoint, retrying briefly on temporary errors."""
        params = {**params, "key": self.api_key}
        for attempt in range(3):
            resp = requests.get(f"{BASE_URL}/{endpoint}", params=params, timeout=30)
            self.units_used += cost
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code in (500, 503) and attempt < 2:
                time.sleep(2 ** attempt)
                continue
            # Show YouTube's error message, never the key
            msg = resp.json().get("error", {}).get("message", resp.text[:200])
            raise RuntimeError(f"YouTube API error {resp.status_code} on {endpoint}: {msg}")
        raise RuntimeError("unreachable")

    def channel_by_handle(self, handle: str) -> dict | None:
        """Look up a channel from its @handle (1 unit). Returns None if not found."""
        data = self._get(
            "channels",
            {"part": "snippet,statistics,contentDetails", "forHandle": handle},
        )
        items = data.get("items", [])
        return items[0] if items else None

    def search_channels(self, query: str, max_results: int = 3) -> list[dict]:
        """Find channels by name. Search has its own small daily allowance (~100 calls),
        so we only use it to look up creators, never in the main pipeline."""
        data = self._get(
            "search", {"part": "snippet", "q": query, "type": "channel", "maxResults": max_results}
        )
        return data.get("items", [])

    def channels_by_ids(self, ids: list[str]) -> list[dict]:
        """Details for up to 50 channel IDs in one call (1 unit)."""
        data = self._get("channels", {"part": "snippet,statistics", "id": ",".join(ids[:50])})
        return data.get("items", [])

    def latest_uploads(self, uploads_playlist_id: str, max_results: int = 50) -> list[dict]:
        """The channel's most recent uploads, newest first (1 unit per page of 50)."""
        data = self._get(
            "playlistItems",
            {"part": "contentDetails", "playlistId": uploads_playlist_id, "maxResults": max_results},
        )
        return data.get("items", [])

    def uploads_since(self, uploads_playlist_id: str, since_iso: str) -> list[str]:
        """All video IDs uploaded on/after `since_iso`, paging 50 at a time (1 unit/page).
        The uploads list is newest-first, so we stop at the first page that goes past the cutoff."""
        ids, page_token = [], None
        while True:
            params = {"part": "contentDetails", "playlistId": uploads_playlist_id, "maxResults": 50}
            if page_token:
                params["pageToken"] = page_token
            data = self._get("playlistItems", params)
            reached_cutoff = False
            for item in data.get("items", []):
                published = item["contentDetails"].get("videoPublishedAt")
                if not published:          # private/deleted video
                    continue
                if published >= since_iso:
                    ids.append(item["contentDetails"]["videoId"])
                else:
                    reached_cutoff = True
            page_token = data.get("nextPageToken")
            if reached_cutoff or not page_token:
                return ids

    def videos(self, video_ids: list[str]) -> list[dict]:
        """Full details for up to 50 videos per call (1 unit per call)."""
        out = []
        for i in range(0, len(video_ids), 50):
            data = self._get("videos", {
                "part": "snippet,contentDetails,statistics,liveStreamingDetails,paidProductPlacementDetails",
                "id": ",".join(video_ids[i:i + 50]),
            })
            out.extend(data.get("items", []))
        return out

    def top_comments(self, video_id: str, max_results: int = 100) -> list[dict]:
        """Top-level comments in YouTube's 'relevance' order (1 unit).
        Raises CommentsDisabled if the creator turned comments off."""
        params = {"part": "snippet", "videoId": video_id, "maxResults": max_results,
                  "order": "relevance", "textFormat": "plainText", "key": self.api_key}
        resp = requests.get(f"{BASE_URL}/commentThreads", params=params, timeout=30)
        self.units_used += 1
        if resp.status_code == 403 and "commentsDisabled" in resp.text:
            raise CommentsDisabled(video_id)
        if resp.status_code != 200:
            msg = resp.json().get("error", {}).get("message", resp.text[:200])
            raise RuntimeError(f"YouTube API error {resp.status_code} on commentThreads: {msg}")
        return resp.json().get("items", [])


class CommentsDisabled(Exception):
    """The video has comments turned off."""

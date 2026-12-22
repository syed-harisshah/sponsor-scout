"""Step 2: collect 6 months of videos, stats and top comments for every tracked creator.

What it does, per creator:
  1. List every upload in the window        (playlistItems, 1 unit per 50 videos)
  2. Fetch details + stats for each upload  (videos, 1 unit per 50 videos)
  3. Mark which videos count as long-form   (Shorts < 3 min and live streams are excluded)
  4. Fetch the top 100 comments             (commentThreads, 1 unit per video, long-form only)

It's safe to re-run: videos already collected are updated, and comments that were
already fetched are skipped.

Run:
  .venv/bin/python src/collect.py                       # all creators
  .venv/bin/python src/collect.py --handles @mkbhd @theo  # just a few (for testing)
"""

import argparse
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from db import connect
from youtube_client import CommentsDisabled, YouTubeClient

ROOT = Path(__file__).resolve().parent.parent
SHORT_MAX_SECONDS = 180          # under 3 minutes = Short / clip
STREAM_MIN_SECONDS = 60 * 60     # live-broadcast videos of 1h+ = live stream


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_duration(iso: str) -> int:
    """'PT1H2M3S' -> 3723 seconds. Live videos can be 'P0D' -> 0."""
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return 0
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def classify(video: dict, seconds: int) -> tuple[bool, str | None]:
    """Decide whether a video is a normal long-form video we analyse."""
    if video["snippet"].get("liveBroadcastContent") in ("live", "upcoming"):
        return False, "live or upcoming right now"
    if "liveStreamingDetails" in video and seconds >= STREAM_MIN_SECONDS:
        return False, "live stream"
    if seconds < SHORT_MAX_SECONDS:
        return False, "short (<3 min)"
    return True, None


def load_channels(handles: list[str] | None) -> pd.DataFrame:
    df = pd.read_csv(ROOT / "data" / "raw" / "channels.csv")
    df = df[df.found & df.uploads_reachable.fillna(False).astype(bool) & (df.uploads_last_6m >= 6)]
    if handles:
        df = df[df.handle.str.lower().isin([h.lower() for h in handles])]
    return df


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--handles", nargs="*", help="only collect these creators")
    ap.add_argument("--window-days", type=int, default=182)
    ap.add_argument("--comments", type=int, default=100, help="top comments per video")
    ap.add_argument("--no-comments", action="store_true", help="tag_creator_comments.py fetches them instead")
    args = ap.parse_args()

    yt, conn = YouTubeClient(), connect()
    started = now_iso()
    since = (datetime.now(timezone.utc) - timedelta(days=args.window_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    channels = load_channels(args.handles)
    total_videos = total_comments = 0
    print(f"Collecting {len(channels)} creators, uploads since {since[:10]}\n")

    for _, ch in channels.iterrows():
        conn.execute(
            """INSERT OR REPLACE INTO channels VALUES (?,?,?,?,?,?,?,?,?)""",
            (ch.channel_id, ch.handle, ch["name"], ch.segment, ch.country if pd.notna(ch.country) else None,
             int(ch.subscribers), ch.size_tier, ch.uploads_playlist_id, now_iso()),
        )

        # 1-2. uploads in window + their details
        ids = yt.uploads_since(ch.uploads_playlist_id, since)
        videos = yt.videos(ids)
        captured = now_iso()
        n_included = 0
        for v in videos:
            seconds = parse_duration(v["contentDetails"].get("duration"))
            included, reason = classify(v, seconds)
            n_included += included
            sn, st = v["snippet"], v.get("statistics", {})
            conn.execute(
                """INSERT OR REPLACE INTO videos VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (v["id"], ch.channel_id, sn["title"], sn.get("description", ""), sn["publishedAt"], seconds,
                 sn.get("categoryId"), json.dumps(sn.get("tags", [])),
                 int(v.get("paidProductPlacementDetails", {}).get("hasPaidProductPlacement", False)),
                 int("liveStreamingDetails" in v), int(included), reason, captured),
            )
            conn.execute(
                "INSERT OR REPLACE INTO video_stats VALUES (?,?,?,?,?)",
                (v["id"], captured, int(st.get("viewCount", 0)),
                 int(st["likeCount"]) if "likeCount" in st else None,   # creators can hide likes
                 int(st["commentCount"]) if "commentCount" in st else None),
            )
        conn.commit()

        # 4. comments for long-form videos not yet fetched
        todo = [r["video_id"] for r in conn.execute(
            """SELECT v.video_id FROM videos v LEFT JOIN comment_fetch_status c USING (video_id)
               WHERE v.channel_id = ? AND v.included = 1 AND c.video_id IS NULL""", (ch.channel_id,))]
        n_comments = 0
        for vid in [] if args.no_comments else todo:
            try:
                items = yt.top_comments(vid, args.comments)
                for it in items:
                    c = it["snippet"]["topLevelComment"]
                    conn.execute(
                        "INSERT OR IGNORE INTO comments (comment_id, video_id, text, like_count, reply_count, "
                        "published_at, collected_at) VALUES (?,?,?,?,?,?,?)",
                        (c["id"], vid, c["snippet"].get("textDisplay", ""), c["snippet"].get("likeCount", 0),
                         it["snippet"].get("totalReplyCount", 0), c["snippet"]["publishedAt"], now_iso()),
                    )
                conn.execute("INSERT OR REPLACE INTO comment_fetch_status VALUES (?,?,?,?)",
                             (vid, "ok", len(items), None))
                n_comments += len(items)
            except CommentsDisabled:
                conn.execute("INSERT OR REPLACE INTO comment_fetch_status VALUES (?,?,?,?)",
                             (vid, "comments_disabled", 0, None))
            except RuntimeError as e:
                conn.execute("INSERT OR REPLACE INTO comment_fetch_status VALUES (?,?,?,?)",
                             (vid, "error", 0, str(e)[:300]))
        conn.commit()

        total_videos += len(videos)
        total_comments += n_comments
        print(f"  ✓ {ch.handle:<22} {len(videos):>3} uploads, {n_included:>3} long-form, "
              f"{n_comments:>5} new comments   (quota so far: {yt.units_used})")

    conn.execute(
        "INSERT INTO collection_runs (started_at, finished_at, window_days, channels, videos, comments, quota_units, notes) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (started, now_iso(), args.window_days, len(channels), total_videos, total_comments, yt.units_used,
         "handles=" + ",".join(args.handles) if args.handles else "all"),
    )
    conn.commit()
    print(f"\nDone: {total_videos} uploads, {total_comments} comments, {yt.units_used} quota units used.")


if __name__ == "__main__":
    main()

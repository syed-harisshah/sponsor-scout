"""Step 3 helper: mark which collected comments were written by the creator themself.

Creators often pin a comment like "Get 20% off with my link 👇", which is a sponsor
signal that may not be in the description. The comments table didn't record authors
(privacy), so we re-fetch each video's top comments and store ONE privacy-safe flag:
by_creator = 1 if the comment's author is the channel that uploaded the video.
No author names or IDs are saved.

Cost: 1 quota unit per long-form video (~1,650 units). Safe to re-run.
Run:  .venv/bin/python src/tag_creator_comments.py
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from db import connect
from youtube_client import CommentsDisabled, YouTubeClient


def main():
    conn = connect()
    cols = [r["name"] for r in conn.execute("PRAGMA table_info(comments)")]
    if "by_creator" not in cols:
        conn.execute("ALTER TABLE comments ADD COLUMN by_creator INTEGER")
    conn.execute("""CREATE TABLE IF NOT EXISTS creator_comment_tagging (
                        video_id TEXT PRIMARY KEY, tagged_at TEXT, n_creator INTEGER)""")

    todo = conn.execute("""
        SELECT v.video_id, v.channel_id FROM videos v
        LEFT JOIN creator_comment_tagging t USING (video_id)
        WHERE v.included = 1 AND t.video_id IS NULL""").fetchall()
    yt = YouTubeClient()
    print(f"{len(todo)} videos to tag")

    def fetch(row):                             # YouTube calls run 8 at a time; saving stays in order
        try:
            return row, yt.top_comments(row["video_id"]), "ok"
        except CommentsDisabled:
            return row, [], "comments_disabled"
        except RuntimeError as e:
            if "quota" in str(e).lower():       # don't mark videos as done when the daily allowance is used up
                raise
            return row, [], "error"

    with ThreadPoolExecutor(8) as pool:
        fetched = pool.map(fetch, todo)
        save(conn, fetched, len(todo), yt)
    conn.commit()
    n = conn.execute("SELECT COUNT(*) FROM comments WHERE by_creator = 1").fetchone()[0]
    print(f"Done. {n} comments by the creator themself. Quota used: {yt.units_used}")


def save(conn, fetched, total: int, yt):
    for i, (row, items, status) in enumerate(fetched, 1):
        n_creator = 0
        for it in items:
            c = it["snippet"]["topLevelComment"]
            author = c["snippet"].get("authorChannelId", {}).get("value")
            by_creator = int(author == row["channel_id"])
            n_creator += by_creator
            conn.execute(
                "INSERT OR IGNORE INTO comments (comment_id, video_id, text, like_count, reply_count, "
                "published_at, collected_at) VALUES (?,?,?,?,?,?,?)",
                (c["id"], row["video_id"], c["snippet"].get("textDisplay", ""), c["snippet"].get("likeCount", 0),
                 it["snippet"].get("totalReplyCount", 0), c["snippet"]["publishedAt"],
                 datetime.now(timezone.utc).isoformat()),
            )
            conn.execute("UPDATE comments SET by_creator = ? WHERE comment_id = ?", (by_creator, c["id"]))
        conn.execute("INSERT OR REPLACE INTO creator_comment_tagging VALUES (?,?,?)",
                     (row["video_id"], datetime.now(timezone.utc).isoformat(), n_creator))
        conn.execute("INSERT OR REPLACE INTO comment_fetch_status VALUES (?,?,?,?)",
                     (row["video_id"], status, len(items), None))
        if i % 100 == 0:
            conn.commit()
            print(f"  {i}/{total} done, quota {yt.units_used}")


if __name__ == "__main__":
    main()

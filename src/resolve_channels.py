"""Step 1: turn the @handles in config/channels.yaml into real channel data.

For each handle we fetch: channel ID, name, subscribers, total videos,
and how many videos they uploaded in the last 6 months (are they active?).

Run:  .venv/bin/python src/resolve_channels.py
Output: data/raw/channels.csv  (kept local; not uploaded to GitHub)
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import yaml

from youtube_client import YouTubeClient

ROOT = Path(__file__).resolve().parent.parent
SIX_MONTHS_AGO = datetime.now(timezone.utc) - timedelta(days=182)


def size_tier(subs: int) -> str:
    if subs >= 5_000_000:
        return "big (5M+)"
    if subs >= 500_000:
        return "mid (500k-5M)"
    if subs >= 50_000:
        return "small (50k-500k)"
    return "tiny (<50k)"


def main():
    config = yaml.safe_load((ROOT / "config" / "channels.yaml").read_text())
    yt = YouTubeClient()
    rows = []

    for entry in config["channels"]:
        handle, segment = entry["handle"], entry["segment"]
        ch = yt.channel_by_handle(handle)
        if ch is None:
            print(f"  ✗ {handle}: not found")
            rows.append({"handle": handle, "segment": segment, "found": False})
            continue

        stats = ch["statistics"]
        subs = int(stats.get("subscriberCount", 0))
        uploads_id = ch["contentDetails"]["relatedPlaylists"]["uploads"]

        # Count recent uploads (from the latest 50) to check they're active
        # Some channels' upload lists aren't reachable via the API; note it and move on.
        try:
            uploads = yt.latest_uploads(uploads_id)
            uploads_ok = True
        except RuntimeError:
            uploads, uploads_ok = [], False
        recent = [
            v for v in uploads
            if "videoPublishedAt" in v["contentDetails"]  # private/deleted videos have no date
            and datetime.fromisoformat(v["contentDetails"]["videoPublishedAt"].replace("Z", "+00:00")) >= SIX_MONTHS_AGO
        ]

        rows.append({
            "handle": handle,
            "segment": segment,
            "found": True,
            "channel_id": ch["id"],
            "name": ch["snippet"]["title"],
            "country": ch["snippet"].get("country", ""),
            "subscribers": subs,
            "size_tier": size_tier(subs),
            "total_videos": int(stats.get("videoCount", 0)),
            "uploads_last_6m": len(recent) if uploads_ok else None,  # capped at 50 (one page)
            "uploads_reachable": uploads_ok,
            "uploads_playlist_id": uploads_id,
        })
        activity = f"{len(recent)} uploads in 6 months" if uploads_ok else "uploads list NOT reachable"
        print(f"  ✓ {handle}: {ch['snippet']['title']} — {subs:,} subs, {activity}")

    df = pd.DataFrame(rows)
    out = ROOT / "data" / "raw" / "channels.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False)
    print(f"\nSaved {len(df)} rows to {out.relative_to(ROOT)}")
    print(f"YouTube quota used: {yt.units_used} units (of 10,000 free per day)")


if __name__ == "__main__":
    main()

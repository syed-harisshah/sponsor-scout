"""Helper: search YouTube for creators by name and show their real @handle and size.

Run:  .venv/bin/python src/find_channels.py "Snazzy Labs" "Theo t3.gg"
"""

import sys

from youtube_client import YouTubeClient


def main(names: list[str]):
    yt = YouTubeClient()
    for name in names:
        hits = yt.search_channels(name)
        details = {c["id"]: c for c in yt.channels_by_ids([h["id"]["channelId"] for h in hits])}
        print(f"\n🔎 {name}")
        for h in hits:
            c = details.get(h["id"]["channelId"])
            if not c:
                continue
            handle = c["snippet"].get("customUrl", "?")
            subs = int(c["statistics"].get("subscriberCount", 0))
            print(f"   {handle:<28} {c['snippet']['title'][:35]:<35} {subs:>12,} subs")
    print(f"\nQuota used: {yt.units_used} units")


if __name__ == "__main__":
    main(sys.argv[1:])

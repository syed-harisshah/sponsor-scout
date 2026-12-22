"""Refresh the stored YouTube data (free: YouTube API only, no AI calls), then redo the analysis.

Why: YouTube's API policy says stored data must be refreshed or deleted within 30 days.
What: the SAME videos and comments are looked up again. Text and counts are updated in place, and
anything no longer available on YouTube is deleted here too. No new videos are added, and the brand and
comment labels already made by Claude are kept.

  .venv/bin/python src/refresh.py             # everything
  .venv/bin/python src/refresh.py --fetch     # only update the data from YouTube
  .venv/bin/python src/refresh.py --analyse   # only redo the analysis, emails and dashboard files

Uses about 2,800 of the 10,000 free YouTube units per day. Re-run it at least every 30 days.
"""

import argparse
import json
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pandas as pd

from collect import classify, parse_duration
from db import ROOT, connect
from resolve_channels import size_tier
from youtube_client import YouTubeClient

MAX_MISSING = 0.08      # more than 8% gone looks like an API problem, so stop without deleting
RUNS = ROOT / "dashboard" / "runs"


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fetch_by_id(yt, endpoint: str, part: str, ids: list[str], extra: dict | None = None) -> dict:
    """Look up items 50 at a time, 8 calls in parallel. Items not returned are asked for once more."""
    found = {}

    def one(chunk):
        return yt._get(endpoint, {"part": part, "id": ",".join(chunk), **(extra or {})}).get("items", [])

    todo = list(dict.fromkeys(ids))
    for _ in range(2):
        chunks = [todo[i:i + 50] for i in range(0, len(todo), 50)]
        with ThreadPoolExecutor(8) as pool:
            for items in pool.map(one, chunks):
                found.update({it["id"]: it for it in items})
        todo = [i for i in todo if i not in found]
        if not todo:
            break
    return found


def guard(name: str, asked: int, got: int):
    print(f"  {name}: {got:,} of {asked:,} still on YouTube ({asked - got:,} gone)")
    if asked and (asked - got) / asked > MAX_MISSING:
        raise SystemExit(f"STOPPED: too many {name} missing. Nothing was changed.")


VIDEO_PARTS = "snippet,contentDetails,statistics,liveStreamingDetails,paidProductPlacementDetails"


def usual_views(yt, channel_id: str, anchor: datetime) -> float | None:
    """A creator's usual views: median of long-form videos published 14-120 days before `anchor`."""
    lo, hi = (anchor - timedelta(days=120)).strftime("%Y-%m-%dT%H:%M:%SZ"), (anchor - timedelta(days=14)).strftime("%Y-%m-%dT%H:%M:%SZ")
    vids = yt.videos(yt.uploads_since(channel_id.replace("UC", "UU", 1), lo))
    views = [int(v.get("statistics", {}).get("viewCount", 0)) for v in vids
             if v["snippet"]["publishedAt"] <= hi and classify(v, parse_duration(v["contentDetails"].get("duration")))[0]]
    return float(pd.Series(views).median()) if len(views) >= 6 else None


def fetch():
    yt, conn, stamp = YouTubeClient(), connect(), now_iso()
    col = lambda sql: [r[0] for r in conn.execute(sql)]  # noqa: E731
    ch_ids, vid_ids = col("SELECT channel_id FROM channels"), col("SELECT video_id FROM videos")
    com_ids = col("SELECT comment_id FROM comments")
    disc = pd.read_sql_query("SELECT * FROM discovery_hits", conn)
    run_files = {p: json.loads(p.read_text()) for p in RUNS.glob("*.json")}
    run_vids = [s["video_id"] for r in run_files.values() for s in r["sponsorships"]]

    # 1. Fetch everything BEFORE changing anything
    print("Asking YouTube for the current version of:")
    channels = fetch_by_id(yt, "channels", "snippet,statistics,contentDetails", ch_ids)
    guard("creators", len(ch_ids), len(channels))
    videos = fetch_by_id(yt, "videos", VIDEO_PARTS, vid_ids)
    guard("videos", len(vid_ids), len(videos))
    comments = fetch_by_id(yt, "comments", "snippet", com_ids, {"textFormat": "plainText"})
    guard("comments", len(com_ids), len(comments))
    others = fetch_by_id(yt, "videos", VIDEO_PARTS, disc.video_id.tolist() + run_vids)
    other_ch = fetch_by_id(yt, "channels", "snippet,statistics", [v["snippet"]["channelId"] for v in others.values()] + disc.channel_id.tolist())
    # usual views for creators found by search (tracked creators are measured in the analysis step)
    jobs = {(c, "disc"): datetime.fromisoformat(disc.found_at.iloc[0]) for c in disc[disc.kept == 1].channel_id.unique()}
    for p, r in run_files.items():
        for s in r["sponsorships"]:
            if s["video_id"] in others:
                jobs[(others[s["video_id"]]["snippet"]["channelId"], p.name)] = datetime.fromisoformat(r["created"])
    with ThreadPoolExecutor(8) as pool:
        usual = dict(zip(jobs, pool.map(lambda k: usual_views(yt, k[0], jobs[k]), jobs)))
    print(f"  plus {len(others)} videos from competitor searches and {len(run_files)} saved live runs")

    # 2. Save in one transaction: all or nothing
    subs = lambda c: int(c["statistics"].get("subscriberCount", 0))  # noqa: E731
    with conn:
        for cid, c in channels.items():
            conn.execute("""UPDATE channels SET name=?, country=?, subscribers=?, size_tier=?, collected_at=?
                            WHERE channel_id=?""", (c["snippet"]["title"], c["snippet"].get("country"), subs(c), size_tier(subs(c)), stamp, cid))
        conn.execute("DELETE FROM video_stats")          # the old counts are the data that expires
        for vid, v in videos.items():
            sn, st = v["snippet"], v.get("statistics", {})
            conn.execute("""UPDATE videos SET title=?, description=?, category_id=?, tags=?, has_paid_product_placement=?, collected_at=?
                            WHERE video_id=?""",
                         (sn["title"], sn.get("description", ""), sn.get("categoryId"), json.dumps(sn.get("tags", [])),
                          int(v.get("paidProductPlacementDetails", {}).get("hasPaidProductPlacement", False)), stamp, vid))
            conn.execute("INSERT INTO video_stats VALUES (?,?,?,?,?)",
                         (vid, stamp, int(st.get("viewCount", 0)), int(st["likeCount"]) if "likeCount" in st else None,
                          int(st["commentCount"]) if "commentCount" in st else None))
        conn.executemany("UPDATE comments SET text=?, like_count=?, collected_at=? WHERE comment_id=?",
                         [(c["snippet"].get("textDisplay", ""), c["snippet"].get("likeCount", 0), stamp, i) for i, c in comments.items()])
        gone_v = [(i,) for i in set(vid_ids) - set(videos)]
        gone_c = [(i,) for i in set(com_ids) - set(comments)]
        for t in ("videos", "video_stats", "comments", "comment_fetch_status", "creator_comment_tagging", "extraction_status",
                  "sponsorships", "sponsor_detection", "sponsor_comments", "video_performance", "competitor_activity"):
            conn.executemany(f"DELETE FROM {t} WHERE video_id=?", gone_v)
        conn.execute("DELETE FROM comments WHERE video_id NOT IN (SELECT video_id FROM videos)")
        for t in ("comments", "sponsor_comments", "comment_labels"):
            conn.executemany(f"DELETE FROM {t} WHERE comment_id=?", gone_c)

        for r in disc.itertuples():
            v, c = others.get(r.video_id), other_ch.get(r.channel_id)
            if not v or not c:
                conn.execute("DELETE FROM discovery_hits WHERE video_id=?", (r.video_id,))
                conn.execute("DELETE FROM competitor_activity WHERE video_id=? AND source='discovered'", (r.video_id,))
                continue
            views = int(v.get("statistics", {}).get("viewCount", 0))
            conn.execute("UPDATE discovery_hits SET title=?, channel=?, views=?, subscribers=? WHERE competitor=? AND video_id=?",
                         (v["snippet"]["title"], c["snippet"]["title"], views, subs(c), r.competitor, r.video_id))
            u = usual.get((r.channel_id, "disc"))
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(v["snippet"]["publishedAt"].replace("Z", "+00:00"))).days
            conn.execute("""UPDATE competitor_activity SET title=?, channel=?, handle=?, subscribers=?, perf_index=?
                            WHERE competitor=? AND video_id=? AND source='discovered'""",
                         (v["snippet"]["title"], c["snippet"]["title"], c["snippet"].get("customUrl", ""), subs(c),
                          views / u if u and age >= 14 else None, r.competitor, r.video_id))
        conn.execute("""INSERT INTO collection_runs (started_at, finished_at, window_days, channels, videos, comments, quota_units, notes)
                        VALUES (?,?,?,?,?,?,?,?)""", (stamp, now_iso(), 182, len(channels), len(videos), len(comments), yt.units_used, "refresh"))
    conn.execute("VACUUM")                               # really remove deleted text from the file

    for p, r in run_files.items():
        refresh_run(p, r, others, other_ch, usual)
    refresh_files(conn)
    print(f"Done. YouTube units used: {yt.units_used:,} of 10,000 free per day. Claude calls: 0")


def refresh_run(path, r, others, other_ch, usual):
    """Update a saved live run (dashboard/runs/*.json) the same way."""
    size = lambda n: f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n / 1e3:.0f}k"  # noqa: E731
    rows = []
    for s in r["sponsorships"]:
        v = others.get(s["video_id"])
        c = other_ch.get(v["snippet"]["channelId"]) if v else None
        if not c:
            continue
        u = usual.get((v["snippet"]["channelId"], path.name))
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(v["snippet"]["publishedAt"].replace("Z", "+00:00"))).days
        rows.append({**s, "title": v["snippet"]["title"], "creator": c["snippet"]["title"], "handle": c["snippet"].get("customUrl", ""),
                     "subscribers": int(c["statistics"].get("subscriberCount", 0)),
                     "views_vs_usual": round(int(v["statistics"].get("viewCount", 0)) / u, 2) if u and age >= 14 else None})
    r["sponsorships"], r["refreshed"] = rows, now_iso()
    for s in r["summary"]:
        mine = [x for x in rows if x["competitor"] == s["competitor"]]
        if not mine:
            s["creators"] = 0
            continue
        fair = pd.Series([x["views_vs_usual"] for x in mine if x["unbiased_sample"] and x["views_vs_usual"] is not None], dtype=float)
        s.update({"creators": len({x["creator"] for x in mine}), "videos": len(mine),
                  "paid": sum(x["deal_type"] == "sponsored" for x in mine), "affiliate": sum(x["deal_type"] != "sponsored" for x in mine),
                  "size_range": f"{size(min(x['subscribers'] for x in mine))}–{size(max(x['subscribers'] for x in mine))}",
                  "views_sample": len(fair), "views_vs_usual": round(float(fair.median()), 2) if len(fair) >= 3 else None})
    path.write_text(json.dumps(r, indent=1, ensure_ascii=False))


def refresh_files(conn):
    """Small side files that also hold video titles or comment text."""
    titles = dict(conn.execute("SELECT video_id, title FROM videos").fetchall())
    texts = dict(conn.execute("SELECT comment_id, text FROM comments").fetchall())
    ev = ROOT / "data" / "raw" / "eval"
    for p in [ev / "hand_label_sample.csv", ev / "holdout_sample.csv", ev / "extraction_check.csv", ROOT / "evaluation" / "watch_checklist.csv"]:
        if p.exists():
            d = pd.read_csv(p, dtype=str)
            vid = d.video_id if "video_id" in d else d.link.str.split("v=").str[1]
            d["title"] = vid.map(titles)
            d.dropna(subset=["title"]).to_csv(p, index=False)
    p = ev / "comment_label_check.csv"
    if p.exists():
        d = pd.read_csv(p, dtype=str)
        d["text"] = d.comment_id.map(texts)
        d.dropna(subset=["text"]).to_csv(p, index=False)
    p = ROOT / "data" / "raw" / "channels.csv"
    if p.exists():
        d = pd.read_csv(p)
        now = {r["channel_id"]: r for r in conn.execute("SELECT channel_id, name, subscribers, size_tier FROM channels")}
        for col in ("name", "subscribers", "size_tier"):
            d[col] = d.channel_id.map(lambda c, col=col: now[c][col] if c in now else None)
        d.drop(columns=["total_videos"], errors="ignore").to_csv(p, index=False)


def update_competitors():
    """Copy the freshly measured results of tracked creators into the competitor tables and re-total them."""
    conn = connect()
    with conn:
        conn.execute("""UPDATE competitor_activity SET
            title=(SELECT title FROM videos v WHERE v.video_id=competitor_activity.video_id),
            channel=(SELECT name FROM channels c WHERE c.channel_id=competitor_activity.channel_id),
            subscribers=(SELECT subscribers FROM channels c WHERE c.channel_id=competitor_activity.channel_id),
            perf_index=(SELECT perf_index FROM video_performance p WHERE p.video_id=competitor_activity.video_id)
            WHERE source='tracked'""")
        a = pd.read_sql_query("SELECT * FROM competitor_activity", conn)
        cr = a.groupby(["channel_id", "channel", "handle", "subscribers", "niche", "source"]).agg(
            competitors=("competitor", lambda s: ", ".join(sorted(set(s)))), videos=("video_id", "nunique"),
            deal_types=("deal_type", lambda s: ", ".join(sorted(set(s)))), last_seen=("published", "max"),
            median_perf=("perf_index", "median"), n_comments=("n_comments", "sum"), pos=("pos", "sum"), neg=("neg", "sum")).reset_index()
        cr.to_sql("competitor_creators", conn, if_exists="replace", index=False)


def analyse():
    def run(*names):
        for n in names:
            r = subprocess.run([sys.executable, str(ROOT / "src" / f"{n}.py")], capture_output=True, text=True, cwd=ROOT)
            print(f"  {'✓' if r.returncode == 0 else '✗'} {n}")
            if r.returncode:
                raise SystemExit(r.stderr[-1500:])
    run("detect_sponsors", "find_sponsor_comments", "analysis_performance", "analysis_competitors", "scorecard")
    update_competitors()
    run("recommend")
    from report_summary import check, facts                # numbers only; the AI-written text is not regenerated
    f = facts()
    (ROOT / "outputs" / "report_facts.json").write_text(json.dumps(f, indent=2))
    s = json.loads((ROOT / "outputs" / "report_summary.json").read_text())
    bad = check(s, f)
    print(f"  {'!' if bad else '✓'} report text vs new numbers: {sorted(bad) or 'all match'}")
    run("report_charts", "digest_charts", "build_report", "build_digest", "export_dashboard")
    shutil.copy(ROOT / "outputs" / "digest_preview.html", ROOT / "dashboard" / "digest.html")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--analyse", action="store_true")
    a = ap.parse_args()
    if a.fetch or not a.analyse:
        fetch()
    if a.analyse or not a.fetch:
        analyse()

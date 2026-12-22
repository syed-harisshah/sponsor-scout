"""One command to bring everything up to date: new videos, new sponsors, new comments, every tab and the email.

  .venv/bin/python src/update.py          # collects for free, shows the AI cost, asks before spending
  .venv/bin/python src/update.py --yes    # same, without the question (or: continue after saying yes)
  .venv/bin/python src/update.py --estimate   # stop after showing the cost

What happens:
  1. FREE  back up the database, drop videos older than 6 months, refresh what we have, collect new uploads
  2. ASK   show how many videos need AI and what it should cost
  3. PAID  Claude reads the new sponsors and comments, and re-checks who competitors sponsor
  4. FREE  recalculate every score, rebuild the site files and the email, show what changed

Nothing is published: check the result, then commit and push. If it stops halfway, run it again and it
continues where it was. AI batches that were already sent are picked up, never paid for twice.
"""

import argparse
import json
import re
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

import anthropic

import clean_brands
import extract_sponsors
import label_comments
import refresh
from db import DB_PATH, ROOT, connect

RAW = ROOT / "data" / "raw"
STATE, BACKUP = RAW / "update_state.json", RAW / "backup_before_update.db"
WINDOW_DAYS = 182
YOUNG_DAYS = 14                      # videos this new when last collected get their comments fetched again
BATCH_PRICE = (0.05, 0.25)           # US$ per million tokens in / out: Claude Haiku 5.5, batch price
SMALL_CALLS = 0.03                   # allowance for the live checks: competitors, niches, report text
COMMENT_COST = 0.16 / 2489           # measured on the first full run (docs/build-log.md, Step 5)
MAX_COST = 2.0
VIDEO_TABLES = ("video_stats", "comments", "comment_fetch_status", "creator_comment_tagging", "extraction_status",
                "sponsorships", "sponsor_detection", "sponsor_comments", "video_performance")


def iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def step(name: str, *args: str):
    print(f"\n▶ {name}", flush=True)
    r = subprocess.run([sys.executable, str(ROOT / "src" / f"{name}.py"), *args], cwd=ROOT)
    if r.returncode:
        raise SystemExit(f"STOPPED at {name}. Fix the problem above, then run update.py again.")


def snapshot() -> dict:
    """The headline results on the site right now, to compare before and after."""
    text = (ROOT / "dashboard" / "data.js").read_text()
    d = json.loads(text[text.index("=") + 1:].rstrip().rstrip(";"))
    f = d["overview"]["facts"]
    free = sorted((c for c in d["creators"] if c["status"] == "Available"), key=lambda c: (-(c["fit"] or 0), -c["subscribers"]))
    return {"Videos in the 6-month window": f["dataset"]["long_form_videos"],
            "Videos with a sponsor": f"{f['sponsorship_rate']['pct_sponsored']}%",
            "Whole-video ads vs usual views": f"{f['view_effect_vs_unsponsored']['dedicated_video_pct']}%",
            "Short ads vs usual views": f"{f['view_effect_vs_unsponsored']['ad_segment_pct']}%",
            "Named a sponsor, box not ticked": f"{f['sponsorship_rate']['named_sponsor_but_paid_box_not_ticked_pct']}%",
            "Sponsor brands": f["sponsors"]["brands"],
            "Creators available": len(free),
            "Top 3": ", ".join(f"{c['name']} ({c['fit']})" for c in free[:3])}


# ---------- 1. free: collect ----------
def drop_old(conn, since: str) -> int:
    """Keep a rolling 6 months, so '6 months' stays true and we don't store YouTube data we no longer use."""
    old = [(r[0],) for r in conn.execute("SELECT video_id FROM videos WHERE published_at < ?", (since,))]
    with conn:
        conn.executemany("""DELETE FROM comment_labels WHERE comment_id IN
                            (SELECT comment_id FROM comments WHERE video_id = ?)""", old)
        for t in VIDEO_TABLES:
            conn.executemany(f"DELETE FROM {t} WHERE video_id = ?", old)
        conn.executemany("DELETE FROM competitor_activity WHERE video_id = ? AND source = 'tracked'", old)
        conn.executemany("DELETE FROM videos WHERE video_id = ?", old)
    return len(old)


def reopen_young(conn) -> int:
    """Comments were collected once per video. Videos that were brand new then have more to say now."""
    last = conn.execute("SELECT MAX(published_at) FROM videos").fetchone()[0]
    cut = iso(datetime.fromisoformat(last.replace("Z", "+00:00")) - timedelta(days=YOUNG_DAYS))
    ids = [(r[0],) for r in conn.execute("SELECT video_id FROM videos WHERE included = 1 AND published_at >= ?", (cut,))]
    with conn:
        conn.executemany("DELETE FROM comment_fetch_status WHERE video_id = ?", ids)
        conn.executemany("DELETE FROM creator_comment_tagging WHERE video_id = ?", ids)
    return len(ids)


def collect(state: dict | None) -> dict:
    conn, now = connect(), datetime.now(timezone.utc)

    def done(stage: str):
        state["stage"] = stage
        STATE.write_text(json.dumps(state, indent=1))

    if state is None:                    # a restart keeps the original backup and "before" numbers
        with sqlite3.connect(BACKUP) as b:
            conn.backup(b)
        print(f"Backed up the database to {BACKUP.relative_to(ROOT)}")
        state = {"before": snapshot(), "started": iso(now)}
        done("backed up")
    if state["stage"] == "backed up":
        print(f"Dropped {drop_old(conn, iso(now - timedelta(days=WINDOW_DAYS)))} uploads older than 6 months")
        print("\n▶ refresh what we already have", flush=True)
        refresh.fetch()
        done("refreshed")
    if state["stage"] == "refreshed":
        print(f"\nFetching comments again for {reopen_young(conn)} videos that were very new last time")
        done("reopened")
    step("collect", "--window-days", str(WINDOW_DAYS), "--no-comments")
    step("tag_creator_comments")         # comments for new and reopened videos, marking the creator's own
    step("detect_sponsors")
    with sqlite3.connect(BACKUP) as b:
        known = {r[0] for r in b.execute("SELECT video_id FROM videos")}
    state["new_videos"] = sum(r[0] not in known for r in conn.execute("SELECT video_id FROM videos WHERE included = 1"))
    done("collected")
    return state


# ---------- 2. ask ----------
def videos_to_read(conn):
    v = extract_sponsors.load_videos(conn)
    done = {r[0] for r in conn.execute("SELECT video_id FROM extraction_status WHERE status = 'ok'")}
    return v[~v.video_id.isin(done)]


def comments_to_read(conn):
    c = label_comments.load(conn)
    done = {r[0] for r in conn.execute("SELECT comment_id FROM comment_labels")}
    return c[~c.comment_id.isin(done)]


def estimate(conn) -> tuple[int, int, float]:
    videos = len(videos_to_read(conn))
    tin, tout, n = conn.execute("""SELECT AVG(input_tokens), AVG(output_tokens), COUNT(*) FROM extraction_status
                                   WHERE input_tokens > 0""").fetchone()
    # The sponsor names aren't known yet, so expect as many sponsor comments per video as before
    per_video = conn.execute("SELECT COUNT(*) FROM comment_labels").fetchone()[0] / max(n, 1)
    young = conn.execute("""SELECT COUNT(*) FROM sponsor_detection d WHERE is_sponsored = 1 AND video_id IN
                            (SELECT video_id FROM creator_comment_tagging WHERE tagged_at >= ?)""",
                         (json.loads(STATE.read_text())["started"][:10],)).fetchone()[0]
    comments = round(per_video * max(videos, young))
    cost = videos * (tin * BATCH_PRICE[0] + tout * BATCH_PRICE[1]) / 1e6 + comments * COMMENT_COST + SMALL_CALLS
    return videos, comments, cost


# ---------- 3. paid: Claude ----------
def run_batch(client, name: str, requests: list, on_ok):
    """Send requests at half price, wait, save. A batch that was already sent is picked up, not sent again."""
    pending = RAW / f"{name}_pending.txt"
    if pending.exists():
        batch_id = pending.read_text().strip()
        print(f"Picking up the {name} batch that was already sent")
    elif requests:
        batch_id = client.messages.batches.create(requests=requests).id
        pending.write_text(batch_id)
        print(f"Sent {len(requests)} {name} to Claude")
    else:
        print(f"No new {name}")
        return
    for i in range(240):                                        # up to an hour
        b = client.messages.batches.retrieve(batch_id)
        if b.processing_status == "ended":
            break
        if i % 8 == 0:
            print(f"  waiting for Claude… {b.request_counts.processing} left", flush=True)
        time.sleep(15)
    else:
        raise SystemExit("Claude is still working on it. Run update.py --yes later to continue.")
    tin = tout = failed = 0
    for r in client.messages.batches.results(batch_id):
        if r.result.type == "succeeded" and r.result.message.stop_reason == "end_turn":
            m = r.result.message
            on_ok(r.custom_id, json.loads(next(x.text for x in m.content if x.type == "text")), m.usage)
            tin, tout = tin + m.usage.input_tokens, tout + m.usage.output_tokens
        else:
            failed += 1
    pending.unlink()
    cost = (tin * BATCH_PRICE[0] + tout * BATCH_PRICE[1]) / 1e6
    state = json.loads(STATE.read_text())                       # remembered, in case the run is resumed
    state["spent"] = state.get("spent", 0) + cost
    STATE.write_text(json.dumps(state, indent=1))
    print(f"  saved, {failed} failed (tried again next time), US${cost:.3f}")


def self_named(conn) -> list[str]:
    """Sponsors named after the creator: their own product, or an advertiser hidden behind their short link."""
    out = []
    for r in conn.execute("""SELECT DISTINCT c.name, c.handle, s.brand, v.video_id FROM sponsorships s JOIN videos v USING(video_id)
                             JOIN channels c USING(channel_id) WHERE s.role = 'video_sponsor'"""):
        brand = clean_brands.key(r["brand"])
        names = [re.sub(r"[^a-z0-9]", "", r[k].lower()) for k in ("name", "handle")]
        if len(brand) >= 4 and any(brand in n or n in brand for n in names):
            out.append(f"{r['name']} ← \"{r['brand']}\"  https://www.youtube.com/watch?v={r['video_id']}")
    return out


def read_with_claude(conn):
    client = anthropic.Anthropic()
    extract_sponsors.setup_tables(conn)
    todo = videos_to_read(conn)

    def save_video(vid, data, usage):
        extract_sponsors.save(conn, vid, data, usage)
    run_batch(client, "videos", [{"custom_id": r.video_id, "params": extract_sponsors.params_for(r)}
                                 for r in todo.itertuples()], save_video)
    conn.commit()
    step("clean_brands")
    step("detect_sponsors")                 # again: drops videos that only promote the creator's own product
    step("find_sponsor_comments")

    todo = comments_to_read(conn)
    ids = {c[:64]: c for c in label_comments.load(conn).comment_id}

    def save_comment(cid, data, _):
        if cid in ids:
            label_comments.save(conn, ids[cid], data)
    run_batch(client, "comments", [{"custom_id": r.comment_id[:64], "params": label_comments.params_for(r)}
                                   for r in todo.itertuples()], save_comment)
    conn.commit()
    step("analysis_performance")            # views vs usual, needed for the competitor results
    step("discover_creators")
    step("competitor_intel")


# ---------- 4. free: rebuild ----------
def rebuild(state: dict, conn):
    print("\n▶ recalculate everything", flush=True)
    refresh.analyse()
    step("report_summary")
    step("build_report")
    after = snapshot()
    print(f"\n{'=' * 70}\nDONE. {state['new_videos']} new full-length videos. Batches cost US${json.loads(STATE.read_text()).get('spent', 0):.3f}, plus a few small checks.\n")
    for k, v in state["before"].items():
        print(f"  {k:<34} {v}  →  {after[k]}" if v != after[k] else f"  {k:<34} {v}  (same)")
    if odd := self_named(conn):
        print("\nCheck these by hand. The sponsor has the creator's name, so it's their own product or a hidden advertiser")
        print("(fix the name in config/brand_aliases.yaml, then run clean_brands.py and refresh.py --analyse):")
        print("\n".join(f"  {x}" for x in odd))
    print("\nNothing is published yet. Look at the site first, then commit and push.")
    STATE.unlink()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true", help="spend the estimated amount without asking")
    ap.add_argument("--estimate", action="store_true", help="collect, show the cost and stop")
    ap.add_argument("--max-cost", type=float, default=MAX_COST, help="never start if the estimate is above this (US$)")
    a = ap.parse_args()

    state = None
    if STATE.exists():
        state = json.loads(STATE.read_text())
        print(f"Continuing the update started {state['started'][:16].replace('T', ' ')} UTC")
    if state is None or state["stage"] != "collected":
        state = collect(state)
    conn = connect()
    videos, comments, cost = estimate(conn)
    print(f"\n{'=' * 70}\n{state['new_videos']} new full-length videos collected.\n"
          f"Claude needs to read about {videos} sponsored videos and {comments} comments: about US${cost:.2f}.")
    if cost > a.max_cost:
        raise SystemExit(f"That's above the US${a.max_cost:.2f} limit, so nothing was spent. Use --max-cost to raise it.")
    if a.estimate:
        return print("Nothing was spent. To continue: .venv/bin/python src/update.py --yes")
    if not a.yes and not (sys.stdin.isatty() and input("Go ahead? (y/n) ").strip().lower() in ("y", "yes")):
        return print("Nothing was spent. To continue: .venv/bin/python src/update.py --yes")
    read_with_claude(conn)
    rebuild(state, conn)


if __name__ == "__main__":
    main()

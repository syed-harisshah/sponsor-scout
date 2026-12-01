"""Competitor intelligence for the client: every competitor sponsorship we can see, and how it went.

Sources (combined, one row per competitor video):
  - tracked:     competitor sponsorships among our 42 creators (Steps 3-5 already measured them)
  - discovered:  competitor sponsorships found by discover_creators.py (measured here)

For each competitor video:
  performance = views ÷ that creator's usual (median of their long-form videos, 14+ days old)
                → "too new" if the video is under 14 days old
  sentiment   = viewer comments about the sponsor/ad, labelled by Claude (same labels as Step 5)
For each creator:  niche (what kind of creator), size, deal type.

Saved to the database: competitor_activity (per video), competitor_creators (per creator).
Run:  .venv/bin/python src/competitor_intel.py
"""

import json
import re
from datetime import datetime, timedelta, timezone

import anthropic
import pandas as pd
import yaml
from dotenv import load_dotenv

from collect import classify, parse_duration
from db import ROOT, connect
from find_sponsor_comments import SPONSOR_TALK
from label_comments import SCHEMA as LABEL_SCHEMA, SYSTEM as LABEL_SYSTEM
from youtube_client import CommentsDisabled, YouTubeClient

load_dotenv()
MODEL = "claude-haiku-5-5"
NICHES = ["AI & tech news", "Productivity & work", "Business & careers", "Software development",
          "Consumer tech reviews", "Education & study", "Other"]
SEG_TO_NICHE = {"ai": "AI & tech news", "productivity": "Productivity & work",
                "developer": "Software development", "consumer_tech": "Consumer tech reviews"}
NICHE_SCHEMA = {"type": "object", "properties": {"niche": {"type": "string", "enum": NICHES}},
                "required": ["niche"], "additionalProperties": False}


def ask(client, system, content, schema, effort="low"):
    msg = client.messages.create(model=MODEL, max_tokens=1500, system=system, messages=[{"role": "user", "content": content}],
                                 output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}})
    return json.loads(next(b.text for b in msg.content if b.type == "text"))


def main():
    cfg = yaml.safe_load((ROOT / "config" / "client.yaml").read_text())
    comps = cfg["competitors"]
    yt, claude, conn = YouTubeClient(), anthropic.Anthropic(), connect()
    now = datetime.now(timezone.utc)

    # --- tracked creators: already measured -------------------------------------------------
    tracked = pd.read_sql_query(f"""
        SELECT s.brand AS competitor, s.video_id, c.channel_id, c.name AS channel, c.handle, c.subscribers, c.segment,
               date(v.published_at) AS published, v.title, vp.perf_index
        FROM sponsorships s JOIN videos v USING(video_id) JOIN channels c USING(channel_id)
        LEFT JOIN video_performance vp USING(video_id)
        WHERE s.role = 'video_sponsor' AND s.brand IN ({",".join("?" * len(comps))})""", conn, params=comps)
    tracked["source"], tracked["deal_type"] = "tracked", "sponsored"
    tracked["niche"] = tracked.segment.map(SEG_TO_NICHE)
    lab = pd.read_sql_query("""SELECT s.video_id, l.tone FROM comment_labels l JOIN sponsor_comments s USING(comment_id)
                               WHERE l.about <> 'not_about_sponsor'""", conn)

    # --- discovered creators: measure now ---------------------------------------------------
    disc = pd.read_sql_query("SELECT * FROM discovery_hits WHERE kept = 1", conn)
    disc = disc[~disc.channel_id.isin(tracked.channel_id)]          # already covered by tracked data
    rows, labels = [], []
    for ch_id, g in disc.groupby("channel_id"):
        ch = yt.channels_by_ids([ch_id])[0]
        uploads = yt.uploads_since(ch_id.replace("UC", "UU", 1), (now - timedelta(days=120)).strftime("%Y-%m-%dT%H:%M:%SZ"))
        vids = yt.videos(uploads)
        base = [int(v["statistics"].get("viewCount", 0)) for v in vids
                if classify(v, parse_duration(v["contentDetails"].get("duration")))[0]
                and (now - datetime.fromisoformat(v["snippet"]["publishedAt"].replace("Z", "+00:00"))).days >= 14]
        usual = pd.Series(base).median() if len(base) >= 6 else None
        recent_titles = "\n".join(v["snippet"]["title"] for v in vids[:10])
        niche = ask(claude, "Classify this YouTube channel into one niche.", f"CHANNEL: {ch['snippet']['title']}\n"
                    f"ABOUT: {ch['snippet'].get('description', '')[:600]}\nRECENT VIDEOS:\n{recent_titles}", NICHE_SCHEMA)["niche"]
        for r in g.drop_duplicates("video_id").itertuples():
            age = (now - datetime.fromisoformat(r.published + "T00:00:00+00:00")).days
            rows.append({"competitor": r.competitor, "video_id": r.video_id, "channel_id": ch_id, "channel": r.channel,
                         "handle": ch["snippet"].get("customUrl", ""), "subscribers": r.subscribers, "segment": None,
                         "published": r.published, "title": r.title, "source": "discovered", "deal_type": r.deal_type,
                         "niche": niche, "perf_index": (r.views / usual) if usual and age >= 14 else None})
            # comments about the sponsor on this video
            try:
                items = yt.top_comments(r.video_id)
            except (CommentsDisabled, RuntimeError):
                items = []
            name = re.compile(rf"(?i)(?<!\w){re.escape(r.competitor.split('.')[0])}(?!\w)")
            for it in items:
                c = it["snippet"]["topLevelComment"]
                if c["snippet"].get("authorChannelId", {}).get("value") == ch_id:
                    continue
                text = c["snippet"].get("textDisplay", "")
                if name.search(text) or SPONSOR_TALK.search(text):
                    lab_ = ask(claude, LABEL_SYSTEM, f"VIDEO TITLE: {r.title}\nSPONSOR(S): {r.competitor}\nCOMMENT: {text[:1500]}",
                               LABEL_SCHEMA)
                    if lab_["about"] != "not_about_sponsor":
                        labels.append({"video_id": r.video_id, "tone": lab_["tone"]})

    allv = pd.concat([tracked, pd.DataFrame(rows)], ignore_index=True)
    tones = pd.concat([lab, pd.DataFrame(labels, columns=["video_id", "tone"])])
    t = tones.groupby("video_id").tone.agg(n_comments="size", pos=lambda s: (s == "positive").sum(),
                                           neg=lambda s: (s == "negative").sum())
    allv = allv.merge(t, left_on="video_id", right_index=True, how="left").fillna({"n_comments": 0, "pos": 0, "neg": 0})
    allv.drop(columns=["segment"]).to_sql("competitor_activity", conn, if_exists="replace", index=False)

    cr = allv.groupby(["channel_id", "channel", "handle", "subscribers", "niche", "source"]).agg(
        competitors=("competitor", lambda s: ", ".join(sorted(set(s)))), videos=("video_id", "nunique"),
        deal_types=("deal_type", lambda s: ", ".join(sorted(set(s)))), last_seen=("published", "max"),
        median_perf=("perf_index", "median"), n_comments=("n_comments", "sum"), pos=("pos", "sum"),
        neg=("neg", "sum")).reset_index()
    cr.to_sql("competitor_creators", conn, if_exists="replace", index=False)
    conn.commit()

    print(f"Competitor videos: {len(allv)} ({(allv.source == 'tracked').sum()} tracked, "
          f"{(allv.source == 'discovered').sum()} discovered) · creators: {len(cr)} · sponsor comments labelled: {len(labels)}")
    print(f"YouTube quota: {yt.units_used}\n")
    show = cr.assign(perf=cr.median_perf.round(2), sentiment=cr.apply(
        lambda r: f"{r.pos:.0f}+ / {r.neg:.0f}-" if r.n_comments else "no comments yet", axis=1))
    print(show.sort_values("videos", ascending=False)[["channel", "subscribers", "niche", "competitors", "videos",
                                                       "deal_types", "perf", "sentiment", "source"]].to_string(index=False))


if __name__ == "__main__":
    main()

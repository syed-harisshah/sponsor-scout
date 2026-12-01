"""Weekly digest: what changed THIS WEEK for one client, in about 2 minutes of reading.

"This week" = the last 7 days of collected data, compared with the 4 weeks before.
For the demo the data ends on 29 Nov 2026, so this week = 23-29 Nov.

Sections (each answers a decision the client makes):
  1. Market pulse        is sponsorship activity rising? are deals getting aggressive?
  2. Competitor moves    which brands in MY category sponsored whom, in what format, with what offer
  3. Creators to watch   who just got taken by a rival; who on my shortlist is still open
  4. Audience pulse      how viewers reacted to this week's sponsor reads

Run:  .venv/bin/python src/weekly_digest.py   → outputs/weekly_facts.json
"""

import json
import re
from datetime import date, timedelta

import pandas as pd
import yaml

from db import ROOT, connect

SEG = {"consumer_tech": "Consumer tech", "developer": "Developer", "ai": "AI", "productivity": "Productivity"}
CAT = {"ai_tool": "AI tool", "dev_tool": "Dev tool", "consumer_hardware": "Hardware", "hosting_cloud": "Hosting / cloud",
       "productivity_saas": "Productivity SaaS", "learning": "Learning", "vpn_security": "VPN / security",
       "finance": "Finance", "gaming_entertainment": "Gaming", "lifestyle_other": "Lifestyle / other", "unknown": "Unknown"}
OFFER = {"percent_off": "% off", "promo_code": "promo code", "free_trial": "free trial", "free_credits": "free credits",
         "free_download_or_plan": "free plan", "money_off": "$ off", "giveaway": "giveaway", "limited_time": "limited time"}


def offer_text(types_json: str, discount: str) -> str:
    types = [OFFER[t] for t in json.loads(types_json) if t in OFFER and t != "limited_time"]
    if discount and len(discount) <= 40:
        return discount
    return ", ".join(types) or "no deal stated"


def main():
    cfg = yaml.safe_load((ROOT / "config" / "scoring.yaml").read_text())
    my_cat = cfg["client"]["sponsor_category"]
    conn = connect()

    end = date.fromisoformat(conn.execute("SELECT MAX(date(published_at)) FROM videos").fetchone()[0])
    start, prev_start = end - timedelta(days=6), end - timedelta(days=34)

    v = pd.read_sql_query("""SELECT v.video_id, date(v.published_at) d, v.title, c.handle, c.segment, d.is_sponsored
                             FROM videos v JOIN channels c USING(channel_id) JOIN sponsor_detection d USING(video_id)
                             WHERE v.included = 1""", conn)
    v["d"] = pd.to_datetime(v.d).dt.date
    v["period"] = v.d.map(lambda x: "week" if x >= start else "prev" if x >= prev_start else "older")
    sp = pd.read_sql_query("""SELECT s.video_id, s.brand, s.brand_raw, s.category, s.offer_types, s.discount_text
                              FROM sponsorships s WHERE s.role = 'video_sponsor'""", conn).merge(v, on="video_id")

    # 1. Market pulse
    def rate(p):
        x = v[v.period == p]
        return round(100 * x.is_sponsored.mean()), len(x)
    week_rate, week_n = rate("week")
    prev_rate, _ = rate("prev")
    lt = sp.assign(limited=sp.offer_types.str.contains("limited_time"))
    pulse = {
        "week": f"{start:%-d %b} – {end:%-d %b %Y}",
        "long_form_videos_this_week": week_n,
        "pct_sponsored_this_week": week_rate, "pct_sponsored_prev_4_weeks": prev_rate,
        "brands_active_this_week": int(sp[sp.period == "week"].brand.nunique()),
        "brands_active_per_week_prev_4_weeks": round(sp[sp.period == "prev"].brand.nunique() / 4),
        "pct_deals_limited_time_this_week": round(100 * lt[lt.period == "week"].limited.mean()),
        "pct_deals_limited_time_prev_4_weeks": round(100 * lt[lt.period == "prev"].limited.mean()),
    }

    # 2. Competitor moves in the client's category
    first_pair = sp.groupby(["brand", "handle"]).d.min()
    first_brand = sp.groupby("brand").d.min()
    moves = []
    for r in sp[(sp.period == "week") & (sp.category == my_cat)].sort_values("d").itertuples():
        names = {r.brand, r.brand_raw}
        dedicated = any(re.search(rf"(?i)(?<!\w){re.escape(n)}(?!\w)", r.title) for n in names if len(n) >= 3)
        tag = ("new brand" if first_brand[r.brand] >= start else
               "new creator for this brand" if first_pair[(r.brand, r.handle)] >= start else "repeat")
        moves.append({"date": f"{r.d:%a %-d %b}", "brand": r.brand, "creator": r.handle, "segment": SEG[r.segment],
                      "format": "Dedicated video" if dedicated else "Ad segment",
                      "offer": offer_text(r.offer_types, r.discount_text), "status": tag})

    # 3. Creators to watch
    sl = pd.read_csv(ROOT / "outputs" / "tables" / "shortlist_ai_productivity_app.csv")
    rec = sl[sl.evidence == "Recommended"]
    rival_30d = sp[(sp.category == my_cat) & (sp.d >= end - timedelta(days=29))]
    open_now = [{"creator": r.handle, "segment": SEG[r.segment], "score": int(r.score_balanced),
                 "last_ai_tool_sponsor": (lambda x: f"{x:%-d %b}" if pd.notna(x) else "none in 6 months")(
                     sp[(sp.category == my_cat) & (sp.handle == r.handle)].d.max())}
                for r in rec.itertuples() if r.handle not in set(rival_30d.handle)][:4]
    taken = []
    for h, g in sp[(sp.period == "week") & (sp.category == my_cat)].groupby("handle"):
        before = sp[(sp.category == my_cat) & (sp.handle == h) & (sp.period == "prev")]
        if before.empty:
            taken.append({"creator": h, "by": ", ".join(sorted(g.brand.unique()))})

    # 4. Audience pulse on this week's sponsored videos
    cm = pd.read_sql_query("""SELECT s.video_id, l.tone, l.reaction, c.text FROM comment_labels l
                              JOIN sponsor_comments s USING(comment_id) JOIN comments c USING(comment_id)
                              WHERE l.about <> 'not_about_sponsor'""", conn).merge(v[["video_id", "period", "handle"]])
    wk = cm[cm.period == "week"]
    sp_week = sp[sp.period == "week"][["video_id", "brand"]].drop_duplicates("video_id")
    by_brand = wk.merge(sp_week, on="video_id").groupby("brand").agg(
        n=("tone", "size"), neg=("tone", lambda s: round(100 * (s == "negative").mean())),
        pos=("tone", lambda s: round(100 * (s == "positive").mean())))
    by_brand = by_brand[by_brand.n >= 5]
    audience = {
        "sponsor_comments_this_week": len(wk),
        "pct_positive": round(100 * (wk.tone == "positive").mean()) if len(wk) else None,
        "pct_negative": round(100 * (wk.tone == "negative").mean()) if len(wk) else None,
        "top_reaction": wk.reaction.value_counts().index[0] if len(wk) else None,
        "best_received": (by_brand.sort_values("pos", ascending=False).head(1).reset_index()
                          .to_dict("records") or [None])[0],
        "worst_received": (by_brand.sort_values("neg", ascending=False).head(1).reset_index()
                           .to_dict("records") or [None])[0],
        "note": "comments on this week's videos are still coming in; early read only",
    }

    facts = {"client": cfg["client"]["name"], "client_category": CAT[my_cat], "market_pulse": pulse,
             "competitor_moves": moves, "creators_newly_taken_by_rivals": taken,
             "shortlist_creators_still_open": open_now, "audience_pulse": audience,
             "benchmark_reminder": {"ad_segment_view_change_pct": -6, "dedicated_video_view_change_pct": -43}}
    (ROOT / "outputs" / "weekly_facts.json").write_text(json.dumps(facts, indent=2, default=str))
    print(json.dumps(facts, indent=2, default=str))


if __name__ == "__main__":
    main()

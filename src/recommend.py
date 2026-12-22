"""Who should the client contact? Plain, explainable rules on top of everything measured so far.

1. Learn from competitors: which NICHES do they sponsor, and do those videos hold their usual views?
2. Candidates = our tracked creators in those niches + discovered creators.
3. Remove creators a competitor sponsored in the last 60 days (likely busy or under exclusivity).
4. Rank: tracked creators by the shortlist score (reach, engagement, reception, ad tolerance,
   availability, consistency); discovered creators by how their competitor video performed.
5. Every pick gets a one-line, human reason.

Also produces the competitor summary and one "watch out" item for the digest.
Run:  .venv/bin/python src/recommend.py   → outputs/client_brief.json
"""

import json
import re
from datetime import date, timedelta

import pandas as pd
import yaml

from db import ROOT, connect

SEG_TO_NICHE = {"ai": "AI & tech news", "productivity": "Productivity & work",
                "developer": "Software development", "consumer_tech": "Consumer tech reviews"}
RECENT_DAYS = 60


def size(n: int) -> str:
    return f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n / 1e3:.0f}k"


def main():
    cfg = yaml.safe_load((ROOT / "config" / "client.yaml").read_text())
    conn = connect()
    end = date.fromisoformat(conn.execute("SELECT MAX(date(published_at)) FROM videos").fetchone()[0])
    act = pd.read_sql_query("SELECT * FROM competitor_activity", conn)
    act["published"] = pd.to_datetime(act.published).dt.date

    # Offers each competitor uses (tracked videos have extracted offers; discovered ones have the proof line)
    off = pd.read_sql_query("SELECT brand, offer_types, discount_text FROM sponsorships WHERE role='video_sponsor'", conn)
    proofs = pd.read_sql_query("SELECT competitor, proof FROM discovery_hits WHERE kept = 1", conn)
    names = {"free_trial": "free trial", "percent_off": "% off", "promo_code": "promo code",
             "free_credits": "free credits", "free_download_or_plan": "free plan", "money_off": "$ off"}

    def offers_for(comp):
        types = [x for v in off[off.brand == comp].offer_types for x in json.loads(v) if x in names]
        text = " ".join(proofs[proofs.competitor == comp].proof).lower()
        types += ["free_trial"] * len(re.findall(r"free (?:month|trial|for \d+ days)|first month|months? free|\d+ days free|for free", text))
        types += ["percent_off"] * len(re.findall(r"\d+% off|% discount", text))
        if not types:
            return "no deal stated"
        counts = pd.Series(types).value_counts()
        return ", ".join(f"{names[k]} ({v})" for k, v in counts.head(3).items())

    # 1. What competitors do
    summary = []
    for comp in cfg["competitors"]:
        a = act[act.competitor == comp]
        if a.empty:
            summary.append({"competitor": comp, "creators": 0, "line": "no YouTube sponsorships found"})
            continue
        niches = a.drop_duplicates("channel_id").niche.value_counts()
        perf = a.perf_index.dropna()
        deal = "mostly affiliate/partner links" if (a.deal_type == "affiliate_partner").mean() > 0.5 else "paid sponsorships"
        summary.append({
            "competitor": comp, "creators": int(a.channel_id.nunique()), "videos": int(len(a)),
            "niches": ", ".join(niches.index[:3]), "deal": deal,
            "size_range": (f"{size(a.subscribers.min())} subscribers" if a.subscribers.min() == a.subscribers.max()
                           else f"{size(a.subscribers.min())}–{size(a.subscribers.max())} subscribers"),
            "views_vs_usual": round(float(perf.median()), 2) if len(perf) else None,
            "viewer_comments": int(a.n_comments.sum()),
            "reaction": (f"{round(100 * a.pos.sum() / a.n_comments.sum())}% of viewer comments about the ad were positive, "
                         f"{round(100 * a.neg.sum() / a.n_comments.sum())}% negative"
                         if a.n_comments.sum() >= 10 else "too few viewer comments to judge reactions"),
            "creator_list": ", ".join(a.drop_duplicates("channel_id").sort_values("subscribers", ascending=False).channel.head(5)),
            "offers": offers_for(comp)})
    # Niches that are BOTH where competitors invest AND the client's chosen audiences, busiest first
    client_niches = [SEG_TO_NICHE[s] for s in cfg["segments"]]
    counts = act.drop_duplicates("channel_id").niche.value_counts()
    proven_niches = [n for n in counts.index if n in client_niches] + [n for n in client_niches if n not in counts.index]

    # 2-3. Candidates, minus creators a competitor sponsored recently
    busy = set(act[act.published >= end - timedelta(days=RECENT_DAYS)].channel_id)   # any competitor deal recently
    sc = pd.read_csv(ROOT / "outputs" / "tables" / "creator_scorecard.csv")
    ch = pd.read_sql_query("SELECT channel_id, handle, name, subscribers, segment FROM channels", conn)
    sc = sc.merge(ch[["handle", "channel_id", "name", "subscribers"]], on="handle")
    sc["niche"] = sc.segment.map(SEG_TO_NICHE)
    pool = sc[sc.niche.isin(proven_niches) & ~sc.channel_id.isin(busy) & (sc.evidence == "Recommended")]
    pool = pool.sort_values("score_balanced", ascending=False)
    # best creator from each of the top 2 niches, so picks aren't all the same kind of channel
    pool = pd.concat([pool[pool.niche == n].head(1) for n in proven_niches]).head(2)

    def reason(r):
        bits = []
        if r.reception_score >= 70:
            bits.append("viewers react well to sponsors")
        if r.engagement_score >= 70:
            bits.append("very engaged audience")
        if r.availability_score >= 70:
            bits.append("few sponsors so far")
        if r.reach_score >= 70:
            bits.append("big reach")
        if pd.notna(r.ad_tolerance_score) and r.ad_tolerance_score >= 70:
            bits.append("ad segments do well vs their usual views")
        return "; ".join(bits[:2]) or "solid all-round"
    picks = [{"creator": r["name"], "handle": r.handle, "subscribers": size(r.subscribers), "niche": r.niche,
              "why": f"{r.niche} audience, where your competitors invest. {reason(r).capitalize()}. No competitor sponsor in the last {RECENT_DAYS} days",
              "score": int(r.score_balanced), "type": "tracked"} for _, r in pool.head(2).iterrows()]

    # Discovered creators: affiliate-only partners (usually non-exclusive) whose competitor video held up
    cc = pd.read_sql_query("SELECT * FROM competitor_creators WHERE source = 'discovered'", conn)
    cc = cc[(cc.median_perf >= 1) & (cc.deal_types == "affiliate_partner") & ~cc.channel_id.isin(busy)]
    for _, r in cc.sort_values("median_perf", ascending=False).head(1).iterrows():
        picks.append({"creator": r.channel, "handle": r.handle, "subscribers": size(r.subscribers), "niche": r.niche,
                      "why": f"Has promoted {r.competitors} through an affiliate link (usually non-exclusive), so open to this "
                             f"kind of product. That video got {'about their usual' if r.median_perf < 1.1 else 'more than their usual'} views. "
                             f"No competitor deal in the last {RECENT_DAYS} days", "score": None, "type": "discovered"})

    # Full creator list for the brand to review (not just the top picks)
    sp_ai = pd.read_sql_query("""SELECT v.channel_id, COUNT(DISTINCT s.brand) n FROM sponsorships s JOIN videos v USING(video_id)
                                 WHERE s.role='video_sponsor' AND s.category = ? GROUP BY 1""", conn, params=[cfg["category"]])
    crowded = dict(zip(sp_ai.channel_id, sp_ai.n))
    rec = pd.read_sql_query("""SELECT c.channel_id, COUNT(*) n, ROUND(100.0*AVG(l.tone='positive')) pos
        FROM comment_labels l JOIN sponsor_comments s USING(comment_id) JOIN videos v ON v.video_id=s.video_id
        JOIN channels c USING(channel_id) WHERE l.about <> 'not_about_sponsor' GROUP BY 1""", conn)
    pos_pct = {r.channel_id: int(r.pos) for r in rec.itertuples() if r.n >= 10}
    last_comp = act.groupby("channel_id").apply(
        lambda g: f"{g.sort_values('published').iloc[-1].competitor}, {g.published.max():%-d %b}", include_groups=False)
    perf_all = pd.read_sql_query("""SELECT channel_id, perf_index, sponsor_type FROM video_performance""", conn)

    def vs_usual(ch_id, kind):
        """Plain-words comparison with the creator's usual views; needs 3+ videos of that kind."""
        s = perf_all[(perf_all.channel_id == ch_id) & perf_all.sponsor_type.str.startswith(kind)].perf_index
        if len(s) < 3:
            return f"too few · {len(s)}" if len(s) else "none"
        pct = round((s.median() - 1) * 100)
        word = "≈ usual" if abs(pct) < 10 else f"{pct:+d}%"
        return f"{word} · {len(s)}"

    listing = []
    for _, r in sc[sc.niche.isin(client_niches)].iterrows():
        if r.channel_id in busy:
            status = "With a competitor recently"
        elif crowded.get(r.channel_id, 0) >= 8:
            status = "Crowded"
        elif r.evidence != "Recommended":
            status = "Unproven"
        else:
            status = "Available"
        listing.append({"creator": r["name"], "handle": r.handle, "subscribers": size(r.subscribers),
                        "subs_n": int(r.subscribers), "niche": r.niche, "fit_score": int(r.score_balanced),
                        "viewers_positive_pct": pos_pct.get(r.channel_id),
                        "ad_segment_views": vs_usual(r.channel_id, "integrated"),
                        "brand_video_views": vs_usual(r.channel_id, "dedicated"),
                        "rival_ai_sponsors_6m": int(crowded.get(r.channel_id, 0)),
                        "last_competitor_deal": last_comp.get(r.channel_id), "status": status, "source": "tracked"})
    for _, r in pd.read_sql_query("SELECT * FROM competitor_creators WHERE source='discovered'", conn).iterrows():
        listing.append({"creator": r.channel, "handle": r.handle, "subscribers": size(r.subscribers), "subs_n": int(r.subscribers),
                        "niche": r.niche, "fit_score": None, "viewers_positive_pct": None,
                        "ad_segment_views": "too few · 1" if pd.notna(r.median_perf) else "none",
                        "brand_video_views": "–",
                        "rival_ai_sponsors_6m": None, "last_competitor_deal": last_comp.get(r.channel_id),
                        "status": "With a competitor recently" if r.channel_id in busy else "Worked with a competitor",
                        "source": "found via competitors"})
    order = {"Available": 0, "Worked with a competitor": 1, "Unproven": 2, "Crowded": 3, "With a competitor recently": 4}
    listing.sort(key=lambda x: (order[x["status"]], -(x["fit_score"] or 0), -x["subs_n"]))

    # Watch out: the most active competitor, and who it just took
    top = max(summary, key=lambda s: s.get("videos", 0))
    recent = act[(act.competitor == top["competitor"]) & (act.published >= end - timedelta(days=30))]
    watch = (f"{top['competitor']} is the most active rival: {top['videos']} sponsored videos across "
             f"{top['creators']} creators. In the last 30 days: {', '.join(recent.drop_duplicates('channel_id').channel.head(4))}.")

    # New competitor deals in the latest week and month
    new_deals = [{"date": f"{r.published:%-d %b}", "competitor": r.competitor, "creator": r.channel,
                  "subscribers": size(r.subscribers), "deal": r.deal_type.replace("_", " / ")}
                 for r in act[(act.published >= end - timedelta(days=29)) & (act.published <= end)].sort_values("published", ascending=False)
                 .drop_duplicates(["competitor", "channel_id"]).itertuples()]

    brief = {"client": cfg["brand"], "new_competitor_deals_30d": new_deals,
             "new_competitor_deals_7d": [d for d in new_deals
                                          if pd.to_datetime(d["date"] + f" {end.year}").date() >= end - timedelta(days=6)], "client_description": cfg["description"], "competitors": cfg["competitors"],
             "period_end": str(end), "who_to_contact": picks, "competitor_summary": summary,
             "proven_niches": proven_niches, "watch_out": watch, "creator_list": listing,
             "competitor_videos_seen": int(len(act)), "competitor_creators_seen": int(act.channel_id.nunique())}
    (ROOT / "outputs" / "client_brief.json").write_text(json.dumps(brief, indent=2, default=str))
    print(json.dumps(brief, indent=2, default=str))


if __name__ == "__main__":
    main()

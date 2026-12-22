"""Step 8: export the dashboard's data as small JSON files (aggregated results only; no comment text, no keys).

Writes dashboard/data/*.json:
  overview.json     headline numbers + findings + client
  creators.json     every creator: profile, scores, status for the client, recent sponsors
  competitors.json  client brief: competitor summary, new deals, every competitor sponsorship
  market.json       benchmarks: categories by segment, top brands, reactions, ad segment vs dedicated, offers
  categories.json   the 11 categories, what they mean, example brands

Run:  .venv/bin/python src/export_dashboard.py
"""

import json

import pandas as pd

from db import ROOT, connect
from extract_sponsors import CATEGORIES
from weekly_digest import CAT, SEG

OUT = ROOT / "dashboard" / "data"
T = ROOT / "outputs" / "tables"


BUNDLE = {}


def clean(o):
    """Missing numbers (NaN) become null, so the website shows "–" instead of "NaN"."""
    if isinstance(o, float) and o != o:
        return None
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, list):
        return [clean(v) for v in o]
    return o


def dump(name, obj):
    obj = clean(obj)
    (OUT / name).write_text(json.dumps(obj, indent=1, default=str, ensure_ascii=False))
    BUNDLE[name.removesuffix(".json")] = obj


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    conn = connect()
    q = lambda sql, *p: pd.read_sql_query(sql, conn, params=p)  # noqa: E731
    brief = json.loads((ROOT / "outputs" / "client_brief.json").read_text())
    facts = json.loads((ROOT / "outputs" / "report_facts.json").read_text())

    # ---- creators --------------------------------------------------------------------
    ch = q("SELECT channel_id, handle, name, segment, country, subscribers FROM channels")
    sc = pd.read_csv(T / "creator_scorecard.csv")
    sat = pd.read_csv(T / "creator_saturation.csv")[["handle", "long_form", "pct_sponsored", "distinct_brands",
                                                        "repeat_sponsor_pct"]]
    status = {c["handle"]: c for c in brief["creator_list"]}
    sp = q("""SELECT v.channel_id, date(v.published_at) d, s.brand, s.category FROM sponsorships s
              JOIN videos v USING(video_id) WHERE s.role = 'video_sponsor' ORDER BY d DESC""")
    creators = []
    for _, r in ch.merge(sc.drop(columns=["segment"]), on="handle", how="left").merge(sat, on="handle", how="left").iterrows():
        s = status.get(r.handle, {})
        mine = sp[sp.channel_id == r.channel_id]
        top_brands = mine.brand.value_counts().head(5)
        creators.append({
            "name": r["name"], "handle": r.handle, "segment": SEG[r.segment], "country": r.country,
            "subscribers": int(r.subscribers), "source": "tracked",
            "status": s.get("status", "Not a fit for this client"),
            "fit": None if pd.isna(r.get("score_balanced")) else int(r.score_balanced),
            "evidence": r.get("evidence"),
            "scores": {k: (None if pd.isna(r.get(f"{k}_score")) else int(r[f"{k}_score"]))
                       for k in ["reach", "engagement", "reception", "ad_tolerance", "availability", "consistency"]},
            "long_form_videos": None if pd.isna(r.long_form) else int(r.long_form),
            "pct_sponsored": None if pd.isna(r.pct_sponsored) else int(r.pct_sponsored),
            "distinct_sponsors": None if pd.isna(r.distinct_brands) else int(r.distinct_brands),
            "viewers_positive_pct": s.get("viewers_positive_pct"),
            "ad_segment_views": s.get("ad_segment_views"), "brand_video_views": s.get("brand_video_views"),
            "last_competitor_deal": s.get("last_competitor_deal"),
            "rival_ai_sponsors_6m": s.get("rival_ai_sponsors_6m"),
            "top_sponsors": [{"brand": b, "videos": int(n)} for b, n in top_brands.items()],
            "recent_sponsors": [{"date": x.d, "brand": x.brand, "category": CAT[x.category]}
                                for x in mine.drop_duplicates("brand").head(6).itertuples()],
            "all_sponsors": sorted(mine.brand.unique().tolist()),   # full list, used to check who a competitor has sponsored
        })
    for c in brief["creator_list"]:
        if c["source"] != "tracked":
            creators.append({"name": c["creator"], "handle": c["handle"], "segment": c["niche"], "country": None,
                             "subscribers": c["subs_n"], "source": "found via competitors", "status": c["status"],
                             "fit": None, "scores": {}, "viewers_positive_pct": None,
                             "ad_segment_views": c["ad_segment_views"], "brand_video_views": c["brand_video_views"],
                             "last_competitor_deal": c["last_competitor_deal"], "top_sponsors": [], "recent_sponsors": []})
    dump("creators.json", creators)

    # ---- competitors -------------------------------------------------------------------
    act = q("""SELECT competitor, channel, handle, subscribers, niche, published, title, video_id, deal_type,
                      perf_index, n_comments, pos, neg, source FROM competitor_activity ORDER BY published DESC""")
    act["perf_index"] = act.perf_index.round(2)
    dump("competitors.json", {"client": brief["client"], "description": brief["client_description"],
                              "competitors": brief["competitors"], "summary": brief["competitor_summary"],
                              "new_7d": brief["new_competitor_deals_7d"], "new_30d": brief["new_competitor_deals_30d"],
                              "watch_out": brief["watch_out"], "who_to_contact": brief["who_to_contact"],
                              "activity": act.to_dict("records"), "period_end": brief["period_end"]})

    # ---- market benchmarks ---------------------------------------------------------------
    cat_seg = q("""SELECT c.segment, s.category, COUNT(*) n FROM sponsorships s JOIN videos v USING(video_id)
                   JOIN channels c USING(channel_id) WHERE s.role='video_sponsor' GROUP BY 1, 2""")
    reception = q("""SELECT c.segment, l.tone, COUNT(*) n FROM comment_labels l JOIN sponsor_comments s USING(comment_id)
                     JOIN videos v ON v.video_id=s.video_id JOIN channels c USING(channel_id)
                     WHERE l.about <> 'not_about_sponsor' GROUP BY 1, 2""")
    brand_rx = q("""SELECT sp.brand, sp.category, l.tone, COUNT(*) n FROM comment_labels l JOIN sponsor_comments s USING(comment_id)
                    JOIN sponsorships sp ON sp.video_id = s.video_id AND sp.role = 'video_sponsor'
                    WHERE l.about <> 'not_about_sponsor' GROUP BY 1, 2, 3""")
    offers = q("""SELECT j.value offer, COUNT(*) n FROM sponsorships s, json_each(s.offer_types) j
                  WHERE s.role='video_sponsor' GROUP BY 1 ORDER BY n DESC""")
    roster = pd.read_csv(T / "brand_roster.csv")
    reg = pd.read_csv(T / "regression_by_sponsor_type.csv").round(1)
    seg_rate = q("""SELECT c.segment, COUNT(*) videos, SUM(d.is_sponsored) sponsored,
                           SUM(d.disclosure_group='text_only') gap, SUM(d.disclosure_group IN ('text_only','both')) named
                    FROM videos v JOIN channels c USING(channel_id) JOIN sponsor_detection d USING(video_id)
                    WHERE v.included = 1 GROUP BY 1""")
    dump("market.json", {
        "segments": [SEG[s] for s in ["consumer_tech", "developer", "ai", "productivity"]],
        "category_by_segment": [{"segment": SEG[r.segment], "category": CAT[r.category], "n": int(r.n)} for r in cat_seg.itertuples()],
        "reception_by_segment": [{"segment": SEG[r.segment], "tone": r.tone, "n": int(r.n)} for r in reception.itertuples()],
        "brand_reactions": [{"brand": r.brand, "category": CAT[r.category], "tone": r.tone, "n": int(r.n)} for r in brand_rx.itertuples()],
        "offers": offers.to_dict("records"),
        "top_brands": roster.head(25).assign(category=lambda d: d.category.map(CAT)).to_dict("records"),
        "format_effect": reg[["label", "effect_pct", "ci_low_pct", "ci_high_pct"]].to_dict("records"),
        "sponsor_rate_by_segment": [{"segment": SEG[r.segment], "videos": int(r.videos), "sponsored": int(r.sponsored),
                                     "gap_pct": round(100 * r.gap / r.named)} for r in seg_rate.itertuples()],
    })

    # ---- categories + overview -----------------------------------------------------------
    cats = q("""SELECT s.category, s.brand, COUNT(DISTINCT v.channel_id) creators FROM sponsorships s JOIN videos v USING(video_id)
                WHERE s.role='video_sponsor' GROUP BY 1, 2""")
    dump("categories.json", [{"key": k, "name": CAT[k], "definition": v,
                              "sponsorships": int(cats[cats.category == k].creators.sum()),
                              "examples": cats[cats.category == k].sort_values("creators", ascending=False).brand.head(6).tolist()}
                             for k, v in CATEGORIES.items() if k != "unknown"])
    dump("overview.json", {"facts": facts, "refreshed": conn.execute("SELECT MAX(date(captured_at)) FROM video_stats").fetchone()[0], "client": brief["client"], "client_description": brief["client_description"],
                           "competitors": brief["competitors"],
                           "digest": json.loads((ROOT / "outputs" / "digest_meta.json").read_text())})
    # one bundled script so the dashboard also works when opened straight from disk (no server needed)
    (OUT.parent / "data.js").write_text("window.DATA = " + json.dumps(BUNDLE, default=str, ensure_ascii=False) + ";")
    print("Exported:", ", ".join(sorted(p.name for p in OUT.glob("*.json"))),
          f"· {sum(p.stat().st_size for p in OUT.glob('*.json')) // 1024} KB")


if __name__ == "__main__":
    main()

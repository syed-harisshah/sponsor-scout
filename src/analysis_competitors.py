"""Step 6b: competitor view and creator saturation.

  - Brand roster: for each brand, which creators it sponsored and how often (repeat buys = loyalty signal)
  - Category landscape: the top brands per category and how many creators they share
  - Creator saturation: share of videos sponsored, number of different sponsors, repeat-sponsor rate

Run:  .venv/bin/python src/analysis_competitors.py
Outputs: outputs/tables/*.csv
"""

import pandas as pd

from db import ROOT, connect

OUT = ROOT / "outputs" / "tables"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    conn = connect()
    sp = pd.read_sql_query("""
        SELECT s.video_id, s.brand, s.category, c.handle, c.segment, c.size_tier, v.published_at
        FROM sponsorships s JOIN videos v USING(video_id) JOIN channels c USING(channel_id)
        WHERE s.role = 'video_sponsor'""", conn)

    # Brand roster
    roster = (sp.groupby(["brand", "category"])
                .agg(creators=("handle", "nunique"), videos=("video_id", "nunique"),
                     creator_list=("handle", lambda s: ", ".join(f"{h} ({n})" for h, n in s.value_counts().items())))
                .reset_index())
    roster["videos_per_creator"] = (roster.videos / roster.creators).round(1)
    roster = roster.sort_values(["creators", "videos"], ascending=False)
    roster.to_csv(OUT / "brand_roster.csv", index=False)

    print("Top brands per category (by creators reached):")
    for cat, grp in roster.groupby("category"):
        if cat == "unknown":
            continue
        top = grp.head(4)
        print(f"\n  {cat}  ({grp.brand.nunique()} brands, {grp.videos.sum()} sponsored videos)")
        for r in top.itertuples():
            print(f"    {r.brand:<22} {r.creators} creators, {r.videos} videos  → {r.creator_list[:85]}")

    # Creator saturation (all long-form videos, sponsored share)
    sat = pd.read_sql_query("""
        SELECT c.handle, c.segment, c.size_tier, c.subscribers, COUNT(*) long_form, SUM(d.is_sponsored) sponsored
        FROM videos v JOIN channels c USING(channel_id) JOIN sponsor_detection d USING(video_id)
        WHERE v.included = 1 GROUP BY c.handle""", conn)
    brands = sp.groupby("handle").agg(distinct_brands=("brand", "nunique"), sponsor_reads=("video_id", "count"))
    sat = sat.merge(brands, on="handle", how="left").fillna({"distinct_brands": 0, "sponsor_reads": 0})
    sat["pct_sponsored"] = (sat.sponsored / sat.long_form * 100).round(0)
    # repeat rate: share of sponsor reads that came from a brand that sponsored this creator 2+ times
    rep = sp.groupby(["handle", "brand"]).size().reset_index(name="n")
    rep_rate = rep.assign(repeat=rep.n >= 2).groupby("handle").apply(
        lambda g: (g.n[g.repeat].sum() / g.n.sum()) * 100, include_groups=False).round(0)
    sat["repeat_sponsor_pct"] = sat.handle.map(rep_rate).fillna(0)
    sat = sat.sort_values("pct_sponsored", ascending=False)
    sat.to_csv(OUT / "creator_saturation.csv", index=False)

    print("\n\nCreator saturation (most → least sponsored):")
    print(sat[["handle", "segment", "size_tier", "long_form", "pct_sponsored", "distinct_brands",
               "repeat_sponsor_pct"]].to_string(index=False))

    # Shared creators between brands in the same category (competitive overlap)
    pairs = []
    for cat, grp in sp.groupby("category"):
        by_brand = grp.groupby("brand").handle.apply(set)
        top = by_brand[by_brand.map(len) >= 2]
        for a in top.index:
            for b in top.index:
                if a < b and (shared := top[a] & top[b]):
                    pairs.append({"category": cat, "brand_a": a, "brand_b": b,
                                  "shared_creators": len(shared), "who": ", ".join(sorted(shared))})
    overlap = pd.DataFrame(pairs).sort_values("shared_creators", ascending=False)
    overlap.to_csv(OUT / "competitor_creator_overlap.csv", index=False)
    print("\nCompeting brands that bought the same creators:")
    print(overlap.head(10).to_string(index=False))


if __name__ == "__main__":
    main()

"""Step 6c: the creator shortlist scorecard.

Six components per creator (long-form videos, 14+ days old, creators with 6+ videos):
  reach         median views per video
  engagement    median (likes + comments) per 1,000 views
  consistency   share of videos within 0.5x-2x of the creator's own median (steady = predictable)
  reception     (positive - negative) / all sponsor comments from Step 5
  ad_tolerance  median views of integrated sponsored videos / median of unsponsored videos
  availability  100% minus the share of videos already sponsored (less cluttered)

Each component becomes a 0-100 score = percentile rank among all eligible creators.
Missing data (too few sponsor comments, or not enough sponsored/unsponsored videos) scores a neutral 50
and is flagged. The final score is the weighted average (weights in config/scoring.yaml).

Run:  .venv/bin/python src/scorecard.py
Outputs: outputs/tables/creator_scorecard.csv, outputs/tables/shortlist_<client>.csv
"""

import pandas as pd
import yaml

from analysis_performance import load
from db import ROOT, connect

OUT = ROOT / "outputs" / "tables"


def main():
    cfg = yaml.safe_load((ROOT / "config" / "scoring.yaml").read_text())
    conn = connect()
    v = load(conn)

    g = v.groupby(["handle", "segment", "size_tier"])
    sc = pd.DataFrame({
        "videos": g.video_id.count(),
        "reach": g.views.median(),
        "engagement": g.engagement_per_1k.median(),
        "consistency": g.perf_index.apply(lambda s: ((s >= 0.5) & (s <= 2)).mean()),
        "availability": 1 - g.is_sponsored.mean(),
    }).reset_index()

    # Ad tolerance: integrated sponsored vs unsponsored (needs 3+ of each)
    def tol(grp):
        a = grp[grp.sponsor_type.str.startswith("integrated")].perf_index
        b = grp[grp.sponsor_type == "not sponsored"].perf_index
        return a.median() / b.median() if len(a) >= 3 and len(b) >= 3 else None
    sc["ad_tolerance"] = sc.handle.map(v.groupby("handle").apply(tol, include_groups=False))

    # Reception: from Step 5 labels
    rec = pd.read_sql_query("""
        SELECT c.handle, COUNT(*) n, AVG(l.tone='positive') - AVG(l.tone='negative') net
        FROM comment_labels l JOIN sponsor_comments s USING(comment_id) JOIN videos v ON v.video_id = s.video_id
        JOIN channels c USING(channel_id) WHERE l.about <> 'not_about_sponsor' GROUP BY 1""", conn)
    rec = rec[rec.n >= cfg["min_sponsor_comments"]].set_index("handle")
    sc["reception"] = sc.handle.map(rec.net)
    sc["sponsor_comments"] = sc.handle.map(rec.n).fillna(0).astype(int)

    # Competing sponsors in the client's category (shown, not scored)
    comp = pd.read_sql_query(f"""
        SELECT c.handle, GROUP_CONCAT(DISTINCT s.brand) brands, COUNT(DISTINCT s.brand) n
        FROM sponsorships s JOIN videos v USING(video_id) JOIN channels c USING(channel_id)
        WHERE s.role='video_sponsor' AND s.category = '{cfg["client"]["sponsor_category"]}' GROUP BY 1""", conn)
    sc = sc.merge(comp.rename(columns={"brands": "competitors_used", "n": "n_competitors"}), on="handle", how="left")
    sc["n_competitors"] = sc.n_competitors.fillna(0).astype(int)

    # 0-100 percentile scores. Missing data is NOT filled in: each creator is scored only on the
    # components we can measure (weights re-balanced), and "coverage" shows how complete that is.
    comps = ["reach", "engagement", "consistency", "reception", "ad_tolerance", "availability"]
    flags = []
    for c in comps:
        sc[f"{c}_score"] = (sc[c].rank(pct=True) * 100).round(0)
        flags.append(sc[c].isna().map({True: f"no {c} data", False: ""}))
    sc["data_flags"] = pd.concat(flags, axis=1).apply(lambda r: "; ".join(x for x in r if x), axis=1)

    for name, w in cfg["weights"].items():
        num = sum(sc[f"{c}_score"].fillna(0) * w[c] for c in comps)
        den = sum(sc[f"{c}_score"].notna() * w[c] for c in comps)
        sc[f"score_{name}"] = (num / den).round(0)
    w0 = cfg["weights"][cfg["default"]]
    sc["coverage_pct"] = (sum(sc[f"{c}_score"].notna() * w0[c] for c in comps) / sum(w0.values()) * 100).round(0)
    sc["evidence"] = sc.coverage_pct.map(lambda x: "Recommended" if x >= 70 else "Promising, unproven")

    default = f"score_{cfg['default']}"
    sc = sc.sort_values(default, ascending=False)
    sc["rank_balanced"] = sc.score_balanced.rank(ascending=False, method="min").astype(int)
    sc["rank_reach_first"] = sc.score_reach_first.rank(ascending=False, method="min").astype(int)
    OUT.mkdir(parents=True, exist_ok=True)
    sc.round(3).to_csv(OUT / "creator_scorecard.csv", index=False)

    short = sc[sc.segment.isin(cfg["client"]["segments"])]
    short.round(3).to_csv(OUT / "shortlist_ai_productivity_app.csv", index=False)
    show = ["handle", "segment", "size_tier", "score_balanced", "coverage_pct", "reach_score", "engagement_score",
            "reception_score", "ad_tolerance_score", "availability_score", "consistency_score", "n_competitors"]
    print(f"Client: {cfg['client']['name']}   (segments: {', '.join(cfg['client']['segments'])})\n")
    for label in ["Recommended", "Promising, unproven"]:
        print(f"--- {label} ---")
        print(short[short.evidence == label][show].head(10).to_string(index=False), "\n")
    print("\nFor comparison, the reach-first top 5 in the same segments:")
    print(short.sort_values("score_reach_first", ascending=False)[["handle", "size_tier", "score_reach_first",
                                                                     "score_balanced"]].head(5).to_string(index=False))


if __name__ == "__main__":
    main()

"""Step 6a: Do sponsored videos perform differently from a creator's usual videos?

Fair-comparison rules (set before looking at results, see methodology):
  - long-form videos only, at least 14 days old (views have mostly settled)
  - creators need 6+ such videos, so "usual" is a stable number
  - each video is compared with ITS OWN creator's median, so big and small channels are comparable

Performance index = video views / creator's median views   (1.0 = a normal video for that creator)

Three ways of comparing, from simplest to most careful:
  1. Median index of sponsored vs non-sponsored videos
  2. Creator by creator: in how many creators do sponsored videos sit below their usual?
     (+ Wilcoxon signed-rank test: "could this pattern be chance?")
  3. Regression: sponsored vs not, holding creator, video age and length equal

Run:  .venv/bin/python src/analysis_performance.py
Outputs: outputs/tables/*.csv (aggregated results only)
"""

import re

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from scipy import stats

from db import ROOT, connect

OUT = ROOT / "outputs" / "tables"
MIN_AGE_DAYS, MIN_VIDEOS = 14, 6


def load(conn) -> pd.DataFrame:
    df = pd.read_sql_query("""
        SELECT v.video_id, v.channel_id, c.handle, c.segment, c.size_tier, v.title, v.duration_seconds,
               julianday(s.captured_at) - julianday(v.published_at) AS age_days,
               s.views, s.likes, s.comment_count, d.is_sponsored
        FROM videos v JOIN channels c USING(channel_id)
        JOIN video_stats s ON s.video_id = v.video_id
             AND s.captured_at = (SELECT MAX(captured_at) FROM video_stats WHERE video_id = v.video_id)
        JOIN sponsor_detection d USING(video_id)
        WHERE v.included = 1""", conn)
    assert df.video_id.is_unique, "one row per video expected"
    df = df[df.age_days >= MIN_AGE_DAYS]
    counts = df.groupby("channel_id").video_id.transform("count")
    df = df[counts >= MIN_VIDEOS].copy()

    med = df.groupby("channel_id").views.transform("median")
    df["perf_index"] = df.views / med
    df["likes_per_1k"] = df.likes / df.views * 1000
    df["comments_per_1k"] = df.comment_count / df.views * 1000
    df["engagement_per_1k"] = df.likes_per_1k + df.comments_per_1k
    df["engagement_index"] = df.engagement_per_1k / df.groupby("channel_id").engagement_per_1k.transform("median")

    # Dedicated vs integrated: is a video-sponsor brand named in the title?
    sp = pd.read_sql_query("SELECT video_id, brand, brand_raw FROM sponsorships WHERE role='video_sponsor'", conn)
    names = sp.groupby("video_id").apply(lambda g: set(g.brand) | set(g.brand_raw), include_groups=False)

    def kind(row):
        if not row.is_sponsored:
            return "not sponsored"
        brands = names.get(row.video_id, set())
        if any(re.search(rf"(?i)(?<!\w){re.escape(b)}(?!\w)", row.title) for b in brands if len(b) >= 3):
            return "dedicated (brand in title)"
        return "integrated (ad segment)"
    df["sponsor_type"] = df.apply(kind, axis=1)
    return df


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    conn = connect()
    df = load(conn)
    print(f"Eligible: {len(df):,} videos from {df.channel_id.nunique()} creators "
          f"({df.is_sponsored.sum():,} sponsored)\n")

    # 1. Simple medians
    simple = df.groupby("is_sponsored").agg(videos=("video_id", "count"), median_perf_index=("perf_index", "median"),
                                            median_engagement_index=("engagement_index", "median"))
    print("1) Median performance index (1.0 = creator's usual):\n", simple.round(2).to_string(), "\n", sep="")
    u = stats.mannwhitneyu(df[df.is_sponsored == 1].perf_index, df[df.is_sponsored == 0].perf_index)
    print(f"   Mann-Whitney p = {u.pvalue:.3g}\n")

    # 2. Creator by creator (needs 3+ of each kind)
    per = (df.groupby(["handle", "segment", "is_sponsored"]).perf_index.agg(["median", "count"])
             .unstack("is_sponsored"))
    per = per[(per[("count", 0)] >= 3) & (per[("count", 1)] >= 3)]
    per = pd.DataFrame({"sponsored_median": per[("median", 1)], "unsponsored_median": per[("median", 0)],
                        "n_sponsored": per[("count", 1)], "n_unsponsored": per[("count", 0)]})
    per["ratio"] = per.sponsored_median / per.unsponsored_median
    lower = (per.ratio < 1).sum()
    w = stats.wilcoxon(np.log(per.ratio))
    print(f"2) Creator by creator ({len(per)} creators with 3+ of each):")
    print(f"   sponsored videos below that creator's unsponsored median in {lower} of {len(per)} creators")
    print(f"   median ratio sponsored/unsponsored = {per.ratio.median():.2f}   Wilcoxon p = {w.pvalue:.3g}\n")
    per.round(2).sort_values("ratio").to_csv(OUT / "sponsored_vs_unsponsored_by_creator.csv")

    # 3. Regression on log views: creator fixed effects + video age + length bucket
    df["log_views"] = np.log(df.views)
    df["log_age"] = np.log(df.age_days)
    df["length"] = pd.cut(df.duration_seconds / 60, [0, 8, 15, 30, 1e9], labels=["<8m", "8-15m", "15-30m", "30m+"])
    m = smf.ols("log_views ~ is_sponsored + C(handle) + log_age + C(length)", data=df).fit(cov_type="HC1")
    b, (lo, hi) = m.params["is_sponsored"], m.conf_int().loc["is_sponsored"]
    pct = lambda x: (np.exp(x) - 1) * 100
    print(f"3) Holding creator, video age and length equal: sponsored videos get {pct(b):+.0f}% views "
          f"(95% CI {pct(lo):+.0f}% to {pct(hi):+.0f}%, p = {m.pvalues['is_sponsored']:.3g})\n")

    # By segment and by sponsor type
    seg = df.groupby(["segment", "is_sponsored"]).perf_index.median().unstack().rename(
        columns={0: "unsponsored", 1: "sponsored"})
    seg["n_sponsored"] = df[df.is_sponsored == 1].groupby("segment").size()
    print("By segment (median performance index):\n", seg.round(2).to_string(), "\n", sep="")
    typ = df.groupby("sponsor_type").agg(videos=("video_id", "count"), median_perf_index=("perf_index", "median"),
                                         median_engagement_index=("engagement_index", "median"))
    print("By sponsor type:\n", typ.round(2).to_string(), sep="")
    k = stats.mannwhitneyu(df[df.sponsor_type.str.startswith("dedicated")].perf_index,
                           df[df.sponsor_type.str.startswith("integrated")].perf_index)
    print(f"   dedicated vs integrated, Mann-Whitney p = {k.pvalue:.3g}")

    # Same regression, split by sponsorship type
    df["typ"] = df.sponsor_type.map({"not sponsored": "a_none", "integrated (ad segment)": "b_integrated",
                                     "dedicated (brand in title)": "c_dedicated"})
    m2 = smf.ols("log_views ~ C(typ) + C(handle) + log_age + C(length)", data=df).fit(cov_type="HC1")
    rows = []
    for key, label in [("C(typ)[T.b_integrated]", "Ad segment in a normal video"),
                       ("C(typ)[T.c_dedicated]", "Dedicated sponsor video")]:
        b2, (lo2, hi2) = m2.params[key], m2.conf_int().loc[key]
        rows.append({"label": label, "effect_pct": pct(b2), "ci_low_pct": pct(lo2), "ci_high_pct": pct(hi2),
                     "p_value": m2.pvalues[key]})
        print(f"   {label}: {pct(b2):+.0f}% (95% CI {pct(lo2):+.0f}% to {pct(hi2):+.0f}%), p = {m2.pvalues[key]:.3g}")
    pd.DataFrame(rows).round(4).to_csv(OUT / "regression_by_sponsor_type.csv", index=False)

    simple.round(3).to_csv(OUT / "sponsored_vs_unsponsored_overall.csv")
    seg.round(3).to_csv(OUT / "sponsored_vs_unsponsored_by_segment.csv")
    typ.round(3).to_csv(OUT / "performance_by_sponsor_type.csv")
    pd.DataFrame({"effect_pct": [pct(b)], "ci_low_pct": [pct(lo)], "ci_high_pct": [pct(hi)],
                  "p_value": [m.pvalues["is_sponsored"]], "n_videos": [len(df)]}).round(4).to_csv(
        OUT / "regression_sponsored_effect.csv", index=False)
    df[["video_id", "channel_id", "perf_index", "engagement_index", "sponsor_type"]].to_sql(
        "video_performance", conn, if_exists="replace", index=False)
    conn.commit()


if __name__ == "__main__":
    main()

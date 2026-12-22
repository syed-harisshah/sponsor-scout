"""Charts for the client digest (static PNGs, embedded in the email).

  d1_competitor_reach.png      Q2: how many creators each competitor sponsors (paid vs affiliate)
  d2_competitor_results.png    Q3: each competitor creator's sponsored videos vs that creator's usual views
  d3_category_reactions.png    Q4: how viewers react to sponsor reads in the client's category
  d4_creator_shortlist.png     Q1: fit score of creators who are available now

Same validated palette and style as report_charts.py.
Run:  .venv/bin/python src/digest_charts.py
"""

import json

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from db import ROOT, connect  # noqa: E402
from report_charts import GRID, INK2, MID, NEG, POS, SERIES, SURFACE  # noqa: E402


def finish(fig, ax, title, subtitle):
    """Title block with a fixed height in inches, so tall and short charts look the same."""
    for s in ["top", "right", "left"]:
        ax.spines[s].set_visible(False)
    ax.tick_params(axis="y", length=0)
    h = fig.get_figheight()
    fig.tight_layout(rect=(0, 0, 1, 1 - 0.95 / h))
    fig.text(0.02, 1 - 0.18 / h, title, fontsize=14, fontweight="bold", va="top")
    fig.text(0.02, 1 - 0.52 / h, subtitle, fontsize=10, color=INK2, va="top")

OUT = ROOT / "outputs" / "charts"


def reach(b):
    s = pd.DataFrame(b["competitor_summary"])
    act = pd.read_sql_query("SELECT competitor, channel_id, deal_type FROM competitor_activity", connect())
    by = act.drop_duplicates(["competitor", "channel_id"]).groupby(["competitor", "deal_type"]).size().unstack(fill_value=0)
    comps = s.sort_values("creators").competitor.tolist()
    by = by.reindex(comps).fillna(0)
    fig, ax = plt.subplots(figsize=(7, 3.2))
    left = np.zeros(len(by))
    for col, color, label in [("sponsored", SERIES[0], "Paid sponsorship"), ("affiliate_partner", SERIES[2], "Affiliate / partner link")]:
        vals = by.get(col, pd.Series(0, index=by.index)).values
        ax.barh(range(len(by)), vals, left=left, color=color, height=0.6, edgecolor=SURFACE, linewidth=2, label=label)
        left += vals
    for i, total in enumerate(left):
        ax.text(total + 0.2, i, (f"{int(total)} creator" + ("s" if total != 1 else "")) if total else "none found on YouTube", va="center", fontsize=10,
                color=INK2 if not total else "#0b0b0b")
    ax.set_yticks(range(len(by)), by.index)
    ax.set_xlim(0, left.max() + 4)
    ax.set_xticks([])
    ax.spines["bottom"].set_visible(False)
    ax.legend(loc="lower right", frameon=False, fontsize=9)
    top = by.sum(axis=1).idxmax()
    finish(fig, ax, f"{top} works with the most creators",
           "Creators each competitor sponsored in the last ~6 months (our 42 creators + YouTube search)")
    fig.savefig(OUT / "d1_competitor_reach.png")


def results():
    act = pd.read_sql_query("SELECT competitor, channel, perf_index FROM competitor_activity WHERE perf_index IS NOT NULL",
                            connect())
    d = act.groupby(["competitor", "channel"]).perf_index.median().reset_index().sort_values("perf_index")
    colors = {c: SERIES[i] for i, c in enumerate(["Granola", "Notion", "Otter.ai", "Fireflies.ai", "Fathom"])}
    fig, ax = plt.subplots(figsize=(7, 0.36 * len(d) + 1.6))
    shown = d.perf_index.clip(upper=3)
    ax.barh(range(len(d)), shown, color=[colors.get(c, SERIES[3]) for c in d.competitor], height=0.6)
    for i, (v, raw) in enumerate(zip(shown, d.perf_index)):
        ax.text(v + 0.05, i, f"{raw:.1f}×", va="center", fontsize=9)
    ax.axvline(1, color=INK2, lw=1, ls="--")
    ax.text(1.02, len(d) - 0.4, "creator's usual", fontsize=8.5, color=INK2)
    ax.set_yticks(range(len(d)), [f"{ch[:24]}  ({c})" for ch, c in zip(d.channel, d.competitor)], fontsize=9)
    ax.set_xlim(0, 3.4)
    ax.set_xlabel("Views on the sponsored video ÷ creator's usual views (capped at 3×)", fontsize=9)
    ax.grid(axis="x", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    finish(fig, ax, f"{int((d.perf_index >= 0.95).sum())} of {len(d)} got about their usual views or more",
           "Each bar = one creator's competitor-sponsored video(s) · dashed line = normal for that creator")
    fig.savefig(OUT / "d2_competitor_results.png")


def reactions(category):
    df = pd.read_sql_query("""SELECT s.brand, l.tone FROM comment_labels l JOIN sponsor_comments sc USING(comment_id)
        JOIN sponsorships s ON s.video_id = sc.video_id AND s.role = 'video_sponsor'
        WHERE s.category = ? AND l.about <> 'not_about_sponsor'""", connect(), params=[category])
    n = df.brand.value_counts()
    keep = n[n >= 10].index
    tab = (pd.crosstab(df.brand, df.tone, normalize="index") * 100).loc[keep]
    tab = tab.assign(net=tab.positive - tab.negative).sort_values("net", ascending=False).head(10)
    fig, ax = plt.subplots(figsize=(7, 0.42 * len(tab) + 1.6))
    for i, (brand, r) in enumerate(tab.iterrows()):
        neu = r.get("neutral", 0)
        ax.barh(i, -r.negative, left=-neu / 2, color=NEG, height=0.6, edgecolor=SURFACE, linewidth=2)
        ax.barh(i, -neu / 2, color=MID, height=0.6, edgecolor=SURFACE, linewidth=2)
        ax.barh(i, neu / 2, color=MID, height=0.6, edgecolor=SURFACE, linewidth=2)
        ax.barh(i, r.positive, left=neu / 2, color=POS, height=0.6, edgecolor=SURFACE, linewidth=2)
        ax.text(-r.negative - neu / 2 - 2, i, f"{r.negative:.0f}%", ha="right", va="center", fontsize=9)
        ax.text(r.positive + neu / 2 + 2, i, f"{r.positive:.0f}%", ha="left", va="center", fontsize=9)
    ax.set_yticks(range(len(tab)), [f"{b}  (n={n[b]})" for b in tab.index], fontsize=9.5)
    ax.invert_yaxis()
    ax.axvline(0, color=INK2, lw=0.8)
    ax.set_xlim(-90, 90)
    ax.set_xticks([])
    ax.spines["bottom"].set_visible(False)
    finish(fig, ax, "How viewers react to ads for AI tools",
           "Comments about the ad · red negative · blue positive · brands with 10+ comments")
    fig.savefig(OUT / "d3_category_reactions.png")


def shortlist(b):
    d = pd.DataFrame([x for x in b["creator_list"] if x["status"] == "Available"]).head(12)[::-1]
    niches = list(dict.fromkeys(pd.DataFrame(b["creator_list"]).niche))
    colors = {n: SERIES[i % len(SERIES)] for i, n in enumerate(niches)}
    fig, ax = plt.subplots(figsize=(7, 0.36 * len(d) + 1.8))
    ax.barh(range(len(d)), d.fit_score, color=[colors[n] for n in d.niche], height=0.6)
    for i, r in enumerate(d.itertuples()):
        ax.text(r.fit_score + 1, i, f"{r.fit_score}", va="center", fontsize=9)
    ax.set_yticks(range(len(d)), [f"{c}  ({s})" for c, s in zip(d.creator, d.subscribers)], fontsize=9.5)
    ax.set_xlim(0, 100)
    ax.set_xticks([])
    ax.spines["bottom"].set_visible(False)
    handles = [plt.Rectangle((0, 0), 1, 1, color=colors[n]) for n in dict.fromkeys(d.niche[::-1])]
    ax.legend(handles, list(dict.fromkeys(d.niche[::-1])), loc="lower right", frameon=False, fontsize=9)
    finish(fig, ax, "Creators available now, ranked by fit",
           "Fit score 0–100: reach, engagement, viewer reaction to sponsors, availability, consistency")
    fig.savefig(OUT / "d4_creator_shortlist.png")


def main():
    import yaml
    OUT.mkdir(parents=True, exist_ok=True)
    b = json.loads((ROOT / "outputs" / "client_brief.json").read_text())
    cat = yaml.safe_load((ROOT / "config" / "client.yaml").read_text())["category"]
    reach(b)
    results()
    reactions(cat)
    shortlist(b)
    print("Saved:", ", ".join(p.name for p in sorted(OUT.glob("d*.png"))))


if __name__ == "__main__":
    main()

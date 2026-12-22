"""Step 7a: static PNG charts for the email report (emails can't run interactive charts).

Colours: the validated reference palette (categorical slots in fixed order; diverging blue/red
with a grey midpoint). Every chart has text labels, so colour never carries meaning alone.

Run:  .venv/bin/python src/report_charts.py   → outputs/charts/*.png
"""

import json

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from db import ROOT, connect  # noqa: E402

OUT = ROOT / "outputs" / "charts"
SURFACE, INK, INK2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3df"
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4"]   # categorical slots 1-5, fixed order
OTHER = "#b4b2aa"
NEG, MID, POS = "#d14a4a", "#d9d7d0", "#2a78d6"                  # diverging: red / grey / blue
SEG_NAMES = {"consumer_tech": "Consumer tech", "developer": "Developer", "ai": "AI", "productivity": "Productivity"}

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 11, "text.color": INK, "axes.labelcolor": INK2,
    "xtick.color": INK2, "ytick.color": INK, "axes.edgecolor": GRID, "figure.facecolor": SURFACE,
    "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE, "savefig.dpi": 200,
})


def finish(fig, ax, title, subtitle):
    """Title + subtitle anchored to the IMAGE's left edge (not the plot's), so they never get cut off."""
    for s in ["top", "right", "left"]:
        ax.spines[s].set_visible(False)
    ax.tick_params(axis="y", length=0)
    fig.tight_layout(rect=(0, 0, 1, 0.80))
    fig.text(0.02, 0.95, title, fontsize=14, fontweight="bold", va="top")
    fig.text(0.02, 0.86, subtitle, fontsize=10, color=INK2, va="top")


def chart_effect(conn):
    n_videos, n_creators = conn.execute("SELECT COUNT(*), COUNT(DISTINCT channel_id) FROM video_performance").fetchone()
    reg = pd.read_csv(ROOT / "outputs" / "tables" / "regression_by_sponsor_type.csv")
    fig, ax = plt.subplots(figsize=(7, 3.0))
    y = np.arange(len(reg))[::-1]
    for yi, r in zip(y, reg.itertuples()):
        ax.plot([r.ci_low_pct, r.ci_high_pct], [yi, yi], color=SERIES[0], lw=2, solid_capstyle="round")
        ax.plot(r.effect_pct, yi, "o", ms=9, color=SERIES[0], mec=SURFACE, mew=2)
        ax.text(r.effect_pct, yi + 0.28, f"{r.effect_pct:+.0f}%", ha="center", fontsize=11, fontweight="bold")
    ax.axvline(0, color=INK2, lw=1)
    ax.text(0.6, y.max() + 0.55, "creator's usual", fontsize=9, color=INK2)
    ax.set_yticks(y, reg.label)
    ax.set_xlim(-65, 15)
    ax.set_ylim(-0.6, y.max() + 0.8)
    ax.set_xlabel("Views vs unsponsored videos, % (line = 95% range)", fontsize=10)
    ax.grid(axis="x", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    finish(fig, ax, "Dedicated sponsor videos get far fewer views",
           f"Same creator, video age and length held equal · {n_videos:,} videos, {n_creators} creators")
    fig.savefig(OUT / "1_view_effect.png")


def chart_categories(conn):
    df = pd.read_sql_query("""SELECT c.segment, s.category FROM sponsorships s JOIN videos v USING(video_id)
                              JOIN channels c USING(channel_id) WHERE s.role='video_sponsor'""", conn)
    keep = ["ai_tool", "dev_tool", "consumer_hardware", "hosting_cloud", "productivity_saas"]
    names = {"ai_tool": "AI tools", "dev_tool": "Dev tools", "consumer_hardware": "Hardware",
             "hosting_cloud": "Hosting / cloud", "productivity_saas": "Productivity SaaS", "other": "Other"}
    df["cat"] = df.category.where(df.category.isin(keep), "other")
    tab = pd.crosstab(df.segment, df.cat, normalize="index")[keep + ["other"]] * 100
    tab = tab.loc[["consumer_tech", "developer", "ai", "productivity"]]
    fig, ax = plt.subplots(figsize=(7, 3.8))
    left = np.zeros(len(tab))
    colors = SERIES + [OTHER]
    for col, color in zip(tab.columns, colors):
        vals = tab[col].values
        ax.barh(range(len(tab)), vals, left=left, color=color, height=0.6, edgecolor=SURFACE, linewidth=2,
                label=names[col])
        for i, (l, v) in enumerate(zip(left, vals)):
            if v >= 12:
                ax.text(l + v / 2, i, f"{v:.0f}%", ha="center", va="center", fontsize=9.5, color=INK)
        left += vals
    ax.set_yticks(range(len(tab)), [SEG_NAMES[s] for s in tab.index])
    ax.invert_yaxis()
    ax.set_xlim(0, 100)
    ax.set_xticks([])
    ax.spines["bottom"].set_visible(False)
    ax.legend(ncol=3, loc="upper left", bbox_to_anchor=(-0.02, -0.02), frameon=False, fontsize=9.5,
              handlelength=1, columnspacing=1.5)
    finish(fig, ax, "Who sponsors each kind of creator", "Share of sponsor reads by brand category · 1,022 sponsorships")
    fig.savefig(OUT / "2_categories_by_segment.png")


def chart_reception(conn):
    df = pd.read_sql_query("""SELECT c.segment, l.tone FROM comment_labels l JOIN sponsor_comments s USING(comment_id)
                              JOIN videos v ON v.video_id = s.video_id JOIN channels c USING(channel_id)
                              WHERE l.about <> 'not_about_sponsor'""", conn)
    tab = pd.crosstab(df.segment, df.tone, normalize="index") * 100
    tab = tab.loc[["developer", "productivity", "consumer_tech", "ai"]]
    n = df.segment.value_counts()
    fig, ax = plt.subplots(figsize=(7, 3.4))
    for i, (seg, r) in enumerate(tab.iterrows()):
        neg, neu, pos = r["negative"], r["neutral"], r["positive"]
        ax.barh(i, -neg, left=-neu / 2, color=NEG, height=0.6, edgecolor=SURFACE, linewidth=2)
        ax.barh(i, -neu / 2, color=MID, height=0.6, edgecolor=SURFACE, linewidth=2)
        ax.barh(i, neu / 2, color=MID, height=0.6, edgecolor=SURFACE, linewidth=2)
        ax.barh(i, pos, left=neu / 2, color=POS, height=0.6, edgecolor=SURFACE, linewidth=2)
        ax.text(-neg - neu / 2 - 2, i, f"{neg:.0f}% negative", ha="right", va="center", fontsize=9.5)
        ax.text(pos + neu / 2 + 2, i, f"{pos:.0f}% positive", ha="left", va="center", fontsize=9.5)
    ax.set_yticks(range(len(tab)), [f"{SEG_NAMES[s]}  (n={n[s]})" for s in tab.index])
    ax.invert_yaxis()
    ax.axvline(0, color=INK2, lw=0.8)
    ax.set_xlim(-125, 105)
    ax.set_xticks([])
    ax.spines["bottom"].set_visible(False)
    finish(fig, ax, "How viewers react when they mention a sponsor",
           "Tone of 2,126 viewer comments about the sponsor or the ad · grey = neutral")
    fig.savefig(OUT / "3_reception_by_segment.png")


def chart_brands():
    r = pd.read_csv(ROOT / "outputs" / "tables" / "brand_roster.csv").head(10)[::-1]
    fig, ax = plt.subplots(figsize=(7, 4.0))
    ax.barh(r.brand, r.creators, color=SERIES[0], height=0.6)
    for i, row in enumerate(r.itertuples()):
        ax.text(row.creators + 0.15, i, f"{row.creators} creators · {row.videos} videos", va="center", fontsize=9.5)
    ax.set_xlim(0, r.creators.max() + 4)
    ax.set_xticks([])
    ax.spines["bottom"].set_visible(False)
    finish(fig, ax, "The most active tech sponsors", "Brands ranked by how many of the 42 creators they sponsored (6 months)")
    fig.savefig(OUT / "4_top_brands.png")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    conn = connect()
    chart_effect(conn)
    chart_categories(conn)
    chart_reception(conn)
    chart_brands()
    print("Saved:", ", ".join(p.name for p in sorted(OUT.glob("*.png"))))


if __name__ == "__main__":
    main()

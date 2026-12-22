"""The client digest: 3 short sections a busy brand manager can read in 30 seconds.

  1. Creators to contact        (from recommend.py)
  2. What your competitors are doing
  3. One thing to watch out for

Cadence is automatic: if competitors made 3+ sponsorship moves in the last 7 days it's a WEEKLY update;
otherwise a quiet week rolls into a MONTHLY update covering the last 30 days.

Run:  .venv/bin/python src/build_digest.py   → outputs/digest_preview.html, outputs/digest_email.html
Send: .venv/bin/python src/send_report.py --digest
"""

import base64
import json
import re
from datetime import date, timedelta

import pandas as pd
from jinja2 import Environment, FileSystemLoader, select_autoescape

from db import ROOT, connect

WEEKLY_MIN_MOVES = 3


def plain_views(s):
    """"-27% · 3" → "27% fewer", for the email table."""
    v = (s or "").split(" · ")[0]
    if v.startswith("≈"):
        return "About usual"
    return f"{v[1:]} fewer" if v[:1] == "-" else f"{v[1:]} more" if v[:1] == "+" else "–"


def plain_offers(s):
    """"free trial (11), % off (7)" → "free trial, percent off"."""
    return re.sub(r" \(\d+\)", "", s).replace("% off", "percent off")


def main():
    b = json.loads((ROOT / "outputs" / "client_brief.json").read_text())
    conn = connect()
    end = date.fromisoformat(b["period_end"])
    act = pd.read_sql_query("SELECT competitor, channel, published FROM competitor_activity", conn)
    act["published"] = pd.to_datetime(act.published).dt.date
    week_moves = (act.published >= end - timedelta(days=6)).sum()

    if week_moves >= WEEKLY_MIN_MOVES:
        cadence, start = "weekly", end - timedelta(days=6)
        note = f"Weekly update: {week_moves} competitor moves this week."
    else:
        cadence, start = "monthly", end - timedelta(days=29)
        note = (f"Quiet week ({week_moves} competitor move{'s' if week_moves != 1 else ''}), so this is your monthly "
                f"summary. You get a weekly email only when competitors make {WEEKLY_MIN_MOVES}+ moves in a week.")
    period = f"{start:%-d %b} – {end:%-d %b %Y}"

    available = [c for c in b["creator_list"] if c["status"] == "Available"]
    rival = max(b["competitor_summary"], key=lambda c: c.get("videos", 0))
    headline = (f"{len(available)} creators are open to you; {rival['competitor']} is your "
                f"busiest competitor on YouTube")
    results = pd.read_sql_query("""SELECT channel, competitor, AVG(perf_index) p FROM competitor_activity
                                   WHERE perf_index IS NOT NULL GROUP BY 1, 2""", conn)
    worked = int((results.p >= 0.95).sum())
    w = results.sort_values("p").iloc[0]
    weakest = f"{w.channel} ({w.competitor}, {round(100 * (1 - w.p))}% fewer views than usual)"
    reac = pd.read_sql_query("""SELECT s.brand, COUNT(*) n, AVG(l.tone='positive') - AVG(l.tone='negative') net
        FROM comment_labels l JOIN sponsor_comments sc USING(comment_id)
        JOIN sponsorships s ON s.video_id = sc.video_id AND s.role = 'video_sponsor'
        WHERE s.category = 'ai_tool' AND l.about <> 'not_about_sponsor' GROUP BY 1 HAVING n >= 10""", conn)
    reac = reac.sort_values("net")
    best, worst = ", ".join(reac.brand.tail(2)[::-1]), ", ".join(reac.brand.head(2))
    crowded = [c["creator"] for c in b["creator_list"] if c["status"] == "Crowded"]

    effect = json.loads((ROOT / "outputs" / "report_facts.json").read_text())["view_effect_vs_unsponsored"]
    y, m, d = map(int, conn.execute("SELECT MAX(date(captured_at)) FROM video_stats").fetchone()[0].split("-"))
    refreshed = f"{date(y, m, d):%-d %b %Y}"
    tracked = conn.execute("SELECT COUNT(*) FROM channels").fetchone()[0]
    env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape(["html", "j2"]))
    ctx = dict(b=b, cadence=cadence, period=period, headline=headline, cadence_note=note, tracked=tracked,
               available=available, results=results, worked=worked, weakest=weakest, best=best, worst=worst,
               crowded=crowded, effect=effect, refreshed=refreshed,
               plain_views=plain_views, plain_offers=plain_offers)
    charts = ROOT / "outputs" / "charts"
    embed = lambda n: "data:image/png;base64," + base64.b64encode((charts / n).read_bytes()).decode()  # noqa: E731
    tpl = env.get_template("digest.html.j2")
    (ROOT / "outputs" / "digest_preview.html").write_text(tpl.render(**ctx, img=embed))
    (ROOT / "outputs" / "digest_email.html").write_text(tpl.render(**ctx, img=lambda n: f"cid:{n.split('.')[0]}"))
    week = f"{end - timedelta(days=6):%-d %B} to {end:%-d %B}"
    meta = {"week": week, "cadence": cadence, "period": period, "headline": headline,
            "subject": f"{b['client']} · Sponsor Scout {cadence} · {headline}"}
    (ROOT / "outputs" / "digest_meta.json").write_text(json.dumps(meta, indent=2))
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()

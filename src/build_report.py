"""Step 7c: assemble the HTML email report from the facts, AI summary, charts and shortlist.

Produces two versions of the same page:
  outputs/report_preview.html   charts embedded in the file (open in any browser)
  outputs/report_email.html     charts referenced as embedded attachments (cid:) for sending

Run:  .venv/bin/python src/build_report.py
"""

import base64
import json

import pandas as pd
from jinja2 import Environment, FileSystemLoader, select_autoescape

from db import ROOT

CHARTS = [
    ("1_view_effect.png", "A sponsor read inside a normal video showed no clear drop in views. Whole videos about a sponsor's "
                          "product got far fewer views than the creator's usual. Association, not proof: creators may "
                          "sponsor less popular topics."),
    ("2_categories_by_segment.png", "AI tools now sponsor every kind of tech creator, including nearly half of productivity sponsor reads."),
    ("4_top_brands.png", "Dev-tool and AI-tool brands dominate the most active sponsors."),
    ("3_reception_by_segment.png", "Developer audiences are warmest to sponsors; AI-channel audiences are the most negative, "
                                   "often raising ad fatigue and 'is this paid opinion?' concerns."),
]


def why(r) -> str:
    bits = []
    if r.reception_score >= 70:
        bits.append("viewers react well to sponsors")
    if r.engagement_score >= 70:
        bits.append("highly engaged audience")
    if r.availability_score >= 70:
        bits.append("few sponsors so far")
    if pd.notna(r.ad_tolerance_score) and r.ad_tolerance_score >= 70:
        bits.append("ad segments do well vs their usual views")
    if r.reach_score >= 70:
        bits.append("strong reach")
    if r.availability_score < 25:
        bits.append("but almost every video already sponsored")
    if r.n_competitors == 0:
        bits.append("no AI-tool rivals")
    return "; ".join(bits[:3]) or "solid all-round"


def main():
    f = json.loads((ROOT / "outputs" / "report_facts.json").read_text())
    s = json.loads((ROOT / "outputs" / "report_summary.json").read_text())
    sl = pd.read_csv(ROOT / "outputs" / "tables" / "shortlist_ai_productivity_app.csv")
    sl = sl[sl.evidence == "Recommended"].head(5)
    shortlist = [{"handle": r.handle, "segment": r.segment, "score": int(r.score_balanced),
                  "rivals": int(r.n_competitors), "why": why(r)} for r in sl.itertuples()]

    env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape(["html", "j2"]))
    tpl = env.get_template("report.html.j2")
    def embedded(n):  # chart baked into the HTML, so the preview file works on its own
        data = base64.b64encode((ROOT / "outputs" / "charts" / n).read_bytes()).decode()
        return f"data:image/png;base64,{data}"

    for name, img in [("report_preview.html", embedded),
                      ("report_email.html", lambda n: f"cid:{n.split('.')[0]}")]:
        html = tpl.render(f=f, s=s, charts=CHARTS, shortlist=shortlist, img=img)
        (ROOT / "outputs" / name).write_text(html)
    print("Built outputs/report_preview.html and outputs/report_email.html")


if __name__ == "__main__":
    main()

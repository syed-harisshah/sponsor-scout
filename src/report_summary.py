"""Step 7b: gather the report's key numbers, and have Claude write the summary text from them.

1. facts()   collects every number the report uses (from the database and outputs/tables)
2. Claude Haiku turns those facts into a headline, 3 summary bullets and 3 recommendations
3. NUMBER CHECK: every number in Claude's text must appear in the facts; otherwise retry,
   and if it still fails, fall back to a plain template. The AI can phrase, never invent.

Run:  .venv/bin/python src/report_summary.py   → outputs/report_facts.json, outputs/report_summary.json
"""

import json
import re
from datetime import date

import anthropic
import pandas as pd
from dotenv import load_dotenv

from db import ROOT, connect

load_dotenv()
MODEL = "claude-haiku-5-5"
T = ROOT / "outputs" / "tables"


def facts() -> dict:
    conn = connect()
    one = lambda sql: conn.execute(sql).fetchone()[0]  # noqa: E731
    long_form = one("SELECT COUNT(*) FROM videos WHERE included=1")
    sponsored = one("SELECT SUM(is_sponsored) FROM sponsor_detection")
    named = one("SELECT SUM(disclosure_group IN ('text_only','both')) FROM sponsor_detection")
    gap = one("SELECT SUM(disclosure_group='text_only') FROM sponsor_detection")
    reg = pd.read_csv(T / "regression_by_sponsor_type.csv").set_index("label")
    roster = pd.read_csv(T / "brand_roster.csv")
    cats = pd.read_sql_query("""SELECT category, COUNT(*) n FROM sponsorships WHERE role='video_sponsor'
                                GROUP BY 1""", conn).set_index("category").n
    rec = pd.read_sql_query("""SELECT c.segment, ROUND(100.0*AVG(l.tone='positive')) pos, ROUND(100.0*AVG(l.tone='negative')) neg
        FROM comment_labels l JOIN sponsor_comments s USING(comment_id) JOIN videos v ON v.video_id=s.video_id
        JOIN channels c USING(channel_id) WHERE l.about<>'not_about_sponsor' GROUP BY 1""", conn).set_index("segment")
    host = pd.read_sql_query("""SELECT ROUND(100.0*AVG(l.tone='negative')) neg FROM comment_labels l
        JOIN sponsor_comments s USING(comment_id) JOIN sponsorships sp ON sp.video_id=s.video_id AND sp.role='video_sponsor'
        WHERE sp.brand='Hostinger' AND l.about<>'not_about_sponsor'""", conn).neg[0]
    short = pd.read_csv(T / "shortlist_ai_productivity_app.csv")
    short["rank"] = range(1, len(short) + 1)
    rec_list = short[short.evidence == "Recommended"].head(4)
    crowded = short.sort_values("n_competitors", ascending=False).head(4)
    n_sp = int(cats.sum())
    lo, hi = conn.execute("SELECT MIN(date(published_at)), MAX(date(published_at)) FROM videos").fetchone()
    lo, hi = date.fromisoformat(lo), date.fromisoformat(hi)
    return {
        "dataset": {"creators": one("SELECT COUNT(*) FROM channels"), "long_form_videos": long_form, "comments_collected": one("SELECT COUNT(*) FROM comments"),
                    "window": f"{lo:%-d %b} - {hi:%-d %b %Y}", "from": str(lo), "to": str(hi)},
        "sponsorship_rate": {"sponsored_videos": int(sponsored), "pct_sponsored": round(100 * sponsored / long_form),
                             "named_sponsor_but_paid_box_not_ticked_pct": round(100 * gap / named)},
        "view_effect_vs_unsponsored": {
            "ad_segment_pct": round(reg.loc["Ad segment in a normal video", "effect_pct"]),
            "ad_segment_clear_difference": bool(reg.loc["Ad segment in a normal video", "p_value"] < 0.05),
            "dedicated_video_pct": round(reg.loc["Dedicated sponsor video", "effect_pct"]),
            "dedicated_range_pct": [round(reg.loc["Dedicated sponsor video", "ci_low_pct"]),
                                    round(reg.loc["Dedicated sponsor video", "ci_high_pct"])],
            "dedicated_clear_difference": bool(reg.loc["Dedicated sponsor video", "p_value"] < 0.05)},
        "sponsors": {"sponsorships": n_sp, "brands": int(roster.brand.nunique()),
                     "ai_tool_sponsorships": int(cats["ai_tool"]), "ai_tool_pct": round(100 * cats["ai_tool"] / n_sp),
                     "vpn_security_pct": round(100 * cats["vpn_security"] / n_sp),
                     "top_brands": [{"brand": r.brand, "creators": int(r.creators), "videos": int(r.videos)}
                                    for r in roster.head(5).itertuples()],
                     "hostinger_negative_comment_pct": int(host)},
        "viewer_reception_pct": {seg: {"positive": int(r.pos), "negative": int(r.neg)} for seg, r in rec.iterrows()},
        "client": "fictional AI productivity app",
        "shortlist_recommended": [{"recommended_rank": i, "creator": r.handle, "segment": r.segment,
                                   "shortlist_score_0_100": int(r.score_balanced), "ai_tool_competitors": int(r.n_competitors)}
                                  for i, (_, r) in enumerate(rec_list.iterrows(), 1)],
        "most_crowded_creators": [{"creator": r.handle, "ai_tool_sponsors_6m": int(r.n_competitors),
                                   "overall_shortlist_rank": int(r["rank"]), "out_of": len(short)} for _, r in crowded.iterrows()],
        "accuracy": {"sponsor_detection_holdout_accuracy_pct": 91, "brand_extraction_pct": 94,
                     "comment_labels_all_correct_pct": 93},
    }


SCHEMA = {
    "type": "object",
    "properties": {
        "headline": {"type": "string"},
        "summary": {"type": "array", "items": {"type": "string"}},
        "recommendations": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["headline", "summary", "recommendations"],
    "additionalProperties": False,
}

SYSTEM = """You write the top of a one-page marketing intelligence email for a brand partnerships team.
Use ONLY the facts provided. Every number you write must appear in the facts exactly (you may add a % sign).
Do not calculate new numbers. Do not claim cause and effect: say "associated with", "got", "drew", not "caused".
Plain English, no jargon, short sentences. Write thousands with commas (1,022).

Write:
- headline: one sentence for the client's decision-maker: the single most useful "so what" for choosing
  creators (e.g. where competitors crowd in and how those audiences react), max 20 words
- summary: exactly 3 bullets, each one finding with its number (max 30 words each)
- recommendations: exactly 3 bullets for the client (the fictional AI productivity app), each an action
  starting with a verb, naming creators where relevant (max 30 words each)"""


def numbers_in(text: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d,]*\.?\d*", text)}


def check(summary: dict, fct: dict) -> set[str]:
    allowed = numbers_in(json.dumps(fct)) | {"1", "2", "3", "4"}
    used = numbers_in(" ".join([summary["headline"], *summary["summary"], *summary["recommendations"]]))
    # creator handles contain no digits we care about; allow digits that are part of the allowed set
    return {n for n in used if n.lstrip("-") not in allowed and n not in allowed}


def main():
    fct = facts()
    (ROOT / "outputs").mkdir(exist_ok=True)
    (ROOT / "outputs" / "report_facts.json").write_text(json.dumps(fct, indent=2))
    client = anthropic.Anthropic()
    for attempt in (1, 2):
        msg = client.messages.create(
            model=MODEL, max_tokens=4000, system=SYSTEM,
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
            messages=[{"role": "user", "content": json.dumps(fct)}])
        summary = json.loads(next(b.text for b in msg.content if b.type == "text"))
        bad = check(summary, fct)
        print(f"Attempt {attempt}: numbers not found in facts → {sorted(bad) or 'none ✓'}")
        if not bad:
            break
    else:
        summary = {"headline": "Sponsor Scout report (AI summary failed the number check; see tables below)",
                   "summary": [], "recommendations": []}
    summary["number_check"] = "passed" if not check(summary, fct) else "failed"
    (ROOT / "outputs" / "report_summary.json").write_text(json.dumps(summary, indent=2))
    print("\nHEADLINE:", summary["headline"])
    print("\nSUMMARY:"); [print(" •", s) for s in summary["summary"]]
    print("\nRECOMMENDATIONS:"); [print(" •", s) for s in summary["recommendations"]]


if __name__ == "__main__":
    main()

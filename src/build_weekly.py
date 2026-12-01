"""Build the short weekly digest email: AI 'this week in 30 seconds' (number-checked) + 4 short sections.

Reads outputs/weekly_facts.json (from weekly_digest.py), writes:
  outputs/weekly_summary.json     the AI text + number-check result
  outputs/weekly_preview.html     open in any browser
  outputs/weekly_email.html       the version that gets sent

Run:  .venv/bin/python src/build_weekly.py
"""

import json

import anthropic
import pandas as pd
from dotenv import load_dotenv
from jinja2 import Environment, FileSystemLoader, select_autoescape

from db import ROOT, connect
from report_summary import check
from weekly_digest import CAT, SEG

load_dotenv()
MODEL = "claude-haiku-5-5"

SCHEMA = {
    "type": "object",
    "properties": {
        "subject_hook": {"type": "string"},
        "bullets": {"type": "array", "items": {"type": "string"}},
        "action": {"type": "string"},
    },
    "required": ["subject_hook", "bullets", "action"],
    "additionalProperties": False,
}

SYSTEM = """You write the top of a WEEKLY digest email for the brand partnerships manager of the client named in the facts.
They will spend 30 seconds on this part. Use ONLY the facts; every number must appear in the facts exactly.
Don't calculate new numbers. Don't claim cause and effect. Plain English, short sentences, no jargon.
Name creators and brands. Write thousands with commas.

- subject_hook: 4-8 words for the email subject, the week's main story (no numbers needed)
- bullets: exactly 3 bullets, max 25 words each: (1) the market this week vs the previous 4 weeks,
  (2) the most important competitor move in the client's category, (3) the most useful creator opportunity or risk
- action: ONE concrete thing the client should do this week, starting with a verb, max 30 words"""


def category_guide(conn) -> list[dict]:
    """Each category, its definition and the brands that sponsored the most creators in it."""
    from extract_sponsors import CATEGORIES
    df = pd.read_sql_query("""SELECT s.category, s.brand, COUNT(DISTINCT v.channel_id) creators
                              FROM sponsorships s JOIN videos v USING(video_id) WHERE s.role='video_sponsor'
                              GROUP BY 1, 2""", conn)
    out = []
    for cat, grp in df.groupby("category"):
        if cat == "unknown":
            continue
        top = grp.sort_values("creators", ascending=False).brand.head(4).tolist()
        out.append({"name": CAT[cat], "what": CATEGORIES[cat].split(" (e.g.")[0], "examples": ", ".join(top),
                    "n": int(grp.creators.sum())})
    return sorted(out, key=lambda x: -x["n"])


def coverage(conn) -> list[dict]:
    df = pd.read_sql_query("SELECT segment, handle FROM channels ORDER BY subscribers DESC", conn)
    return [{"segment": SEG[s], "n": len(g), "creators": ", ".join(g.handle.head(6)) + (", …" if len(g) > 6 else "")}
            for s, g in df.groupby("segment", sort=False)]


def main():
    facts = json.loads((ROOT / "outputs" / "weekly_facts.json").read_text())
    client = anthropic.Anthropic()
    for attempt in (1, 2):
        msg = client.messages.create(
            model=MODEL, max_tokens=3000, system=SYSTEM,
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
            messages=[{"role": "user", "content": json.dumps(facts)}])
        s = json.loads(next(b.text for b in msg.content if b.type == "text"))
        bad = check({"headline": s["subject_hook"], "summary": s["bullets"], "recommendations": [s["action"]]}, facts)
        print(f"Attempt {attempt}: numbers not in facts → {sorted(bad) or 'none ✓'}")
        if not bad:
            break
    else:
        s = {"subject_hook": "this week's sponsorship moves", "bullets": [], "action": ""}
    s["number_check"] = "passed" if not bad else "failed"
    (ROOT / "outputs" / "weekly_summary.json").write_text(json.dumps(s, indent=2))

    conn = connect()
    env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape(["html", "j2"]))
    html = env.get_template("weekly.html.j2").render(f=facts, s=s, cats=category_guide(conn), cov=coverage(conn))
    for name in ["weekly_preview.html", "weekly_email.html"]:
        (ROOT / "outputs" / name).write_text(html)
    print("\nSUBJECT: Sponsor Scout weekly ·", s["subject_hook"])
    for b in s["bullets"]:
        print(" •", b)
    print(" →", s["action"])


if __name__ == "__main__":
    main()

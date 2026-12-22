"""Competitor-led discovery: find YouTube creators that the client's COMPETITORS are sponsoring.

For each competitor in config/client.yaml:
  1. SEARCH   YouTube for recent videos mentioning it as a sponsor (search.list; free allowance ~100/day)
  2. RULES    the competitor's name must sit on a line with sponsor wording, a promo offer or an ad read
              ("not sponsored / not affiliated" lines are rejected)
  3. CLAUDE   double-checks each candidate: is THIS competitor the paid sponsor of THIS video?
              (catches e.g. "Our sponsor is meetergo... unlike Otter")
  4. FILTER   long-form (3+ min) videos from creators with 20k+ subscribers

Saved to the database: discovery_hits (every candidate + why it was kept or dropped).
Run:  .venv/bin/python src/discover_creators.py
"""

import json
import re
from datetime import datetime, timedelta, timezone

import anthropic
import pandas as pd
import yaml
from dotenv import load_dotenv

from db import ROOT, connect
from detect_sponsors import CTA, IGNORE_STRONG, NEGATED, OFFER, STRONG
from youtube_client import YouTubeClient

load_dotenv()
DAYS, MIN_SUBS, MIN_SECONDS = 90, 20_000, 180
MODEL = "claude-haiku-5-5"

CHECK_SCHEMA = {
    "type": "object",
    "properties": {
        "is_paid_sponsor": {"type": "boolean"},
        "deal_type": {"type": "string", "enum": ["sponsored", "affiliate_partner", "none"]},
        "reason": {"type": "string"},
    },
    "required": ["is_paid_sponsor", "deal_type", "reason"],
    "additionalProperties": False,
}
CHECK_SYSTEM = """You check YouTube video descriptions for a sponsorship study.
Answer whether the named BRAND is a paid sponsor / brand partner of THIS video: it is named as sponsor or
partner, or the description carries the brand's own promo offer, discount, free trial or tracked ad-read link.
Answer false if the brand is only mentioned, compared, reviewed without a deal, covered as news, listed as one of
many tools, or if the text says it is NOT sponsored/affiliated, or if a DIFFERENT brand is the sponsor.
A brand-run affiliate or partner program (the brand's OWN tracked link or code, e.g. affiliate.notion.so,
granola.ai?via=..., "our partner link") COUNTS as a brand partnership: is_paid_sponsor = true, deal_type =
affiliate_partner. An explicit "sponsored by / thanks to X for sponsoring / #ad" is deal_type = sponsored.
If not a brand deal, deal_type = none. Give a short reason (max 15 words)."""


def queries(brand: str) -> list[str]:
    return [f'"sponsored by {brand}"', f'"{brand}" sponsor']


def rule_check(desc: str, brand: str) -> str | None:
    """The line that suggests `brand` sponsors this video, or None."""
    name = re.escape(brand.split(".")[0])                         # "Otter.ai" also matches "Otter"
    pat = re.compile(rf"(?i)(?<![\w]){name}(?![\w])")
    lines = [l.strip() for l in (desc or "").splitlines() if l.strip()]
    for i, line in enumerate(lines):
        if not pat.search(line) or NEGATED.search(line) or IGNORE_STRONG.search(line):
            continue
        if STRONG.search(line) or OFFER.search(line) or (i < 3 and CTA.search(line)):
            return line[:200]
    return None


def duration_s(iso: str) -> int:
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    return sum(int(x or 0) * k for x, k in zip(m.groups(), [86400, 3600, 60, 1])) if m else 0


def main():
    cfg = yaml.safe_load((ROOT / "config" / "client.yaml").read_text())
    yt, claude, conn = YouTubeClient(), anthropic.Anthropic(), connect()
    since = (datetime.now(timezone.utc) - timedelta(days=DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = []
    for comp in cfg["competitors"]:
        ids = set()
        for q in queries(comp):
            page = yt._get("search", {"part": "snippet", "q": q, "type": "video", "maxResults": 50,
                                      "publishedAfter": since, "relevanceLanguage": "en"})
            ids |= {it["id"]["videoId"] for it in page.get("items", [])}
        for v in yt.videos(sorted(ids)):
            sn = v["snippet"]
            proof = rule_check(sn.get("description", ""), comp)
            if proof:
                rows.append({"competitor": comp, "video_id": v["id"], "channel_id": sn["channelId"],
                             "channel": sn["channelTitle"], "title": sn["title"], "published": sn["publishedAt"][:10],
                             "seconds": duration_s(v["contentDetails"].get("duration")),
                             "views": int(v.get("statistics", {}).get("viewCount", 0)),
                             "paid_box": int(v.get("paidProductPlacementDetails", {}).get("hasPaidProductPlacement", False)),
                             "proof": proof, "description": sn.get("description", "")[:4000]})
        print(f"  {comp:<14} {len(ids):>3} search results → {sum(r['competitor'] == comp for r in rows):>3} rule matches")

    df = pd.DataFrame(rows).drop_duplicates(["competitor", "video_id"])
    subs = {}
    for i in range(0, df.channel_id.nunique(), 50):
        for c in yt.channels_by_ids(sorted(df.channel_id.unique())[i:i + 50]):
            subs[c["id"]] = int(c["statistics"].get("subscriberCount", 0))
    df["subscribers"] = df.channel_id.map(subs).fillna(0).astype(int)

    # Claude double-check, only on candidates that pass the size/length filter (saves cost)
    df["size_ok"] = (df.subscribers >= MIN_SUBS) & (df.seconds >= MIN_SECONDS)
    df["claude_ok"], df["claude_reason"], df["deal_type"] = None, None, None
    # Videos Claude already judged keep their answer: cheaper, and results don't flip between runs
    has_old = conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'discovery_hits'").fetchone()
    old = pd.read_sql_query("SELECT * FROM discovery_hits", conn) if has_old else pd.DataFrame()
    judged = {(r.competitor, r.video_id): r for r in old.itertuples() if r.size_ok and r.claude_ok is not None} if len(old) else {}
    for i, r in df[df.size_ok].iterrows():
        if prev := judged.get((r.competitor, r.video_id)):
            df.at[i, "claude_ok"], df.at[i, "claude_reason"] = bool(prev.claude_ok), prev.claude_reason
            df.at[i, "deal_type"] = prev.deal_type
            continue
        msg = claude.messages.create(
            model=MODEL, max_tokens=1500, system=CHECK_SYSTEM,
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": CHECK_SCHEMA}},
            messages=[{"role": "user", "content": f"BRAND: {r.competitor}\nTITLE: {r.title}\nDESCRIPTION:\n{r.description}"}])
        ans = json.loads(next(b.text for b in msg.content if b.type == "text"))
        df.at[i, "claude_ok"], df.at[i, "claude_reason"] = ans["is_paid_sponsor"], ans["reason"]
        df.at[i, "deal_type"] = ans["deal_type"]
    df["kept"] = df.size_ok & (df.claude_ok == True)  # noqa: E712
    # A search only goes back 90 days. Keep earlier confirmed deals until they leave the 6-month window
    if len(old):
        cut, seen = f"{datetime.now(timezone.utc) - timedelta(days=182):%Y-%m-%d}", set(zip(df.competitor, df.video_id))
        is_new = pd.Series([k not in seen for k in zip(old.competitor, old.video_id)], index=old.index)
        keep = old[(old.kept == 1) & (old.published >= cut) & is_new]
        if len(keep):
            df = pd.concat([df, keep.drop(columns=["found_at"]).astype({"kept": bool, "size_ok": bool})], ignore_index=True)
    df["found_at"] = datetime.now(timezone.utc).isoformat()
    df = df.astype({"kept": bool, "size_ok": bool})
    df.drop(columns=["description"]).to_sql("discovery_hits", conn, if_exists="replace", index=False)
    conn.commit()

    k = df[df.kept]
    print(f"\nRule matches: {len(df)} · passed size/length filter: {df.size_ok.sum()} · "
          f"confirmed by Claude: {len(k)} · creators: {k.channel_id.nunique()}")
    print(f"YouTube quota: {yt.units_used} units\n")
    for r in df[df.size_ok].sort_values(["competitor", "kept"], ascending=[True, False]).itertuples():
        print(f"{'✅' if r.kept else '❌'} {r.competitor:<12} {r.channel[:24]:<24} {r.subscribers:>9,}  [{r.deal_type}] {r.claude_reason}")


if __name__ == "__main__":
    main()

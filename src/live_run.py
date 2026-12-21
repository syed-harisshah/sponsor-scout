"""Live run: a small, capped competitor analysis for ANY brand, started from the dashboard.

Self-contained (no private database needed), so it can run on GitHub Actions:
  1. Search YouTube for each competitor's sponsorships (last 90 days)
  2. Rules + Claude double-check: is this competitor really the paid sponsor / partner?
  3. Keep long-form videos from creators with 20k+ subscribers (max 15 creators)
  4. For each creator: views on the sponsored video vs their usual, niche (Claude)
  5. Viewer reactions to the sponsor (Claude, capped)
  6. Cross-check the published creator list (dashboard/data.js) for who is still free of these competitors

Caps keep a run to roughly US$0.02-0.10 of Claude and a few hundred YouTube units.

Run:  python src/live_run.py --run-id test1 --brand "Calmly" --description "meditation app" \
                             --competitors "Headspace, Calm"
Output: dashboard/runs/<run-id>.json
"""

import argparse
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import anthropic
import pandas as pd
from dotenv import load_dotenv

from collect import classify, parse_duration
from detect_sponsors import CTA, IGNORE_STRONG, NEGATED, OFFER, STRONG
from discover_creators import CHECK_SCHEMA, CHECK_SYSTEM
from find_sponsor_comments import SPONSOR_TALK
from label_comments import SCHEMA as LABEL_SCHEMA, SYSTEM as LABEL_SYSTEM
from youtube_client import CommentsDisabled, YouTubeClient

load_dotenv()
ROOT = Path(__file__).resolve().parent.parent
MODEL = "claude-haiku-5-5"
DAYS, MIN_SUBS, MIN_SECONDS = 90, 20_000, 180
MAX_COMPETITORS, MAX_CREATORS, MAX_CHECKS, MAX_LABELS = 5, 15, 40, 120
NICHES = ["AI & tech news", "Productivity & work", "Business & careers", "Software development",
          "Consumer tech reviews", "Education & study", "Science & documentary", "Cars & travel",
          "Lifestyle & wellness", "Gaming", "Entertainment", "Other"]


def ask(client, system, content, schema):
    msg = client.messages.create(model=MODEL, max_tokens=1500, system=system,
                                 messages=[{"role": "user", "content": content}],
                                 output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}})
    return json.loads(next(b.text for b in msg.content if b.type == "text"))


def rule_check(desc: str, brand: str) -> str | None:
    pat = re.compile(rf"(?i)(?<![\w]){re.escape(brand.split('.')[0])}(?![\w])")
    lines = [l.strip() for l in (desc or "").splitlines() if l.strip()]
    for i, line in enumerate(lines):
        if pat.search(line) and not NEGATED.search(line) and not IGNORE_STRONG.search(line) and (
                STRONG.search(line) or OFFER.search(line) or (i < 3 and CTA.search(line))):
            return line[:200]
    return None


def size(n):
    return f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n / 1e3:.0f}k"


def check_keys():
    """Test both API keys before starting, so a bad key gives a clear message (never the key itself)."""
    problems = []
    for name in ("YOUTUBE_API_KEY", "ANTHROPIC_API_KEY"):
        os.environ[name] = os.environ.get(name, "").strip()      # stray spaces/newlines from copy-paste
        if not os.environ[name]:
            problems.append(f"{name} is missing")
    if not problems:
        try:
            YouTubeClient()._get("i18nRegions", {"part": "snippet"})
        except Exception as e:
            problems.append(f"YOUTUBE_API_KEY was rejected: {e}")
        try:
            anthropic.Anthropic().models.retrieve(MODEL)
        except Exception as e:
            problems.append(f"ANTHROPIC_API_KEY was rejected: {e}")
    if problems:
        fail(" | ".join(problems))


def fail(message: str):
    """Stop with one readable line; '::error::' makes GitHub show it on the run page. Keys are redacted."""
    for name in ("YOUTUBE_API_KEY", "ANTHROPIC_API_KEY"):
        if os.environ.get(name):
            message = message.replace(os.environ[name], "[key]")
    raise SystemExit("::error::" + " ".join(message.split())[:500])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--brand", required=True)
    ap.add_argument("--description", default="")
    ap.add_argument("--competitors", required=True, help="comma-separated")
    a = ap.parse_args()
    run_id = re.sub(r"[^\w-]", "", a.run_id)[:40]
    comps = [c.strip()[:40] for c in a.competitors.split(",") if c.strip()][:MAX_COMPETITORS]
    out_path = ROOT / "dashboard" / "runs" / f"{run_id}.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    check_keys()
    t0, now = time.time(), datetime.now(timezone.utc)
    yt, claude = YouTubeClient(), anthropic.Anthropic()
    since = (now - timedelta(days=DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    log = []

    # 1-2. search + rules
    cands = []
    for comp in comps:
        # Two search orders: "relevance" finds the most sponsorships but favours popular videos;
        # "date" (newest first) is an unbiased sample. Performance is measured on the unbiased one only.
        found_by = {}
        for q, order in [(f'"sponsored by {comp}"', "relevance"), (f'"sponsored by {comp}"', "date"),
                         (f'"{comp}" sponsor', "relevance")]:
            page = yt._get("search", {"part": "snippet", "q": q, "type": "video", "maxResults": 50,
                                      "publishedAfter": since, "relevanceLanguage": "en", "order": order})
            for it in page.get("items", []):
                found_by.setdefault(it["id"]["videoId"], set()).add(order)
        ids = set(found_by)
        hits = 0
        for v in yt.videos(sorted(ids)):
            sn = v["snippet"]
            proof = rule_check(sn.get("description", ""), comp)
            secs = parse_duration(v["contentDetails"].get("duration"))
            if proof and secs >= MIN_SECONDS:
                hits += 1
                cands.append({"competitor": comp, "video_id": v["id"], "channel_id": sn["channelId"],
                              "channel": sn["channelTitle"], "title": sn["title"], "published": sn["publishedAt"][:10],
                              "views": int(v.get("statistics", {}).get("viewCount", 0)),
                              "unbiased": "date" in found_by[v["id"]],
                              "description": sn.get("description", "")[:4000], "proof": proof})
        log.append(f"{comp}: {len(ids)} search results, {hits} possible sponsorships")
    df = pd.DataFrame(cands)
    result = {"run_id": run_id, "brand": a.brand, "description": a.description, "competitors": comps,
              "created": now.isoformat(), "log": log, "sponsorships": [], "summary": [], "still_free": []}
    if df.empty:
        result["note"] = "No sponsorships found for these competitors on YouTube in the last 90 days."
        out_path.write_text(json.dumps(result, indent=1))
        return print(result["note"])

    # 3. size filter, then Claude double-check (capped)
    subs = {}
    for i in range(0, df.channel_id.nunique(), 50):
        for c in yt.channels_by_ids(sorted(df.channel_id.unique())[i:i + 50]):
            subs[c["id"]] = (int(c["statistics"].get("subscriberCount", 0)), c["snippet"].get("customUrl", ""),
                             c["snippet"].get("description", "")[:500])
    df["subscribers"] = df.channel_id.map(lambda x: subs.get(x, (0,))[0])
    df["handle"] = df.channel_id.map(lambda x: subs.get(x, (0, ""))[1])
    df = df[df.subscribers >= MIN_SUBS].sort_values("subscribers", ascending=False).head(MAX_CHECKS)
    keep = []
    for r in df.itertuples():
        ans = ask(claude, CHECK_SYSTEM, f"BRAND: {r.competitor}\nTITLE: {r.title}\nDESCRIPTION:\n{r.description}", CHECK_SCHEMA)
        if ans["is_paid_sponsor"]:
            keep.append({**r._asdict(), "deal_type": ans["deal_type"], "why": ans["reason"]})
    k = pd.DataFrame(keep)
    log.append(f"Claude confirmed {len(k)} of {len(df)} candidates from 20k+ subscriber creators")
    if k.empty:
        result["note"] = "Candidates were found but none were confirmed as paid sponsorships."
        out_path.write_text(json.dumps(result, indent=1))
        return print(result["note"])
    top_channels = k.groupby("channel_id").subscribers.max().sort_values(ascending=False).head(MAX_CREATORS).index
    k = k[k.channel_id.isin(top_channels)]

    # 4. per creator: usual views + niche
    niche_schema = {"type": "object", "properties": {"niche": {"type": "string", "enum": NICHES}},
                    "required": ["niche"], "additionalProperties": False}
    usual, niche = {}, {}
    for ch in top_channels:
        vids = yt.videos(yt.uploads_since(ch.replace("UC", "UU", 1), (now - timedelta(days=120)).strftime("%Y-%m-%dT%H:%M:%SZ")))
        base = [int(v["statistics"].get("viewCount", 0)) for v in vids
                if classify(v, parse_duration(v["contentDetails"].get("duration")))[0]
                and (now - datetime.fromisoformat(v["snippet"]["publishedAt"].replace("Z", "+00:00"))).days >= 14]
        usual[ch] = pd.Series(base).median() if len(base) >= 6 else None
        titles = "\n".join(v["snippet"]["title"] for v in vids[:10])
        niche[ch] = ask(claude, "Classify this YouTube channel into one niche.",
                        f"CHANNEL: {k[k.channel_id == ch].channel.iloc[0]}\nABOUT: {subs[ch][2]}\nRECENT VIDEOS:\n{titles}",
                        niche_schema)["niche"]

    # 5. viewer reactions (capped)
    labelled = 0
    tones = {}
    for r in k.itertuples():
        if labelled >= MAX_LABELS:
            break
        try:
            items = yt.top_comments(r.video_id)
        except (CommentsDisabled, RuntimeError):
            items = []
        name = re.compile(rf"(?i)(?<!\w){re.escape(r.competitor.split('.')[0])}(?!\w)")
        for it in items:
            c = it["snippet"]["topLevelComment"]["snippet"]
            if c.get("authorChannelId", {}).get("value") == r.channel_id:
                continue
            text = c.get("textDisplay", "")
            if (name.search(text) or SPONSOR_TALK.search(text)) and labelled < MAX_LABELS:
                lab = ask(claude, LABEL_SYSTEM, f"VIDEO TITLE: {r.title}\nSPONSOR(S): {r.competitor}\nCOMMENT: {text[:1200]}", LABEL_SCHEMA)
                labelled += 1
                if lab["about"] != "not_about_sponsor":
                    tones.setdefault(r.video_id, []).append(lab["tone"])

    # 6. results
    rows = []
    for r in k.itertuples():
        age = (now - datetime.fromisoformat(r.published + "T00:00:00+00:00")).days
        perf = (r.views / usual[r.channel_id]) if usual.get(r.channel_id) and age >= 14 else None
        t = tones.get(r.video_id, [])
        rows.append({"competitor": r.competitor, "creator": r.channel, "handle": r.handle, "subscribers": int(r.subscribers),
                     "niche": niche[r.channel_id], "published": r.published, "title": r.title, "video_id": r.video_id,
                     "deal_type": r.deal_type, "views_vs_usual": float(round(perf, 2)) if perf else None,
                     "comments": len(t), "positive": t.count("positive"), "negative": t.count("negative"),
                     "unbiased_sample": bool(r.unbiased)})
    res = pd.DataFrame(rows)
    for comp in comps:
        s = res[res.competitor == comp]
        if s.empty:
            result["summary"].append({"competitor": comp, "creators": 0})
            continue
        n = int(s.comments.sum())
        result["summary"].append({
            "competitor": comp, "creators": int(s.creator.nunique()), "videos": len(s),
            "paid": int((s.deal_type == "sponsored").sum()), "affiliate": int((s.deal_type != "sponsored").sum()),
            "niches": ", ".join(s.drop_duplicates("creator").niche.value_counts().index[:3]),
            "size_range": f"{size(s.subscribers.min())}–{size(s.subscribers.max())}",
            # performance from the unbiased (newest-first) sample only; needs 3+ videos
            "views_vs_usual": (round(float(u.median()), 2)
                               if len(u := s[s.unbiased_sample].views_vs_usual.dropna()) >= 3 else None),
            "views_sample": int(len(s[s.unbiased_sample].views_vs_usual.dropna())),
            "reaction": (f"{round(100 * s.positive.sum() / n)}% positive, {round(100 * s.negative.sum() / n)}% negative ({n} comments)"
                         if n >= 10 else f"too few comments to judge ({n})")})
    result["sponsorships"] = [{k: (None if isinstance(v, float) and v != v else v) for k, v in r.items()}
                              for r in res.sort_values("published", ascending=False).to_dict("records")]

    # Published creators (from the dashboard) that none of these competitors sponsored
    data = (ROOT / "dashboard" / "data.js").read_text()
    published = json.loads(data[data.index("=") + 1:].rstrip().rstrip(";"))["creators"]
    taken = set(res.handle.str.lower()) | set(res.creator.str.lower())
    low = [c.lower() for c in comps]
    for c in published:
        if c["source"] != "tracked" or c["handle"].lower() in taken or c["name"].lower() in taken:
            continue
        if any(s["brand"].lower() in low for s in c.get("recent_sponsors", []) + c.get("top_sponsors", [])):
            continue
        if c.get("fit") is not None:
            result["still_free"].append({"creator": c["name"], "handle": c["handle"], "segment": c["segment"],
                                         "subscribers": c["subscribers"], "fit": c["fit"],
                                         "pct_sponsored": c.get("pct_sponsored")})
    result["still_free"] = sorted(result["still_free"], key=lambda x: -x["fit"])[:12]
    result["cost"] = {"youtube_units": yt.units_used, "claude_calls": len(df) + len(top_channels) + labelled,
                      "seconds": round(time.time() - t0)}
    out_path.write_text(json.dumps(result, indent=1, default=str))
    print(f"Done: {len(res)} sponsorships, {res.creator.nunique()} creators · {result['cost']}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        fail(f"{type(e).__name__}: {e}")

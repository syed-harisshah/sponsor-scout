"""Step 3: label each long-form video as sponsored or not, using simple, explainable rules.

Signals (checked in description, title and the creator's own comments):
  STRONG  explicit wording: "sponsored by", "today's sponsor", "#ad", "in partnership with",
          "thanks to X for sponsoring", a "Sponsor" chapter timestamp...
  OFFER   a promo line: a discount / code / free trial / "check out X" WITH a link,
          that is NOT standing boilerplate (see below) and NOT self-promotion.
Ignored:  "sponsorship inquiries", business emails, affiliate-link disclaimers, merch,
          courses, newsletters, Patreon, plain retailer links (Amazon etc.).
Boilerplate rule: if a promo line appears in 60%+ of a creator's videos, it's a standing
          affiliate/self-promo link, not a sponsorship of that video.

Combined with YouTube's paid-promotion box, every video gets a disclosure group:
  both | text_only (sponsor named, box not ticked) | box_only | none

Run:  .venv/bin/python src/detect_sponsors.py
"""

import re
from collections import Counter, defaultdict

import pandas as pd

from db import ROOT, connect

STRONG = re.compile(
    r"\bsponsored by\b|\bsponsor(?:ed)? content\b|\btoday'?s sponsor\b|\bthis video is sponsored\b(?! *by nobody)"
    r"|\bvideo sponsor\b|\bthanks?(?: you)?(?: again)?(?: to)? [^.\n]{1,40} for sponsoring\b|\bbrought to you by\b"
    r"|\bin (?:paid )?partnership with\b|\bpartnered with\b|\bpaid partnership\b|\bpartner on this video\b"
    r"|#ad\b|#sponsored\b|\(sponsor\)|\bour sponsor\b|\bsponsor:|^\[?sponsor(?:ed)?\]?:?$|\bchannel partner\b"
    r"|#\w+partner\b",
    re.I,
)
NEGATED = re.compile(r"\b(?:not|isn'?t|wasn'?t|no) (?:a )?sponsor|\bnot (?:\w+ ){0,4}sponsored\b|\bnot affiliated\b", re.I)
# Call-to-action wording typical of an ad read placed at the top of a description
CTA = re.compile(
    r"^\W*(?:try|get|check ?out|use|play|start|sign up|download|grab|claim|run|go to|learn more|visit|join)\b"
    r"|get started with|→|👉|➡️|\bfor free\b|\bfree credits?\b",
    re.I,
)
SPONSOR_CHAPTER = re.compile(r"^\s*\(?\d{1,2}:\d{2}(?::\d{2})?\)?\s*[-–—:]?\s*.*\b(sponsor|ad read|ad break)\b", re.I)
# Hard offers: a real deal from a brand (counts even with "my code", "my link")
OFFER = re.compile(
    r"\b\d{1,3}\s?% off\b|\buse (?:my )?code\b|\bwith code\b|(?-i:\b[Cc]ode:? [A-Z0-9]{4,}\b)|\bdiscount code\b"
    r"|\bfree trial\b|\bexclusive (?:deal|offer)\b|\bspecial offer\b|\bfree credits?\b|\$\d+ (?:off|in credits?)",
    re.I,
)
# Soft offers: generic promo wording; ignored when it's about the creator's own stuff ("check out my demo")
SOFT_OFFER = re.compile(r"\btry [A-Z][\w.]+ (?:for )?free\b|\bcheck ?out\b|\bsign up\b|\bget [^\n]{0,40}\bfree\b", re.I)
URL = re.compile(r"https?://|\bwww\.|\.(?:com|io|ai|co|sh|me|ly|gg)/", re.I)
IGNORE = re.compile(
    r"inquir|enquir|business (?:email|contact)|for brand|brand deal|work with (?:me|us)|@\w+\.\w+"
    r"|affiliate link|may earn a commission|earn a commission|merch|patreon|newsletter|my course|our course"
    r"|membership|join this channel|subscribe|discord|instagram|twitter|tiktok|linkedin|podcast"
    r"|amazon\.|amzn\.|link\.amazon|(?:^|[/\s])a\.co/|bestbuy|b&h|bhphotovideo|my gear|gear i use|kit i use"
    r"|youtube\.com|youtu\.be|(?:^|[/\s])x\.com/|github\.com|codepen\.io|finished code|source code"
    r"|our .{0,15}channel|want to sponsor|sponsor a video|sponsor-me",
    re.I,
)
# Only these exclusions apply to explicit sponsor wording (a retailer CAN be the sponsor, e.g. Best Buy)
IGNORE_STRONG = re.compile(r"inquir|enquir|for brand|want to sponsor|sponsor a video|sponsor-me|work with", re.I)
# Self-promotion: the creator's own products (only checked for the weaker OFFER / ad-read signals)
SELF_PROMO = re.compile(r"\b(?:my|our)\b|\bi(?:'m| am) hiring\b|\bwe'?re hiring\b", re.I)


def norm(line: str) -> str:
    """Normalise a line so the same promo line matches across videos."""
    line = re.sub(r"https?://\S+", lambda m: re.sub(r"^https?://(www\.)?", "", m.group(0)).split("/")[0], line.lower())
    return re.sub(r"[^a-z% ]+", " ", line).strip()


def promo_lines(text: str):
    """Yield (position, line, has_link_nearby) for non-empty lines.
    A link on the same line or one of the next two lines counts (e.g. 'Try Kimi ➡️' + link below)."""
    lines = [l.strip() for l in (text or "").splitlines() if l.strip()]
    for i, s in enumerate(lines):
        yield i, s, any(URL.search(x) for x in lines[i:i + 3])


def domains(text: str) -> set[str]:
    return {m.lower().removeprefix("www.") for m in re.findall(r"https?://([^/\s]+)", text or "")}


def scan(text: str, boilerplate: set[str], self_domains: set[str]) -> tuple[str | None, str | None]:
    """Return (level, matched line) for the strongest signal in a block of text."""
    lines = list(promo_lines(text))
    for i, s, _ in lines:                     # explicit sponsor wording wins outright
        if (SPONSOR_CHAPTER.search(s) or (STRONG.search(s) and not IGNORE_STRONG.search(s))) \
                and not NEGATED.search(s):
            return "strong", s
    if NEGATED.search(text or ""):            # "This video is not sponsored" overrides weaker signals
        return None, None
    best = (None, None)
    for i, s, link_near in lines:
        if (best[0] is not None or not link_near or IGNORE.search(s) or norm(s) in boilerplate
                or domains(s) & self_domains):
            continue
        offer = OFFER.search(s) or (SOFT_OFFER.search(s) and not SELF_PROMO.search(s))
        ad_read = i < 3 and CTA.search(s) and not SELF_PROMO.search(s)
        # first line that is a sentence with a link in it, e.g. "Grok Bot can do more... : link"
        top_link = i == 0 and URL.search(s) and len(URL.sub("", s)) > 40 and not SELF_PROMO.search(s)
        if offer or ad_read or top_link:
            best = ("offer", s)
    return best


def main(preview: bool = False):
    conn = connect()
    videos = pd.read_sql_query("""
        SELECT v.video_id, v.channel_id, c.handle, c.segment, v.title, v.description,
               v.has_paid_product_placement AS box
        FROM videos v JOIN channels c USING(channel_id) WHERE v.included = 1""", conn)
    creator_comments = pd.read_sql_query(
        "SELECT video_id, text FROM comments WHERE by_creator = 1", conn
    ).groupby("video_id")["text"].apply("\n".join)

    # Boilerplate: a promo line repeated in 60%+ of a creator's videos is standing self-promotion,
    # UNLESS the creator ticks the paid-promotion box on most of those videos, in which case it's
    # a long-running sponsor (e.g. Two Minute Papers x Lambda) and still counts.
    # Same idea for link DOMAINS: a domain in 40%+ of a creator's videos with the box rarely
    # ticked is the creator's own site/product (e.g. David Ondrej's Cloudroom).
    boilerplate: dict[str, set[str]] = defaultdict(set)
    self_domains: dict[str, set[str]] = defaultdict(set)
    for ch, grp in videos.groupby("channel_id"):
        seen, ticked, dseen, dticked = Counter(), Counter(), Counter(), Counter()
        for desc, box in zip(grp.description, grp.box):
            keys = {norm(s) for _, s, link in promo_lines(desc) if link}
            doms = domains(desc)
            seen.update(keys)
            dseen.update(doms)
            if box:
                ticked.update(keys)
                dticked.update(doms)
        if len(grp) >= 6:
            boilerplate[ch] = {k for k, n in seen.items() if n / len(grp) >= 0.6 and ticked[k] / n < 0.5}
            self_domains[ch] = {d for d, n in dseen.items() if n / len(grp) >= 0.4 and dticked[d] / n < 0.5}

    rows = []
    for v in videos.itertuples():
        bp, sd = boilerplate[v.channel_id], self_domains[v.channel_id]
        found = {
            "description": scan(v.description, bp, sd),
            "title": scan(v.title, bp, sd),
            "creator_comment": scan(creator_comments.get(v.video_id, ""), bp, sd),
        }
        # Comments are chattier than descriptions (self-promo, replies), so only explicit
        # sponsor wording counts there ("Thank you to our sponsor PlanetScale!")
        if found["creator_comment"][0] != "strong":
            found["creator_comment"] = (None, None)
        level = "strong" if any(l == "strong" for l, _ in found.values()) else \
                "offer" if any(l == "offer" for l, _ in found.values()) else None
        source = next((src for src, (l, _) in found.items() if l == level), None) if level else None
        matched = found[source][1] if source else None
        text = level is not None
        group = ("both" if text and v.box else "text_only" if text else "box_only" if v.box else "none")
        rows.append({
            "video_id": v.video_id, "signal_level": level, "signal_source": source,
            "matched_line": (matched or "")[:300], "paid_box": int(v.box),
            "is_sponsored": int(text or bool(v.box)), "disclosure_group": group,
        })

    out = pd.DataFrame(rows)
    # Self-promotion: if the only thing promoted is the creator's own product (marked by clean_brands.py)
    # and the paid box isn't ticked, nobody paid for the ad, so it isn't a sponsored video.
    # signal_level is kept, so the accuracy check still scores the text rules themselves.
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'sponsorships'").fetchone():
        own = {r[0] for r in conn.execute("""SELECT video_id FROM sponsorships GROUP BY video_id
                                             HAVING SUM(role <> 'creator_owned') = 0""")}
        mask = out.video_id.isin(own) & (out.paid_box == 0)
        out.loc[mask, ["is_sponsored", "disclosure_group"]] = [0, "own_product"]
        print(f"{mask.sum()} videos only promote the creator's own product: not counted as sponsored")
    if preview:
        out.to_csv(ROOT / "data" / "raw" / "sponsor_detection_preview.csv", index=False)
    else:
        out.to_sql("sponsor_detection", conn, if_exists="replace", index=False)
        conn.commit()

    summary = out.merge(videos[["video_id", "segment"]])
    print("Disclosure groups:\n", out.disclosure_group.value_counts().to_string(), sep="")
    print("\nSignal source (when text found):\n", out.signal_source.value_counts().to_string(), sep="")
    print("\nSponsored share by segment:")
    print(summary.groupby("segment").is_sponsored.agg(["sum", "count", "mean"]).round(2).to_string())
    print(f"\nTotal sponsored: {out.is_sponsored.sum()} of {len(out)} long-form videos "
          f"({out.is_sponsored.mean():.0%})")


if __name__ == "__main__":
    import sys
    main(preview="--preview" in sys.argv)   # --preview: save a CSV instead of the DB table

"""Step 5a: find viewer comments that talk about the video's sponsor.

A comment counts if, on a sponsored video, it either:
  - names that video's sponsor brand (e.g. "Hostinger" on a Hostinger-sponsored video), or
  - talks about the sponsorship itself ("sponsor", "ad read", "skip the ad", "promo code"...).

Brand names that are also everyday words (Linear, Box, Paper, Lambda...) only match when
written with a capital letter, to avoid "linear algebra" or "lambda function".
The creator's own comments are excluded; we only want viewers.

Run:  .venv/bin/python src/find_sponsor_comments.py
"""

import re

import pandas as pd

from db import connect

# Brands that are also normal words or programming terms: match case-sensitively
GENERIC = {"Linear", "Box", "Paper", "Make", "Depot", "Convex", "Namespace", "Clerk", "Parallel", "Ring",
           "Stan", "Ridge", "Exa", "Lambda", "Cursor", "Sentry", "Blacksmith", "Notion", "Mux", "Fable"}
SPONSOR_TALK = re.compile(
    r"\bsponsor(?:ed|s|ship)?\b|\bad ?read\b|\bad segment\b|\bthe ad\b|\bthis ad\b|\bads\b|\bskip(?:ped|ping)? (?:the|to)\b"
    r"|\bpromo\b|\bdiscount code\b|\byour code\b|\bused (?:the|your) (?:code|link)\b|\bsell ?out\b|\bshill",
    re.I,
)


def brand_pattern(names: set[str]) -> re.Pattern | None:
    parts = []
    for n in sorted({n.strip() for n in names if n and len(n.strip()) >= 3}, key=len, reverse=True):
        esc = re.escape(n)
        parts.append(esc if n in GENERIC else f"(?i:{esc})")
    return re.compile(r"(?<![\w.])(?:" + "|".join(parts) + r")(?![\w])") if parts else None


def main():
    conn = connect()
    sponsors = pd.read_sql_query("""SELECT video_id, brand, brand_raw, product FROM sponsorships
                                    WHERE role = 'video_sponsor'""", conn)
    comments = pd.read_sql_query("""SELECT cm.comment_id, cm.video_id, cm.text, cm.like_count
                                    FROM comments cm JOIN sponsor_detection d USING(video_id)
                                    WHERE d.is_sponsored = 1 AND COALESCE(cm.by_creator, 0) = 0
                                      AND TRIM(cm.text) <> ''""", conn)

    rows = []
    for vid, grp in comments.groupby("video_id"):
        sp = sponsors[sponsors.video_id == vid]
        names = set(sp.brand) | set(sp.brand_raw)
        pat = brand_pattern(names)
        for c in grp.itertuples():
            brand_hit = pat.search(c.text) if pat else None
            talk_hit = SPONSOR_TALK.search(c.text)
            if brand_hit or talk_hit:
                rows.append({"comment_id": c.comment_id, "video_id": vid,
                             "matched_brand": brand_hit.group(0) if brand_hit else None,
                             "mentions_sponsorship": int(bool(talk_hit)),
                             "sponsor_brands": ", ".join(sorted(set(sp.brand))) or "(unnamed)"})

    out = pd.DataFrame(rows)
    out.to_sql("sponsor_comments", conn, if_exists="replace", index=False)
    conn.commit()
    print(f"Sponsored videos' viewer comments scanned: {len(comments):,}")
    print(f"Comments about the sponsor: {len(out):,} "
          f"({out.matched_brand.notna().sum():,} name the brand, "
          f"{(out.matched_brand.isna()).sum():,} only talk about the ad/sponsorship)")
    print(f"Videos with at least one: {out.video_id.nunique():,}")


if __name__ == "__main__":
    main()

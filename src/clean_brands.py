"""Step 4b: clean up brand names so the same company is counted once.

Two simple steps:
  1. Automatic: compare names ignoring case, spaces, punctuation and endings like
     'Inc', '.com', '.ai' ('Hostinger', 'hostinger.com' and 'Hostinger Inc.' -> one brand).
     The most common spelling becomes the official name.
  2. Manual: config/brand_aliases.yaml merges the rest by hand (e.g. 'Notion AI' -> 'Notion').

Writes the `brand` column of the sponsorships table.
Run:  .venv/bin/python src/clean_brands.py
"""

import re

import pandas as pd
import yaml

from db import ROOT, connect

SUFFIXES = r"(?:\s*(?:inc|llc|ltd|corp|co|gmbh|\.com|\.io|\.ai|\.app|\.dev|\.co))+$"


def key(name: str) -> str:
    n = name.lower().strip()
    n = re.sub(SUFFIXES, "", n)
    return re.sub(r"[^a-z0-9]", "", n)


def main():
    conn = connect()
    cols = [r["name"] for r in conn.execute("PRAGMA table_info(sponsorships)")]
    if "brand" not in cols:
        conn.execute("ALTER TABLE sponsorships ADD COLUMN brand TEXT")

    df = pd.read_sql_query("SELECT rowid AS rid, brand_raw FROM sponsorships", conn)
    aliases_path = ROOT / "config" / "brand_aliases.yaml"
    aliases = (yaml.safe_load(aliases_path.read_text()) or {}) if aliases_path.exists() else {}
    creator_owned = {key(n) for n in aliases.pop("CREATOR_OWNED", [])}
    category_fixes = aliases.pop("CATEGORY_FIXES", {})
    alias_by_key = {key(a): official for official, names in aliases.items() for a in [official, *names]}

    df["k"] = df.brand_raw.map(key)
    official = df.groupby("k").brand_raw.agg(lambda s: s.value_counts().index[0])  # most common spelling
    df["brand"] = df.k.map(lambda k: alias_by_key.get(k, official[k]))

    conn.executemany("UPDATE sponsorships SET brand = ? WHERE rowid = ?", zip(df.brand, df.rid))
    # One category per brand: the brand's most common category (Claude sometimes labelled the same
    # brand two ways, e.g. Granola as ai_tool and productivity_saas)
    cats = pd.read_sql_query("SELECT rowid AS rid, category FROM sponsorships", conn)
    cats = cats.merge(df[["rid", "brand"]], on="rid")
    main_cat = cats[cats.category != "unknown"].groupby("brand").category.agg(lambda s: s.value_counts().index[0])
    cats["fixed"] = cats.brand.map(category_fixes).fillna(cats.brand.map(main_cat)).fillna(cats.category)
    changed = cats[cats.fixed != cats.category]
    conn.executemany("UPDATE sponsorships SET category = ? WHERE rowid = ?", zip(changed.fixed, changed.rid))
    print(f"{len(changed)} mentions re-categorised to their brand's main category")

    owned = df[df.k.isin(creator_owned)]
    conn.executemany("UPDATE sponsorships SET role = 'creator_owned' WHERE rowid = ?", [(r,) for r in owned.rid])
    conn.commit()
    print(f"{df.brand_raw.nunique()} raw spellings → {df.brand.nunique()} brands "
          f"({len(aliases)} manual alias groups); {len(owned)} mentions marked creator_owned")


if __name__ == "__main__":
    main()

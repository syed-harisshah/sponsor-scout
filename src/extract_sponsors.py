"""Step 4: Claude reads each sponsored video and extracts WHO sponsored it and WHAT the deal was.

For every video Step 3 marked as sponsored, Claude Haiku gets the title, description and any
sponsor line the creator wrote in the comments, and returns a fixed-format answer (structured
output), so every answer has the same fields and categories come from a fixed list.

Modes:
  .venv/bin/python src/extract_sponsors.py --test 10   # 10 videos, live calls, print results
  .venv/bin/python src/extract_sponsors.py --submit    # send all videos as one Batch (half price)
  .venv/bin/python src/extract_sponsors.py --collect   # fetch batch results into the database
"""

import argparse
import json
from datetime import datetime, timezone

import anthropic
import pandas as pd
from dotenv import load_dotenv

from db import ROOT, connect

load_dotenv()
MODEL = "claude-haiku-5-5"
BATCH_FILE = ROOT / "data" / "raw" / "extraction_batch_id.txt"

CATEGORIES = {
    "ai_tool": "AI apps, chatbots, AI models and AI APIs (e.g. Claude, Kimi, Granola, Wispr Flow)",
    "dev_tool": "software for developers: code review, IDEs, databases, APIs, browser infra (e.g. CodeRabbit, JetBrains, Mux)",
    "hosting_cloud": "web/VPS hosting, cloud & GPU compute, website builders (e.g. Hostinger, Railway, Lambda, Squarespace)",
    "vpn_security": "VPNs, password managers, antivirus, data removal, security software (e.g. NordVPN, ThreatLocker)",
    "productivity_saas": "non-AI productivity & business software: notes, tasks, docs, automation (e.g. Notion, Zapier, Linear)",
    "learning": "courses & learning platforms (e.g. Brilliant, DataCamp, boot.dev)",
    "consumer_hardware": "physical tech: phones, laptops, chargers, cases/skins, monitors, audio, smart home, drones",
    "finance": "banking, payments, investing, trading, prediction markets (e.g. Revolut, Kalshi)",
    "gaming_entertainment": "games, streaming and entertainment (e.g. War Thunder)",
    "lifestyle_other": "anything else: furniture, sleep, food & drink, clothing, retail stores",
    "unknown": "the sponsor can't be identified from the text",
}
OFFER_TYPES = ["percent_off", "promo_code", "free_trial", "free_credits", "free_download_or_plan",
               "money_off", "giveaway", "limited_time", "none_stated"]

SCHEMA = {
    "type": "object",
    "properties": {
        "sponsors": {
            "type": "array",
            "description": "One entry per paid sponsor/brand partner of THIS video. Empty if none can be identified.",
            "items": {
                "type": "object",
                "properties": {
                    "brand": {"type": "string", "description": "Company name, cleanly written (e.g. 'Hostinger', not 'hostinger.com/fireship')"},
                    "role": {"type": "string", "enum": ["video_sponsor", "channel_partner", "standing_affiliate"]},
                    "product": {"type": "string", "description": "The specific product promoted, or '' if not stated"},
                    "category": {"type": "string", "enum": list(CATEGORIES)},
                    "offer_types": {"type": "array", "items": {"type": "string", "enum": OFFER_TYPES}},
                    "discount_text": {"type": "string", "description": "The deal as written, e.g. '67% off', '$50 free credits', or ''"},
                    "promo_code": {"type": "string", "description": "The code if one is given, else ''"},
                    "evidence": {"type": "string", "description": "The exact short phrase from the text that shows this sponsor"},
                },
                "required": ["brand", "role", "product", "category", "offer_types", "discount_text", "promo_code", "evidence"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["sponsors"],
    "additionalProperties": False,
}

SYSTEM = f"""You extract sponsorship details from YouTube video text for a marketing analytics project.

The video has already been flagged as likely sponsored. Identify the PAID sponsor(s) of this video.

Count as a sponsor: a brand named as sponsor/partner, a brand's promo code or deal, an ad read for a brand.
Do NOT count: the creator's own products/courses/newsletters/merch, plain Amazon/retailer affiliate links
for gear mentioned in the video, social links, or "sponsorship inquiries" contact lines.
If the only signal is that the video "includes paid promotion" but no brand is named, return an empty list.
Never guess a brand that isn't in the text.

Give each sponsor a role:
- video_sponsor: the sponsor/ad read for THIS video (usually at the top, or labelled sponsor/partner,
  or the brand whose product the video is made with/for).
- channel_partner: an ongoing partner shown on every video ("thanks to our channel partner X").
- standing_affiliate: discount/affiliate links in a recurring list such as "Tools I use", "My gear",
  "Resources I recommend" that are not this video's ad read.
Only include channel_partner / standing_affiliate entries if they are brand deals (code, discount, partner);
skip plain links.

Categories:
{chr(10).join(f"- {k}: {v}" for k, v in CATEGORIES.items())}
"""


def build_prompt(row) -> str:
    parts = [f"TITLE: {row.title}", f"DESCRIPTION:\n{(row.description or '')[:4000]}"]
    if row.creator_sponsor_line:
        parts.append(f"CREATOR'S OWN COMMENT: {row.creator_sponsor_line}")
    return "\n\n".join(parts)


def load_videos(conn) -> pd.DataFrame:
    return pd.read_sql_query("""
        SELECT v.video_id, v.title, v.description,
               CASE WHEN d.signal_source = 'creator_comment' THEN d.matched_line END AS creator_sponsor_line
        FROM sponsor_detection d JOIN videos v USING(video_id)
        WHERE d.is_sponsored = 1""", conn)


def params_for(row) -> dict:
    return {
        "model": MODEL,
        "max_tokens": 4000,
        "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        "system": SYSTEM,
        "messages": [{"role": "user", "content": build_prompt(row)}],
    }


def text_of(message) -> str:
    return next(b.text for b in message.content if b.type == "text")


def save(conn, video_id: str, data: dict, usage):
    conn.execute("DELETE FROM sponsorships WHERE video_id = ?", (video_id,))
    for i, s in enumerate(data["sponsors"]):
        conn.execute(
            "INSERT INTO sponsorships (video_id, sponsor_index, brand_raw, role, product, category, offer_types, "
            "discount_text, promo_code, evidence, model, extracted_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (video_id, i, s["brand"].strip(), s["role"], s["product"], s["category"], json.dumps(s["offer_types"]),
             s["discount_text"], s["promo_code"], s["evidence"], MODEL, datetime.now(timezone.utc).isoformat()),
        )
    conn.execute("INSERT OR REPLACE INTO extraction_status VALUES (?,?,?,?,?)",
                 (video_id, "ok", len(data["sponsors"]), usage.input_tokens, usage.output_tokens))


def setup_tables(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS sponsorships (
            video_id TEXT, sponsor_index INTEGER, brand_raw TEXT, role TEXT, product TEXT, category TEXT,
            offer_types TEXT, discount_text TEXT, promo_code TEXT, evidence TEXT,
            model TEXT, extracted_at TEXT, PRIMARY KEY (video_id, sponsor_index));
        CREATE TABLE IF NOT EXISTS extraction_status (
            video_id TEXT PRIMARY KEY, status TEXT, n_sponsors INTEGER,
            input_tokens INTEGER, output_tokens INTEGER);""")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", type=int)
    ap.add_argument("--submit", action="store_true")
    ap.add_argument("--collect", action="store_true")
    args = ap.parse_args()

    client, conn = anthropic.Anthropic(), connect()
    setup_tables(conn)
    videos = load_videos(conn)

    if args.test:
        sample = videos.sample(args.test, random_state=3)
        tin = tout = 0
        for row in sample.itertuples():
            msg = client.messages.create(**params_for(row))
            if msg.stop_reason != "end_turn":
                print(f"  ! {row.video_id}: stop_reason={msg.stop_reason}")
                continue
            data = json.loads(text_of(msg))
            save(conn, row.video_id, data, msg.usage)
            tin, tout = tin + msg.usage.input_tokens, tout + msg.usage.output_tokens
            print(f"\n{row.title[:70]}")
            for s in data["sponsors"] or [{"brand": "(none found)"}]:
                print(f"   → {s.get('brand')} [{s.get('role','')}] | {s.get('product','')} | {s.get('category','')} | "
                      f"{s.get('offer_types','')} | {s.get('discount_text','')} | code={s.get('promo_code','')}")
        conn.commit()
        cost = tin / 1e6 * 0.10 + tout / 1e6 * 0.50
        print(f"\nTokens in/out: {tin:,}/{tout:,}  ≈ US${cost:.4f} for {len(sample)} videos "
              f"→ ≈ US${cost / len(sample) * len(videos) / 2:.2f} for all {len(videos)} with the batch discount")

    elif args.submit:
        from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
        from anthropic.types.messages.batch_create_params import Request
        batch = client.messages.batches.create(requests=[
            Request(custom_id=row.video_id, params=MessageCreateParamsNonStreaming(**params_for(row)))
            for row in videos.itertuples()])
        BATCH_FILE.write_text(batch.id)
        print(f"Submitted {len(videos)} requests as batch {batch.id} (status: {batch.processing_status})")

    elif args.collect:
        batch = client.messages.batches.retrieve(BATCH_FILE.read_text().strip())
        print(f"Batch status: {batch.processing_status} | {batch.request_counts}")
        if batch.processing_status != "ended":
            return
        tin = tout = failed = 0
        for result in client.messages.batches.results(batch.id):
            vid = result.custom_id
            if result.result.type == "succeeded" and result.result.message.stop_reason == "end_turn":
                msg = result.result.message
                save(conn, vid, json.loads(text_of(msg)), msg.usage)
                tin, tout = tin + msg.usage.input_tokens, tout + msg.usage.output_tokens
            else:
                failed += 1
                conn.execute("INSERT OR REPLACE INTO extraction_status VALUES (?,?,?,?,?)",
                             (vid, result.result.type, 0, 0, 0))
        conn.commit()
        cost = (tin / 1e6 * 0.10 + tout / 1e6 * 0.50) / 2
        print(f"Saved results. Failed: {failed}. Tokens in/out: {tin:,}/{tout:,} ≈ US${cost:.2f} (batch price)")


if __name__ == "__main__":
    main()

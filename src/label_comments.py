"""Step 5b: Claude labels each sponsor-related viewer comment.

For every comment found by find_sponsor_comments.py, Claude Haiku gets the video title, the
sponsor brand(s) and the comment, and returns a fixed-format label:
  about     : sponsor_product | the_ad | not_about_sponsor
  tone      : positive | neutral | negative          (towards the sponsor / the ad)
  reaction  : purchase_intent | existing_user | question | product_praise | praise_integration | ad_fatigue |
              product_criticism | trust_concern | joke | other

Modes (same pattern as Step 4):
  --test 15    live calls on 15 comments, printed
  --submit     send all as one Batch (half price)
  --collect    save batch results
"""

import argparse
import json

import anthropic
import pandas as pd
from dotenv import load_dotenv

from db import ROOT, connect

load_dotenv()
MODEL = "claude-haiku-5-5"
BATCH_FILE = ROOT / "data" / "raw" / "comment_batch_id.txt"

REACTIONS = {
    "purchase_intent": "wants to try/buy, signed up, used or will use the code/link",
    "existing_user": "already uses the product and shares experience (good or bad)",
    "question": "asks about the product: price, features, how it works, availability",
    "product_praise": "positive opinion of the product or company without saying they use it ('this looks great')",
    "praise_integration": "likes how the ad/sponsorship was done (smooth, honest, funny, relevant)",
    "ad_fatigue": "annoyed by ads/sponsors in general: too many, too long, skipping, 'sellout'",
    "product_criticism": "criticises the product or company: price, quality, missing features, alternatives better",
    "trust_concern": "questions honesty: is this paid opinion, undisclosed sponsorship, biased review",
    "joke": "humour or memes about the sponsor or ad, no clear opinion",
    "other": "about the sponsor but none of the above",
}

SCHEMA = {
    "type": "object",
    "properties": {
        "about": {"type": "string", "enum": ["sponsor_product", "the_ad", "not_about_sponsor"]},
        "tone": {"type": "string", "enum": ["positive", "neutral", "negative"]},
        "reaction": {"type": "string", "enum": list(REACTIONS)},
    },
    "required": ["about", "tone", "reaction"],
    "additionalProperties": False,
}

SYSTEM = f"""You label YouTube viewer comments for a marketing study of creator sponsorships.

You get the video title, the video's sponsor brand(s) and one viewer comment.

about:
- sponsor_product: the comment is about the sponsor brand or its product
- the_ad: the comment is about the sponsorship/ad itself (the ad read, transition, disclosure, ads in general)
- not_about_sponsor: anything else (e.g. the brand word is used for something unrelated, or the comment is about the video topic)

tone: the commenter's attitude towards the sponsor or the ad (positive / neutral / negative).
If about = not_about_sponsor, use tone = neutral and reaction = other.

reaction (pick the single best one):
{chr(10).join(f"- {k}: {v}" for k, v in REACTIONS.items())}
"""


def load(conn) -> pd.DataFrame:
    return pd.read_sql_query("""
        SELECT sc.comment_id, sc.sponsor_brands, v.title, c.text
        FROM sponsor_comments sc JOIN comments c USING(comment_id) JOIN videos v ON v.video_id = sc.video_id""", conn)


def params_for(row) -> dict:
    return {
        "model": MODEL, "max_tokens": 2000,
        "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        "system": SYSTEM,
        "messages": [{"role": "user", "content":
                      f"VIDEO TITLE: {row.title}\nSPONSOR(S): {row.sponsor_brands}\nCOMMENT: {row.text[:1500]}"}],
    }


def save(conn, cid: str, data: dict):
    conn.execute("INSERT OR REPLACE INTO comment_labels VALUES (?,?,?,?,?)",
                 (cid, data["about"], data["tone"], data["reaction"], MODEL))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", type=int)
    ap.add_argument("--submit", action="store_true")
    ap.add_argument("--collect", action="store_true")
    args = ap.parse_args()

    client, conn = anthropic.Anthropic(), connect()
    conn.execute("""CREATE TABLE IF NOT EXISTS comment_labels (
                        comment_id TEXT PRIMARY KEY, about TEXT, tone TEXT, reaction TEXT, model TEXT)""")
    df = load(conn)

    if args.test:
        tin = tout = 0
        for row in df.sample(args.test, random_state=8).itertuples():
            msg = client.messages.create(**params_for(row))
            data = json.loads(next(b.text for b in msg.content if b.type == "text"))
            save(conn, row.comment_id, data)
            tin, tout = tin + msg.usage.input_tokens, tout + msg.usage.output_tokens
            print(f"[{row.sponsor_brands}] {row.text[:110]!r}\n   → {data['about']} | {data['tone']} | {data['reaction']}")
        conn.commit()
        cost = (tin * 0.10 + tout * 0.50) / 1e6
        print(f"\n≈ US${cost / args.test * len(df) / 2:.2f} for all {len(df):,} comments with the batch discount")

    elif args.submit:
        from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
        from anthropic.types.messages.batch_create_params import Request
        batch = client.messages.batches.create(requests=[
            Request(custom_id=row.comment_id[:64], params=MessageCreateParamsNonStreaming(**params_for(row)))
            for row in df.itertuples()])
        BATCH_FILE.write_text(batch.id)
        print(f"Submitted {len(df):,} comments as batch {batch.id}")

    elif args.collect:
        batch = client.messages.batches.retrieve(BATCH_FILE.read_text().strip())
        print(f"Batch status: {batch.processing_status} | {batch.request_counts}")
        if batch.processing_status != "ended":
            return
        id_map = {cid[:64]: cid for cid in df.comment_id}
        tin = tout = failed = 0
        for r in client.messages.batches.results(batch.id):
            if r.result.type == "succeeded" and r.result.message.stop_reason == "end_turn":
                m = r.result.message
                save(conn, id_map[r.custom_id], json.loads(next(b.text for b in m.content if b.type == "text")))
                tin, tout = tin + m.usage.input_tokens, tout + m.usage.output_tokens
            else:
                failed += 1
        conn.commit()
        print(f"Saved. Failed: {failed}. ≈ US${(tin * 0.10 + tout * 0.50) / 1e6 / 2:.3f} (batch price)")


if __name__ == "__main__":
    main()

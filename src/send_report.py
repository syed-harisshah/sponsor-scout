"""Step 7d: email the report via Resend (https://resend.com), with the charts embedded inline.

Needs in .env:
  RESEND_API_KEY   from resend.com → API Keys
  REPORT_TO_EMAIL  where to send it (without a verified domain, Resend only delivers to your own account email)

Run:  .venv/bin/python src/send_report.py            # the full research report (with charts)
      .venv/bin/python src/send_report.py --weekly   # the first weekly digest (superseded)
      .venv/bin/python src/send_report.py --digest   # the client digest (weekly or monthly, automatic)
"""

import base64
import json
import os
import sys

import requests
from dotenv import load_dotenv

from build_report import CHARTS
from db import ROOT

load_dotenv()


def main():
    key, to = os.environ.get("RESEND_API_KEY"), os.environ.get("REPORT_TO_EMAIL")
    if not key or not to:
        raise SystemExit("Add RESEND_API_KEY and REPORT_TO_EMAIL to .env first.")

    if "--digest" in sys.argv:
        meta = json.loads((ROOT / "outputs" / "digest_meta.json").read_text())
        charts = ["d1_competitor_reach.png", "d2_competitor_results.png", "d3_category_reactions.png", "d4_creator_shortlist.png"]
        att = [{"filename": n, "content": base64.b64encode((ROOT / "outputs" / "charts" / n).read_bytes()).decode(),
                "content_id": n.split(".")[0], "content_type": "image/png"} for n in charts]
        return send(key, to, meta["subject"], (ROOT / "outputs" / "digest_email.html").read_text(), att)

    if "--weekly" in sys.argv:
        f = json.loads((ROOT / "outputs" / "weekly_facts.json").read_text())
        s = json.loads((ROOT / "outputs" / "weekly_summary.json").read_text())
        html = (ROOT / "outputs" / "weekly_email.html").read_text()
        subject = f"Sponsor Scout weekly · {f['market_pulse']['week']} · {s['subject_hook']}"
        attachments = []
        return send(key, to, subject, html, attachments)

    html = (ROOT / "outputs" / "report_email.html").read_text()
    subject = "Sponsor Scout · Creator sponsorship intelligence (demo report)"
    attachments = [{
        "filename": name,
        "content": base64.b64encode((ROOT / "outputs" / "charts" / name).read_bytes()).decode(),
        "content_id": name.split(".")[0],          # matches <img src="cid:..."> in the HTML
        "content_type": "image/png",
    } for name, _ in CHARTS]
    send(key, to, subject, html, attachments)


def send(key, to, subject, html, attachments):
    resp = requests.post(
        "https://api.resend.com/emails",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json={"from": "Sponsor Scout <onboarding@resend.dev>", "to": [to],
              "subject": subject, "html": html, "attachments": attachments},
        timeout=60,
    )
    if resp.status_code >= 300:
        raise SystemExit(f"Resend error {resp.status_code}: {resp.text[:300]}")
    print(f"Sent ✓  (Resend id: {resp.json().get('id')})")


if __name__ == "__main__":
    main()

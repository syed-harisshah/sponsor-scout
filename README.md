# Sponsor Scout

**Tells a brand which YouTube creators to sponsor next, by showing who its competitors are paying, how those videos performed, and which good-fit creators are still available.**

### 🌐 [Live dashboard → sponsor-scout-sepia.vercel.app](https://sponsor-scout-sepia.vercel.app) · 📧 [Sample digest](https://sponsor-scout-sepia.vercel.app/#digest)

> Portfolio project · Python, SQL, YouTube Data API, Claude API · one-time demo run on public data (Jun–Nov 2026)
> Status: analysis, email and live dashboard and locked live run ✅

---

## The problem, in one line

Tech brands spend a lot on YouTube sponsorships but can't easily see **which creators their competitors are paying** or **which creators are still worth approaching**. Sponsor Scout gives them that view each week in 30 seconds.

## Who it's for

| User | What they decide with it |
|---|---|
| **Primary: a brand's partnerships / influencer marketing team** (or its agency) | Which creators to contact next, which to avoid, what format and offer to pitch |
| Secondary: creator managers | Which brands are actively buying sponsorships in their niche |

In tech YouTube, **brands usually reach out to creators** (that's why descriptions say "sponsorship inquiries: email…"). So the tool is built around the brand's outreach decision.

## What the brand gets (the digest)

An email built around **5 questions**, each answered in one plain sentence plus a chart or table. It's **weekly when competitors are active, monthly when it's quiet** (automatic: 3+ competitor moves in a week → weekly).

| Question | Answer in the email |
|---|---|
| **1. Who should we contact?** | The **top 10 available creators** with fit score, how viewers react to ads and ad-segment views, plus a link to all creators in the dashboard |
| **2. Which YouTubers are our competitors using?** | 🆕 **New competitor deals this period**, then 📊 creators per competitor (paid vs affiliate) with niches, creator size range and **typical deal** (e.g. Granola: free trial, % off) |
| **3. Is it working for them?** | 📊 Each competitor-sponsored creator's views vs that creator's usual |
| **4. How do viewers react to ads like ours?** | 📊 Positive / negative reactions to sponsor reads in the client's category; competitor-specific reactions only where there are 10+ comments |
| **5. What should we watch out for?** | The most active rival and who it just signed, crowded creators, ad format advice |

📧 **See it:** [outputs/digest_preview.html](outputs/digest_preview.html) (open in any browser)

**Demo client:** *Jotwise*, a fictional AI note-taking app. Competitors: Granola, Otter.ai, Fireflies.ai, Fathom, Notion (`config/client.yaml`; change this file to run it for any brand).

### Example result for Jotwise
- **Contact:** 15 creators are available, led by Jeff Geerling, ThePrimeagen and Matt Wolfe; for a productivity audience, Jeff Su and Tiago Forte. Avoid crowded creators like Paul J Lipsky (21 AI-tool sponsors in 6 months).
- **Competitors:** Granola runs paid sponsorships with 12 creators (productivity, dev, tech reviews), and those videos get about the creator's usual views. Notion uses affiliate links with small productivity creators. We found no YouTube sponsorships for Fireflies or Fathom.
- **Watch out:** Granola is the most active rival (33 sponsored videos), with recent deals at Tool Finder and The Bossticks.

---

## The dashboard

A one-page website (`dashboard/`, plain HTML/CSS/JS, no frameworks or chart libraries) with 8 tabs. Each one opens with the answer in a sentence, then says what you're looking at, why it's useful and what to look at first:

| Tab | What it shows |
|---|---|
| **Overview** | The short answer for the client (who to contact, which competitor to watch, what kind of ad to ask for), four findings, limits |
| **Creators** | Searchable, sortable table of every creator, with status for the client; click a row for a profile (fit-score breakdown, recent sponsors, competitor deals) |
| **Competitors** | New deals, creators per competitor, "is it working for them" chart, every competitor sponsorship found |
| **What's normal** | Ad segment vs whole sponsored video, reactions by creator type, who sponsors whom, top sponsors, reactions per brand, typical deals |
| **Sponsor types** | What "AI tool", "Dev tool", "Hardware"… mean, with example brands |
| **Sample email** | The email the client receives |
| **How it works** | Pipeline, accuracy checks, limits |
| **Try your brand** | Run a small, fresh analysis for any brand and its competitors (access code needed), or open the example run |

Data comes from `src/export_dashboard.py`, which exports **aggregated results only** (no comment text, no keys) into `dashboard/data.js`.

### Live run: try it for any brand

Enter a brand and up to 5 competitors at [the Try your brand tab](https://sponsor-scout-sepia.vercel.app/#live). **Don't know your competitors? Leave that box empty** and say what the product does: Claude suggests up to 5 direct competitors, and the results show who it picked and why. A Vercel function checks the access code and starts a GitHub Actions job (`src/live_run.py`), which searches YouTube for those competitors' sponsorships, has Claude check each one, compares views with each creator's usual, and shows the result on the page in a few minutes.

- **Limits:** 90 days of videos, the 15 largest confirmed creators, one run at a time, 6 runs a day. API keys stay in GitHub and Vercel secrets.
- **A sample, not a full list:** it only sees what YouTube search returns. Relevance search favours popular videos, so a competitor's typical views are shown only when there are 3+ videos from newest-first search; otherwise it says there isn't enough data.
- **Suggested competitors are AI suggestions:** not verified, and small or very new rivals can be missed, so check them. If the description is too vague, it asks for more detail instead of guessing.
- **Who to contact** comes from the run itself: creators who took a competitor's deal, with none found in the 60 days before the search. Creators from the 42 tracked tech channels are added only when competitors pay at least two creators of that same type; otherwise the page says it has none to suggest.

## How it works (plain English)

```
 Creators list ──► 1 Collect ──► 2 Spot sponsors ──► 3 Who & what deal ──► 4 Viewer reactions
 Competitor list ─► Discovery ─┘   (rules)            (Claude)             (Claude)
                                                                               │
              7 Email digest ◄── 6 Who to contact ◄── 5 Performance & scorecard ◄┘
```

| Step | What happens | How |
|---|---|---|
| 1. Collect | 6 months of videos, view counts and top 100 comments from 42 tech YouTubers | YouTube Data API (free) |
| Discovery | Search YouTube for videos the **client's competitors** sponsor; add those creators | YouTube search + rules + Claude double-check |
| 2. Spot sponsors | Is a video sponsored? Readable rules on description, title and the creator's own comments, plus YouTube's "paid promotion" box | Python regex rules |
| 3. Who & what deal | Brand, product, category (11 fixed options), offer (free trial, % off, code…) | Claude Haiku, fixed answer format |
| 4. Viewer reactions | Comments about the sponsor → positive / neutral / negative, and reaction type (purchase intent, ad fatigue, trust concern…) | Claude Haiku |
| 5. Performance | Each video's views ÷ **that creator's usual views**, so big and small channels compare fairly; regression holding creator, age and length equal | pandas, statsmodels |
| 6. Who to contact | Niches where competitors invest × the client's audience, minus creators a competitor used in the last 60 days, ranked by a transparent scorecard | Python |
| 7. Digest | Short HTML email, sent via Resend | Jinja2, Resend |

**Where AI is used, and where it isn't:** rules where rules are enough (is it sponsored?), Claude where language understanding is needed (which brand? what reaction?), and **plain statistics for every number**. The AI never calculates anything. Where it writes text, a script checks that every number appears in the computed data.

---

## Key findings (42 creators, 23 Jun to 22 Dec 2026)

| Finding | Number |
|---|---|
| Long-form tech videos that carry paid promotion | **67%** (1,092 of 1,638) |
| Named a sponsor but didn't tick YouTube's paid-promotion box | **39%** (reported in aggregate only) |
| Views: **ad segment** inside a normal video vs the creator's usual | **−5%** (range −16% to +7%), not a clear difference |
| Views: **dedicated** sponsor video vs the creator's usual | **−44%** (range −56% to −30%) |
| Viewer reactions to sponsors: developer vs AI-channel audiences | 52% vs 25% positive |
| Biggest sponsor categories | Dev tools 26%, hardware 21%, AI tools 20%; VPNs only 3% |
| Creators AI-tool brands crowd onto | Paul J Lipsky (21 AI-tool sponsors in 6 months), Tech With Tim (17) |

**Biggest finding:** the ad's creativity matters more than the brand. The most-liked sponsors (Railway, PlanetScale, Sentry, 80–90% positive) appear in ThePrimeagen's and Fireship's comedic ad reads.

---

## How accurate is it?

Samples from the main steps were reviewed before trusting them. **Who reviewed:** Claude, the AI assistant used to build this project, labelled and checked the samples below by reading the text. The one check done by a person (me) is the 30-video watch check. So read these as **AI-reviewed estimates, not independent human validation**.

| Step | Check | Result |
|---|---|---|
| Sponsor detection (rules) | 50 new videos labelled by Claude from the text, rules frozen (46 clear-cut ones scored) | **89% precision, 89% recall, 91% accuracy** (84% / 89% / 89% before one mislabelled video was corrected) |
| Spoken-only sponsors (missed by text rules) | **A person** watched 30 "not sponsored" videos | 0 found, so at most about 10% (rule of three) |
| Brand / category extraction (Claude) | 50 answers reviewed by Claude | **94% brand, 98% category** correct |
| Comment reactions (Claude) | 60 labels reviewed by Claude | **93%** fully correct |
| Competitor discovery (search + Claude) | Test-run hits reviewed by Claude | Claude caught e.g. "our sponsor is *meetergo*… unlike Otter" |
| AI-written email text | Script checks every number against the data | Rejects invented numbers; misattributed numbers prevented by clearly named facts |

The first versions were worse, and the errors drove the fixes. The sponsor rules started at 56% recall. The full story is in the [build log](docs/build-log.md).

---

## Everything we took into account

**Fair comparisons**
- Each video is compared with **its own creator's** usual views, not across channels.
- Shorts (under 3 minutes) and live streams are excluded, because their views behave differently.
- Videos under 14 days old are excluded from performance (views still growing).
- Creators need 6+ videos for a fair baseline.
- Rules were **set before looking at results**.

**Data quality catches**
- Impostor accounts (`@snazzylabs` had 14 subscribers; the real one is `@snazzy`).
- Inactive creators, and rebranded channels.
- A **double-counting bug** (2,009 videos counted from 1,655), found because the number was impossible.
- Creators' **own products** counted as sponsors (Cloudroom, Terminal.shop…), now excluded.
- One brand given two categories, now one category per brand.

**Honest definitions**
- "Sponsored" = paid brand promotion. Not the creator's own products, plain Amazon gear links or loaned review units.
- Discovery separates **paid sponsorships** from **affiliate / partner links**.
- Uncertain cases are marked "unsure" or "suspected", never forced.

**Scorecard fairness**
- Missing data isn't filled in with a guess. Creators are scored on what's measurable, with a coverage %, and split into "Recommended" vs "Promising, unproven".
- Balanced weights by default, because reach-first just picks the biggest (most expensive) channels.

**Privacy and terms**
- Official API only.
- Comment authors are never stored.
- Raw data isn't published (`.gitignore`).
- Stored YouTube data is refreshed or deleted within 30 days with one free command (`src/refresh.py`), as YouTube's API policy requires. Last run: 21 Dec 2026, so the next is due by 20 Jan 2027.
- Figures are labelled as this project's analysis, not YouTube metrics.
- Disclosure findings are reported in aggregate, never as an accusation against one creator.

---

## Limits: read before using the results

| Limit | What it means |
|---|---|
| **Public data only** | No prices, impressions, clicks, watch time, **ad skip rates** or sales. Views show *reach*, not whether people watched the ad. The tool helps pick and negotiate; it can't predict ROI. Measure that with per-creator promo codes. |
| **Patterns, not proof** | E.g. dedicated videos get fewer views, but creators may sponsor less popular topics. |
| **Coverage** | 42 tech creators chosen for a tech audience. A real brand would track 100–300 creators in *its* niche (free quota allows it). E.g. Notion sponsors smaller productivity creators outside our list. Discovery finds some of these. |
| **Discovery is a sample** | YouTube search returns top results only, so it finds *many* competitor sponsorships, not *all*. |
| **Text-based detection** | Sponsors only *said out loud* can be missed (watch check: at most ~10%). |
| **Vocal minority** | Only ~3% of comments mention sponsors, and we read the top 100 per video. Reactions are a signal, not a survey; small groups are labelled "too few comments to judge". |
| **Snapshot** | Videos published 1 Jun – 29 Nov 2026, not a live weekly service. "This week" = the last 7 days of that window. View, like and comment counts were refreshed on 21 Dec 2026. |
| **English-language, mostly North America / UK** | Results may differ in other markets. |

---

## Cost

| Item | Cost |
|---|---|
| YouTube Data API | Free (each refresh uses about 3,100 units; the free allowance is 10,000 a day) |
| Claude Haiku (brand extraction, comment labels, checks, summaries) | **About US$0.50** for the whole project |
| Email (Resend free plan) | Free |

---

## Run it yourself

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env      # add YouTube, Anthropic and Resend keys
```
Pipeline, in order: `resolve_channels` → `collect` → `tag_creator_comments` → `detect_sponsors` → `extract_sponsors --submit/--collect` → `clean_brands` → `detect_sponsors` (again, to drop videos that only promote the creator's own product) → `find_sponsor_comments` → `label_comments --submit/--collect` → `analysis_performance` → `analysis_competitors` → `scorecard` → `discover_creators` → `competitor_intel` → `recommend` → `digest_charts` → `build_digest` → `send_report --digest` → `export_dashboard` (all in `src/`).

**To bring everything up to date with one command:**

```bash
.venv/bin/python src/update.py
```
It collects new videos for free, shows what the AI will cost and asks before spending. Then it reads the new sponsors and comments, recalculates every score, and rebuilds the site files and the email. It keeps a rolling 6 months, and you publish the result yourself by committing and pushing. If it stops halfway, run it again and it continues.

To only refresh the stored data and redo the results, without new videos (free, no AI calls): `.venv/bin/python src/refresh.py`

To use it for a different brand: edit `config/client.yaml` (brand + competitors) and `config/channels.yaml` (creators).

## Repository guide

| Path | What's there |
|---|---|
| `src/` | All pipeline scripts (one job each, documented at the top) |
| `config/` | Creators, client and competitors, brand aliases, scorecard weights |
| `sql/schema.sql` | Database design |
| `docs/methodology.md` | How every step works, with accuracy and limits |
| `docs/build-log.md` | Step-by-step diary: decisions, mistakes, fixes |
| `outputs/` | Digest, research report, charts, result tables (aggregated only) |
| `evaluation/` | The human watch check (30 videos) |

## Tech stack
Python · pandas · SQLite/SQL · YouTube Data API v3 · Claude API (Haiku 5.5, structured outputs, Batch API) · SciPy / statsmodels · matplotlib · Jinja2 · Resend

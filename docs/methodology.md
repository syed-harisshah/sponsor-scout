# Methodology

## 1. How the creators were selected

### What's covered
**42 English-language tech YouTubers** in 4 segments, chosen because together they attract most tech sponsorship money (AI tools, SaaS, VPNs, hosting, hardware):

| Segment | Typical sponsors | Creators | Big (5M+) | Mid (500k–5M) | Small (50k–500k) |
|---|---|---|---|---|---|
| Consumer tech reviews | Gadgets, VPNs, accessories | 15 | 4 | 8 | 3 |
| AI | AI tools, SaaS | 9 | 1 | 3 | 5 |
| Developer / coding | Dev tools, hosting, VPNs | 11 | 1 | 9 | 1 |
| Productivity | Notion-style SaaS, courses | 7 | 1 | 2 | 4 |
| **Total** | | **42** | **7** | **22** | **13** |

- **Sizes:** 216k to 23.1M subscribers (median about 1M), with about 118M subscribers combined.
- **Countries** (as declared by each channel): US 21, Canada 8, UK 7, and 1 each from Australia, Hungary, Portugal, Czechia and Norway (1 not stated).
- **Activity:** every creator posted **at least 9 videos** in the last 6 months.

### How they were chosen (4 steps)
1. **Curated shortlist (not random).** Well-known, actively sponsored creators in each segment, with a deliberate **mix of sizes**. Small and mid creators matter most for a "who to sponsor next" tool, because most brands can't afford 20M-subscriber channels.
2. **Verify identity with the API.** Search by creator *name* (`src/find_channels.py`) and confirm the official channel by its subscriber count, rather than trusting a guessed @handle.
3. **Check activity.** Count each creator's uploads in the last 6 months (`src/resolve_channels.py`).
4. **Fill gaps.** After the first pass, consumer tech had no small creators and productivity had only 4, so 6 more creators were added using the same checks.

### Edge cases and how they were handled

| Case | Example | What we did |
|---|---|---|
| **Impostor / look-alike accounts** | `@snazzylabs` had 14 subscribers; `@t3dotgg` was not Theo | Searched by name and picked the account with the real audience (`@snazzy` 1.27M, `@theo` 587k) |
| **Handle not found** | Keep Productive, Ben Awad (guessed handles) | Found the correct handle by name search, or replaced the creator |
| **Rebranded channels** | Keep Productive is now **Tool Finder** | Tracked the current channel |
| **Inactive creators** | Thomas Frank, Elizabeth Filips, Shu Omi, Red Gregory (0 uploads); Matt D'Avella (5) | **Rule: fewer than 6 uploads in 6 months means excluded.** Too few videos to compare sponsored with normal ones |
| **Multiple channels per creator** | Clips, shorts and "Bonus" channels (e.g. *Ben Awad Clips*, *Bonus D'Avella*) | **Main channel only.** Side channels are often run by fans or have different audiences. Sister channels with their own team and audience (e.g. ShortCircuit) count as separate creators |
| **Upload list not reachable via API** | One impostor account | Flagged in the data (`uploads_reachable = False`) and excluded |

### Is this representative?
**Honest answer: it represents the established, sponsor-active, English-language tech creator market, not all of YouTube.**

- ✅ **Good enough for the questions we ask.** The core comparison is *within each creator* (sponsored vs that creator's own normal videos), so results don't depend on having a perfectly random sample of creators. Six months of uploads from 42 creators gives over a thousand videos.
- ⚠️ **Hand-picked, not random.** Known creators tend to be successful ones, so findings may not apply to tiny or brand-new channels.
- ⚠️ **Mostly North America and the UK.** Results may differ in other markets and languages.
- ⚠️ **Segments differ in size.** Productivity (7) is the smallest. Any segment-level finding shows its sample size, and small groups are flagged.
- 🔁 **Checked again after Step 3.** If a segment has too few sponsored videos to compare (fewer than 15), it will be merged or dropped based on that data, not guessed in advance.

### How to change the creator list
Edit `config/channels.yaml` (one line per creator), then run:
```bash
.venv/bin/python src/find_channels.py "Creator Name"   # find the correct handle
.venv/bin/python src/resolve_channels.py               # look up IDs, sizes and activity
```
The same process works for any niche (beauty, gaming, personal finance).

*Total YouTube quota used for creator selection: about 300 units, around 3% of one day's free allowance.*

---

## 2. What data we collect

**Window:** every upload from the last **6 months** (182 days) for each of the 42 creators.

| Data | From | Notes |
|---|---|---|
| Title, description, publish time, duration, category, tags | `videos.list` | The **description** is where sponsors are usually named (used in Step 3) |
| Views, likes, comment count | `videos.list` | Current totals only. Saved with a timestamp because YouTube gives no history |
| "Paid promotion" flag | `videos.list` → `paidProductPlacementDetails` | Ticked by the creator, so it's **under-reported** (see below) |
| Top 100 comments per video | `commentThreads.list`, "relevance" order | Text, likes and reply count. **Author names are not stored** |

### Which videos count as "long-form"
Only long-form videos are used for the performance and comment analysis. Everything else is kept in the database, with the reason it was excluded.

| Rule | Why |
|---|---|
| **Shorts / clips: under 3 minutes**, excluded | Shorts get huge, swingy view counts that would distort a creator's "usual views" baseline. YouTube Shorts can be up to 3 minutes |
| **Live streams: broadcast videos of 1 hour or more**, excluded | Streams run for hours and get different viewing patterns. Shorter premieres count as normal videos |
| **Live or upcoming right now**, excluded | Their numbers are still changing |

*Excluded Shorts are still kept for the sponsor landscape in Step 3, because some Shorts are sponsored (e.g. a Dell-sponsored Dave2D Short).*

### Early finding: the paid-promotion flag misses real sponsorships
In the test run, an AI Explained video's description says *"AssemblyAI (sponsor)"*, but the creator had **not** ticked YouTube's paid-promotion box. So we **cannot rely on the flag alone**. Step 3 detects sponsors from the description text and compares the two (the "disclosure gap").

### Rules for fair performance comparisons
- **A creator needs at least 6 long-form videos** to be part of "sponsored vs usual" comparisons. Three creators fall below this (3–5 videos) and are used only for the sponsor landscape.
- **A video must be at least 14 days old** to be used in performance comparisons, because younger videos are still gaining views (131 videos at collection time).

### Comment sampling: limits
- YouTube's "relevance" order favours popular, early comments, so the top 100 are **not a random sample** of all viewers.
- Some videos have comments turned off. They're recorded in `comment_fetch_status` and excluded from comment analysis.

---

## 3. How sponsored videos are detected

### Definition
A video counts as **sponsored** if it contains **paid brand promotion**: a sponsor read, a paid partnership, a brand's promo code or deal, or a channel partner. It is **not** sponsored if the only links are:
- the creator's **own** products (courses, newsletters, their own company), unless the paid-promotion box is ticked. This removes 14 videos the text rules had flagged (Step 15);
- plain **retailer affiliate links** (Amazon / Best Buy gear lists);
- review units that were loaned or sent for free.

### Signals (all simple, readable rules in `src/detect_sponsors.py`)
| Signal | Examples | Strength |
|---|---|---|
| Explicit wording | "sponsored by", "thanks X for sponsoring", "today's sponsor", "#ad", "in partnership with", a `[Sponsor]` header, a "Sponsor" chapter timestamp | Strong |
| Hard offer + link | "20% off", "use code FIRESHIP", "free trial", "$50 in free credits" | Offer |
| Ad read at the top | First 1–3 lines start with try / get / check out / download… and have a link | Offer |
| YouTube's paid-promotion box | Ticked by the creator | Separate signal |

Where we look: the **description**, the **title** and the **creator's own comments**. Comments are chattier (self-promotion, replies), so **only explicit sponsor wording counts in comments** (e.g. "Thank you to our sponsor PlanetScale!").

### Edge-case rules
| Case | Rule |
|---|---|
| "This video is **not** sponsored" | Cancels weaker signals (but an explicit "our sponsor LG" line elsewhere still wins) |
| A promo line repeated in 60%+ of a creator's videos | Standing self-promotion, **unless** the creator ticks the paid box on most of those videos, in which case it's a long-running sponsor (e.g. Two Minute Papers × Lambda) |
| A link domain in 40%+ of a creator's videos, box rarely ticked | The creator's own product (e.g. David Ondrej's Cloudroom), so ignored |
| "my" / "our" in a soft promo ("check out my demo") | Self-promotion, ignored. Hard offers ("use my code X") still count |
| "Sponsorship inquiries", business emails, "want to sponsor a video?" | Ignored |

### Accuracy (checked against labels made by Claude)
*The reference labels were made by Claude, the AI assistant that also helped write the rules, not by an independent person. Treat the scores as estimates.*

| Sample | Used for | Precision | Recall | Accuracy |
|---|---|---|---|---|
| 100 random videos (91 clear-cut) | Building and tuning the rules | 93% | 96% | 93% |
| **50 new random videos (46 clear-cut)** | **Hold-out test, rules frozen** | **89%** | **89%** | **91%** |

*Final version (after the bug fixes and the comments-only-strong rule): 94% / 96% on the tuning sample, 100% / 95% on the (now seen) hold-out.*

- **The hold-out score is the honest one**, because the rules were never tuned on those videos. Two genuine bugs found by the hold-out were fixed afterwards (a "not sponsored" line cancelling an explicit sponsor; "check out my…" self-promotion). After the fixes the hold-out shows 100% / 95%, but that number is **optimistic** because the hold-out has now been seen.
- **Precision:** when the rules say "sponsored", how often that's right. **Recall:** of the truly sponsored videos, how many the rules catch.
- **"Unsure" videos** (13 of 150, e.g. brand-specific product links that could be affiliate *or* sponsored) were left out of the scores, not forced into a label.
- **The reference labels had errors too:** one hold-out video was labelled "not sponsored" because Claude missed a sponsor line further down the description. It was corrected *after* seeing that the rules disagreed. Before the correction the hold-out scored **84% precision, 89% recall, 89% accuracy**.
- Labels were made by reading text only (title + the start of the description), before seeing the rules' output on those videos.

### What the rules can't see
- **Spoken-only sponsorships** (said out loud in the video but not written anywhere). Measured with a watch check (below).
- **Integrations without sponsor wording** (e.g. "I've been using the new Anker charger…" + an Amazon link).

### Watch check: how many sponsorships are spoken only?
**Method:** 30 random videos where the rules found **no** sponsor text **and** the paid box was not ticked (from 556 such videos). A person (the project author) skimmed each video (mainly the first 3 minutes) and answered:
- **Y**: a clear sponsor is said or shown (e.g. "thanks to X for sponsoring", an on-screen paid-partnership label)
- **S** (suspected): looks promotional, but nothing says it's paid
- **N**: normal video

**Result:** 0 Y, 1 S, 29 N.
- **No spoken-only sponsorships found.** With 0 of 30, the 95% upper limit is about **10%** (rule of three: 3 ÷ 30), so **at most about 55** of the 556 "not sponsored" videos may hide one, and probably far fewer. The sponsored-video count (1,099 at the time, now 1,085) is close to complete.
- **The 1 suspected case** was a 3-minute, entirely positive car video with an **empty description** and no paid box. It may be a loaned or press car rather than a paid deal, which public data can't tell apart. It stays "not sponsored" and is noted as a grey area.
- Checklist with answers: `evaluation/watch_checklist.csv`

---

## 4. Extracting sponsor, product and offer (Claude)

### Why an AI model here (and not in Step 3)
Step 3's yes/no question could be answered with readable rules. Step 4 asks **who, what and which deal**, and brand names are written in endless ways ("thanks to the folks at Notion", "notion.so/ali", "#NotionPartner"). Reading messy text into structured fields is what language models are good at.

### Setup
- **Model:** Claude Haiku 5.5 (the cheapest current Claude model), low reasoning effort.
- **Input:** the title, the description (first 4,000 characters) and any explicit sponsor line the creator wrote in the comments, for each of the 1,099 sponsored videos.
- **Structured output:** Claude must answer in a fixed JSON format (enforced by the API), with these fields for each sponsor:

| Field | Values |
|---|---|
| brand | cleaned company name |
| role | `video_sponsor` (this video's sponsor) / `channel_partner` (on every video) / `standing_affiliate` ("tools I use" lists) |
| product | as written, or blank |
| category | one of 11 fixed options: ai_tool, dev_tool, hosting_cloud, vpn_security, productivity_saas, learning, consumer_hardware, finance, gaming_entertainment, lifestyle_other, unknown |
| offer_types | percent_off, promo_code, free_trial, free_credits, free_download_or_plan, money_off, giveaway, limited_time, none_stated |
| discount_text / promo_code | as written |
| evidence | the exact phrase used, so every answer can be checked |

- **Instructions** say: never guess a brand that isn't in the text; skip the creator's own products, plain retailer links and "sponsorship inquiries"; return nothing if no brand is named.
- **Batch API:** all 1,099 requests were sent in one batch at half price. **Cost: US$0.19** (2.6M input / 0.23M output tokens), with 0 failures.
- **Tested first on 10 videos.** That showed "Tools I use" links and always-on channel partners being counted as sponsors, which is why the **role** field was added before the full run.

### Brand clean-up (`src/clean_brands.py`, `config/brand_aliases.yaml`)
1. **Automatic:** names are compared ignoring case, punctuation and endings like ".com" or "Inc"; the most common spelling wins.
2. **Manual:** 11 alias groups (e.g. "Anker SOLIX" / "Anker soundcore" → Anker; "SpaceX", "xAI", "Grok Bot" → SpaceX AI (Grok)).
3. **Creators' own companies** (David Ondrej's Cloudroom, All About AI's Sikt Intelligence, The AI Advantage Club) are re-labelled `creator_owned` and left out of sponsor analysis.

Result: 362 raw spellings → **335 brands**; **1,022 per-video sponsorships from 311 brands**.

### Accuracy (50 random sponsored videos, reviewed by Claude against the text)
*An AI review, with the extracted answers visible next to the text, so it is not blind.*

| Check | Result |
|---|---|
| Correct sponsor brand(s) | **47 / 50 (94%)** |
| Correct category | 49 / 50 (98%) |
| Offer type | no errors found |

The 3 brand errors: the *product being reviewed* was named as the sponsor (Corsair); a **guess** from the title when the creator had left the placeholder "sponsored by ????" in the description; and a missed HubSpot-sponsored "free cheatsheet" link.

---

## 5. What viewers say about sponsors

### Finding the comments (`src/find_sponsor_comments.py`)
On sponsored videos, a **viewer** comment (creators' own comments excluded) is kept if it:
- **names that video's sponsor** (brand or raw spelling), or
- **talks about the sponsorship itself** ("sponsor", "ad read", "skip the ad", "promo", "sellout"…).

Brand names that are also everyday or programming words (Linear, Box, Lambda, Cursor…) only match when **capitalised**.
Result: **2,489 of 87,485 viewer comments (2.8%)** on 669 sponsored videos.

### Labelling (`src/label_comments.py`, Claude Haiku 5.5, Batch API, about US$0.16)
Each comment gets three fixed labels (structured output):

| Label | Options |
|---|---|
| About | sponsor_product · the_ad · not_about_sponsor (dropped: 363) |
| Tone (towards sponsor or ad) | positive · neutral · negative |
| Reaction | purchase_intent · existing_user · question · product_praise · praise_integration · ad_fatigue · product_criticism · trust_concern · joke · other |

A 15-comment test before the full run showed that positive opinions of the *product* were being forced into "praise for the ad", so **product_praise** was added.

### Accuracy (60 random comments, reviewed by Claude)
*An AI review, with the labels visible, so it is not blind.*

| Label | Correct |
|---|---|
| About | 57 / 60 (95%) |
| Tone | 58 / 60 (97%) |
| Reaction | 57 / 60 (95%) |
| All three | 56 / 60 (93%) |

The notable error: *"This is basically an ad for [competitor]… getting that instead"* was labelled positive purchase intent, but the viewer chose a **competitor**, so it's negative for the sponsor.

### Limits: read before using these numbers
- **Few viewers comment on sponsors** (2.8% of comments). These are the most vocal viewers, not all viewers, and a positive comment is not a sale.
- **Top 100 "most relevant" comments only.** YouTube favours popular comments, and jokes get the most likes (142 on average).
- **Brand comparisons are tangled with creators.** Sentry's 80% positive is mostly ThePrimeagen's comedy ad skits, so it partly reflects *how* the ad was made, not only the brand.
- **Product-review sponsorships** (mostly hardware) mix opinions of the product with opinions of the sponsorship.
- Brands with fewer than 25 relevant comments are not compared.

---

## 6. Analysis

### 6a. Do sponsored videos perform differently? (`src/analysis_performance.py`)
**Fair-comparison rules (set in Step 2, before seeing any results):** long-form videos only, at least 14 days old, from creators with 6+ such videos. The tables below use the first data set (1 Jun to 29 Nov 2026); current figures are in the README and on the site. That data set gives **1,643 videos from 39 creators (1,080 sponsored)**.

**Performance index** = a video's views ÷ that creator's median views. 1.0 means "a normal video for this creator", so a 20M-subscriber channel and a 200k one can be compared fairly.

Three comparisons, from simplest to most careful:

| Method | Result | Clear difference? |
|---|---|---|
| 1. Median index, sponsored vs not | 0.99 vs 1.02 | No (Mann-Whitney p = 0.10) |
| 2. Creator by creator (23 creators with 3+ of each) | Sponsored videos below unsponsored ones in 13 of 23; median ratio 0.88 | No (Wilcoxon p = 0.29) |
| 3. Regression: same creator, video age and length held equal | **−13%** views (95% range −22% to −3%) | Yes (p = 0.01) |

**Splitting by sponsorship type explains it.** A video counts as **dedicated** if the sponsor's brand is in the title (94 videos), otherwise **integrated** (an ad segment inside a normal video, 986 videos):

| Type (vs unsponsored, same controls) | Views | Clear difference? |
|---|---|---|
| Integrated ad segment | −5% (−15% to +6%) | No (p = 0.34) |
| **Dedicated video** | **−46%** (−56% to −33%) | **Yes (p < 0.001)** |

Engagement (likes + comments per 1,000 views) is about the same for all three types.

**How to read this:** an ad segment may cost a few views, but the gap is too small to be sure of; a whole video about a sponsor's product gets about half the usual views. **This is an association, not proof:** creators may choose to sponsor videos on less popular topics, and 64% of dedicated videos are consumer-tech product reviews.

*Plain-English guide to the tests:*
- **p-value:** how surprising the gap would be if sponsorship made no difference. Below 0.05 is the usual bar for "probably not chance".
- **95% range (confidence interval):** the plausible size of the effect.
- **Regression:** compares videos *within* each creator while accounting for video age and length, so differences between channels don't distort the result.

### Data-quality catch during Step 6
The first run reported **2,009** eligible videos, more than the 1,655 that exist. **878 videos had two view snapshots** (one from the interrupted Step 2 run and one from the resume), so they were counted twice. The analysis now uses only each video's **latest** snapshot and checks for one row per video. The Step 2 "younger than 14 days" count was corrected from 170 to **131**.

### 6b. Competitor view and saturation (`src/analysis_competitors.py`)
- `outputs/tables/brand_roster.csv`: every brand, which creators it sponsored, and how often (repeat buys)
- `outputs/tables/creator_saturation.csv`: share of each creator's videos that are sponsored, distinct sponsors, repeat-sponsor rate
- `outputs/tables/competitor_creator_overlap.csv`: competing brands that bought the same creators

### 6c. Creator shortlist scorecard (`src/scorecard.py`, `config/scoring.yaml`)
Six components per creator, each turned into a **0–100 score (percentile rank among the 39 eligible creators)**:

| Component | Measure | Balanced weight |
|---|---|---|
| Reach | median views per video | 20% |
| Engagement | median (likes + comments) per 1,000 views | 20% |
| Sponsor reception | (positive − negative) ÷ sponsor comments (needs 10+) | 20% |
| Ad tolerance | integrated sponsored videos' median ÷ unsponsored median (needs 3+ each) | 15% |
| Availability | 100% − share of videos already sponsored | 15% |
| Consistency | share of videos within 0.5×–2× of the creator's own median | 10% |

- **Missing data is not filled in.** Each creator is scored on what *can* be measured, with the weights re-balanced. **Coverage** shows how much of the scorecard had data. With coverage of 70% or more a creator is **Recommended**; below that, **Promising, unproven**. (A first version filled gaps with a neutral 50, which put a creator with 2 of 6 scores missing at #1. Fixed.)
- **Ad tolerance is often unmeasurable** because many creators sponsor almost every video, leaving no unsponsored baseline.
- **Competing sponsors** in the client's category are shown (not scored), so a brand can decide if it wants to share a creator.
- A **reach-first** weighting is computed alongside, to compare with the "obvious big names" view.
- **Not included (not public):** creator rates, audience demographics and click-through/sales data. The score ranks *likely fit*; it doesn't predict ROI.

---

## 7. The email report

**Pipeline:** `report_charts.py` (4 PNG charts) → `report_summary.py` (key facts + AI summary) → `build_report.py` (HTML) → `send_report.py` (Resend).

- **Charts** use the validated reference palette (fixed colour order, colour-blind-safe for side-by-side marks) and always carry text labels, so colour never carries meaning alone. They are static PNGs because email clients don't run interactive charts.
- **AI summary with a number check.** Claude Haiku receives **only** the computed facts (`outputs/report_facts.json`) and writes the headline, 3 summary bullets and 3 recommendations. A script then checks that **every number in the text appears in the facts**; if not, it retries, and falls back to a plain template if it still fails.
- **What the check does *not* catch:** a real number attached to the wrong thing. In testing, Claude described a creator's *overall shortlist rank* as a "crowding rank". The fix was to give every number a self-explaining name in the facts (`overall_shortlist_rank`, `recommended_rank`, `shortlist_score_0_100`). The final text was also reviewed by Claude before sending.
- **Email format:** table layout with inline styles (works in Gmail and Outlook); charts embedded as inline attachments (`cid:`); a self-contained `report_preview.html` with the charts baked in, for viewing in any browser.
- **Sending:** Resend's free plan (from `onboarding@resend.dev`, to the account owner's address). Sent once for the demo.

---

## 8. Refreshing the data (`src/refresh.py`)

YouTube's API policy limits how long data can be stored without a refresh (30 days). One command looks up the **same** videos and comments again, updates text and counts, deletes anything no longer on YouTube, and redoes the analysis.

- **Free:** YouTube API only (about 3,100 of 10,000 daily units), no AI calls. Existing brand and comment labels are kept.
- **Safe:** everything is fetched before anything is changed, saved in one step, and it stops if more than 8% of items look missing.
- **No new videos are added**, so the study window stays 1 Jun - 29 Nov 2026.
- **Views keep growing:** counts are taken at the refresh date, so results can shift slightly each time.
- **Not covered:** older versions of the published result files remain in the Git history.

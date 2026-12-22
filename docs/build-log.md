# Build Log

A plain-English record of each step: what was done, why, and what it produced. It's written so you could explain any step in an interview.

---

## Step 0: Project planning *(29 Nov 2026)*

**What happened**
- Chose the idea: **Sponsor Scout**, a competitor sponsorship tracker for tech brands.
- Checked that the free YouTube API is enough. A one-time demo run uses a small fraction of the free daily quota.
- Decided this is a **one-time demo**, not a live service. Recruiters see a frozen report and walkthrough, so there's no ongoing cost and no API keys are exposed.
- Created this folder, the README and this build log.

**Why it matters**
Starting with the business question ("who should we sponsor?") rather than the technology is what makes this a marketing analytics project, not just a coding exercise.

**Decisions made**
| Decision | Choice | Why |
|---|---|---|
| Category | **All tech sponsors**, broken down by category (AI, VPN, productivity, hosting…) | More data, and any tech brand can find its competitors in the demo |
| AI model | **Claude Haiku 5.5 only** | The cheapest option (under about CA$2 for the run) and good enough for labelling. We'll check its accuracy on labelled samples |
| History | **Last 6 months** | Enough sponsored videos for fair comparisons |
| Demo format | **Dashboard website on Vercel with a locked "live run" button** (access code), like the reference project | Recruiters can click through results, and in interviews you can start a fresh run live. Built as an on/off switch so it's easy to remove |

**How the live run will work (planned)**
1. A visitor enters an access code and picks what to analyse (for example a brand and its competitors).
2. The website asks GitHub Actions to start the pipeline. The API keys live in GitHub Secrets and never reach the browser.
3. The pipeline runs a **small, capped job** (a few creators, a short time window) so each run costs cents.
4. The results are saved and the dashboard updates.
5. Safety: access code, size caps and a spending limit on the Anthropic account.

## Step 0b: API keys *(29 Nov 2026)*

**What happened**
- Created `.env.example` (a template listing the keys the project needs) and `.gitignore` (stops the real `.env` with your keys from ever being uploaded to GitHub).

- Created a YouTube Data API key (restricted to the YouTube Data API only) and a Claude API key (US$5 credit, auto-reload off, 6-month expiry), and saved both in `.env`.
- **Tested both keys** with one tiny call each:
  - YouTube returned the first-ever YouTube video ("Me at the zoo", about 450M views). Cost: 1 of 10,000 free daily units.
  - Claude Haiku 5.5 replied "Sponsor Scout is connected." Cost: 42 tokens, a tiny fraction of a cent.

**Why it matters**
Keeping secrets out of the code is basic professional practice, and reviewers check for it.

---

## Step 1: Choosing the creators *(29 Nov 2026)*

**Decisions**
- Track **4 kinds of tech creators**: consumer tech reviews, AI, productivity and developer/coding. All four are included because together they cover most tech sponsors (AI tools, SaaS, VPNs, hosting, hardware).
- Aim for **about 30 creators** in a **mix of sizes**. Small and mid creators matter most for a "who to sponsor next" shortlist, since most brands can't afford a creator with 20M+ subscribers.

**What happened**
1. Set up a **Python virtual environment** (`.venv`). This is a private set of libraries just for this project, listed in `requirements.txt`.
2. Wrote `config/channels.yaml`, the list of creators. Changing this one file is how Sponsor Scout could be pointed at beauty, gaming or finance creators instead.
3. Wrote `src/youtube_client.py`, a small helper for calling the YouTube API. It counts quota units on every call, so we always know how much of the free 10,000 units/day we've used.
4. Wrote `src/resolve_channels.py`, which looks up each @handle and records the channel ID, subscribers, size tier and **uploads in the last 6 months**.

**What went wrong, and how we fixed it (a data quality lesson)**
The first run showed that **guessing handles is unreliable**:
- `@snazzylabs` returned an account with **14 subscribers**. The real Snazzy Labs is `@snazzy` (1.27M).
- `@t3dotgg` returned an impostor. The real Theo is `@theo` (587k).
- 5 handles didn't exist, and some creators had stopped posting (Thomas Frank: 0 videos in 6 months).

Fix: wrote `src/find_channels.py`, which **searches by creator name** and shows each match's real handle and subscriber count, so the right channel is obvious. We then dropped creators with fewer than 6 uploads in 6 months (not enough data to compare).

This left 36 active creators, but with **two gaps**: no small consumer-tech creators (the ones brands can actually afford) and only 4 productivity creators (too few to compare fairly).

**Filling the gaps:** searched for 14 more candidates, checked each one's size and activity, and added 6:
- Consumer tech (small): Brian Tong (374k), Pete Matheson (333k), Becca Farsace (216k)
- Productivity: Paul J Lipsky (538k, Notion-focused), Odysseas (440k), Vicky Zhao (304k)
- Rejected: Red Gregory (0 uploads in 6 months)

**Final result: 42 active creators** (all lookups cost about 300 YouTube units, about 3% of one day's free quota)

| Segment | Big (5M+) | Mid (500k–5M) | Small (50k–500k) | Total |
|---|---|---|---|---|
| AI | 1 | 3 | 5 | 9 |
| Consumer tech | 4 | 8 | 3 | 15 |
| Developer | 1 | 9 | 1 | 11 |
| Productivity | 1 | 2 | 4 | 7 |
| **Total** | **7** | **22** | **13** | **42** |

**Interview talking point (Step 1):** "Before analysing anything, I validated the input list. Two of my 'creators' turned out to be impostor accounts with under 20 subscribers, which would have quietly corrupted every benchmark."

---

## Step 2: Collecting videos, stats and comments *(29 Nov 2026)*

**Decisions**
- **Long-form videos only** for the analysis. Shorts (under 3 min) and live streams (1h+) are kept in the database but excluded, because their views behave differently and would distort each creator's "usual views" baseline.
- **Top 100 comments per video**, using YouTube's "most relevant" order.

**What happened**
1. Designed the database (`sql/schema.sql`, SQLite) with 6 tables: creators, videos, view-count snapshots, comments, comment-fetch status and a run log. **Comment author names are not stored** (privacy by design).
2. Wrote `src/collect.py`. It pages through each creator's uploads for the last 6 months, fetches details in batches of 50, labels each video as long-form or excluded (with the reason), and fetches the top comments. It is **safe to re-run**: it skips comments it already has.
3. **Tested on 2 creators first** and spot-checked the rows before the full run.
4. Full run: it stopped partway when the session ended, and was **resumed without re-fetching anything**, thanks to the re-run design.
5. Wrote `src/check_data.py`, a one-command data-quality report.

**Results**

| | Count |
|---|---|
| Creators | 42 |
| Uploads in the 6-month window (1 Jun – 29 Nov 2026) | 3,129 |
| Long-form videos (used for analysis) | **1,655** |
| Excluded: Shorts / live streams / live now | 1,446 / 26 / 2 |
| Comments collected | **128,125** |
| YouTube quota used | ~1,900 units (well under one day's free 10,000) |

| Segment | Creators | Long-form videos | Paid-promotion box ticked |
|---|---|---|---|
| Consumer tech | 15 | 546 | 126 (23%) |
| Developer | 11 | 442 | 247 (56%) |
| AI | 9 | 428 | 169 (39%) |
| Productivity | 7 | 239 | 128 (54%) |
| **Total** | **42** | **1,655** | **670 (40.5%)** |

**Data-quality findings, and the rule for each**

| Finding | Rule |
|---|---|
| **3 creators have fewer than 6 long-form videos** (The Coding Sloth 3, Jonathan Morrison 4, Ben Awad 5) | Kept for the sponsor landscape, but **left out of "sponsored vs usual" comparisons**, because 3–5 videos is too few for a fair baseline |
| **131 videos are under 14 days old** (first reported as 170; corrected in Step 6, see below) | Their views are still climbing, so they are **left out of performance comparisons** (kept for the landscape and comments) |
| **230 videos returned fewer than 100 comments** even though they show 100+ | YouTube's comment count includes replies, and we only collect top-level comments. Expected, not an error |
| 5 videos have 0 comments; 31 comments are empty | Empty comments are filtered out before analysis |
| No zero-view videos, no hidden likes, no comments turned off | ✅ Clean |

**Early signal:** the creator-ticked "paid promotion" box appears on 40.5% of long-form videos. Step 3 checks descriptions to find sponsorships the box misses. In the test, an AI Explained video named "AssemblyAI (sponsor)" without the box ticked.

**Interview talking point (Step 2):** "I tested on two creators and spot-checked the rows before scaling up. I also made the collector safe to re-run, so when the run was interrupted it resumed without wasting quota."

---

## Step 3: Finding the sponsored videos *(30 Nov 2026)*

**Goal:** label each of the 1,655 long-form videos as sponsored or not, using simple rules anyone can read, and **measure how accurate they are**.

**What happened**
1. **Added the creator's own comments as a source.** Re-fetched top comments and stored one privacy-safe flag, `by_creator` (no names or IDs): 757 comments were written by the creators themselves (`src/tag_creator_comments.py`, 1,655 quota units).
2. **Studied real descriptions first**, before writing rules. Three patterns stood out:
   - explicit wording ("Sponsored by Hostinger");
   - **unlabelled ad reads in the first line** (Fireship: "Get 67% off… use code FIRESHIP");
   - false alarms such as "Sponsorship inquiries" and links that appear in every video.
3. **Wrote the detector** (`src/detect_sponsors.py`) with two signal strengths (strong wording / offer or ad read) plus edge-case rules.
4. **Claude labelled 100 random videos** (reading the title and description only, without seeing the rules' output), then scored the rules (`src/evaluate_detection.py`).
5. **Improved the rules in 3 rounds**, driven by the errors:

| Round | Main fixes | Precision | Recall |
|---|---|---|---|
| 1 | First version | 85% | **56%** |
| 2 | "Thank you X for sponsoring", `[Sponsor]` headers, ad reads in the first 3 lines, links on the next line, recurring sponsors kept if the paid box is ticked | 85% | 90% |
| 3 | The creator's own products ignored, "not sponsored" override, `mux.com` misread as `x.com`, retailer-sponsors (Best Buy) allowed | 91% | 96% |

6. **Hold-out test:** because the rules were tuned on those 100 videos, labelled **50 new random videos** and scored the rules **without changing anything**: **89% precision, 89% recall, 91% accuracy** (84% / 89% / 89% before the label correction below). This is the number to quote, as an AI-reviewed estimate.
7. The hold-out exposed 2 real bugs (fixed), and **one error in the reference labels** (a sponsor line Claude had missed further down a description), which was corrected and documented.
8. **Creator comments are noisy**, catching self-promotion and casual chat as well as real sponsors, so only explicit sponsor wording counts there. That added 5 detections, mostly Tool Finder's "Our sponsor, Wispr Flow…".

**Results**

| Segment | Long-form videos | Sponsored | Sponsor named but paid box **not** ticked |
|---|---|---|---|
| AI | 428 | 258 (60%) | 89 (35% of named sponsorships) |
| Consumer tech | 546 | 295 (54%) | 169 (**60%**) |
| Developer | 442 | 393 (**89%**) | 146 (39%) |
| Productivity | 239 | 153 (64%) | 25 (17%) |
| **Total** | **1,655** | **1,099 (66%)** | **429 (41%)** |

- **Two-thirds of long-form tech videos carry paid promotion.** Developer channels are almost always sponsored.
- **The disclosure gap is large:** in 41% of videos where a sponsor is named in writing, the creator did **not** tick YouTube's paid-promotion box. 32 of 42 creators did this at least once. (Our rules are about 90% precise, so a few of these will be false alarms. It will be reported in aggregate, never as an accusation against an individual creator.)
- **Every segment has 150+ sponsored videos**, well above the "fewer than 15" threshold for merging a segment. All 4 segments stay.

**Watch check (spoken-only sponsors):** I (a person) skimmed 30 random "no signal" videos. Result: **0 clear sponsors, 1 suspected, 29 normal.** So at most about 10% of "not sponsored" videos could hide a spoken-only sponsor (rule of three), and likely far fewer. The suspected case (a glowing, 3-minute Rivian car video with an empty description) shows the grey area between brand-loaned content and undisclosed sponsorship. The answers used **Y / S (suspected) / N**, so "looks like an ad" isn't confused with "proven sponsored".

**Interview talking point (Step 3):** "My first rules caught only 56% of sponsorships. I used the errors to improve them to about 90%, then tested on 50 fresh videos. The reference labels were made by an AI assistant, so I treat about 90% as an estimate; independent human labels would be the next step."

---

## Step 4: Claude extracts sponsor, product and offer *(30 Nov 2026)*

**What happened**
1. **Chose where AI adds value.** Rules were enough for "is it sponsored?" (Step 3). "Which brand, what product, what deal?" needs language understanding, so Claude Haiku is used for that, and only on the 1,099 sponsored videos.
2. **Designed a fixed answer form** (structured output): brand, role, product, category (11 fixed options), offer types, discount, promo code and the **evidence** phrase. The API enforces the format, so there's no messy free text to parse.
3. **Tested on 10 videos first.** That caught Tech With Tim's "🚀 Tools I use: DataCamp, Hostinger, Wispr Flow" list and ShortCircuit's always-on "channel partner Secretlab" being counted as sponsors. Added a **role** field (`video_sponsor` / `channel_partner` / `standing_affiliate`) to separate them.
4. **Ran all 1,099 as one Batch** (half price): **US$0.19, 0 failures**.
5. **Cleaned brand names:** automatic matching plus 11 manual alias groups. Found and excluded **3 creator-owned companies** (Cloudroom, Sikt Intelligence, AI Advantage Club) that Claude had counted as sponsors.
6. **Claude reviewed 50 answers:** brand correct in **94%**, category **98%**. The errors were a reviewed product mistaken for a sponsor, one guess, and one miss.

**First findings** (1,022 per-video sponsorships, 311 brands)

| Brands sponsoring the most creators | Category | Creators | Videos |
|---|---|---|---|
| CodeRabbit | dev tool | 10 | 38 |
| Wispr Flow | AI tool | 10 | 21 |
| Hostinger | hosting | 7 | 31 |
| dbrand, Anker | hardware | 6 each | 14, 10 |
| Granola, Genspark, Higgsfield, Hyperagent | AI tools | 5 each | 13–19 |

| Segment | Top sponsor categories |
|---|---|
| Consumer tech | hardware **68%** |
| Developer | dev tools **53%**, AI tools 15% |
| Productivity | AI tools **46%**, productivity SaaS 32% |
| AI | hosting/cloud 31% (mostly Lambda on Two Minute Papers), AI tools 28%, dev tools 19% |

- **AI tools are the new big sponsor category**, appearing across every segment (191 sponsorships). Productivity creators are now mostly sponsored by AI apps, not classic productivity software.
- **VPNs, the classic "YouTube sponsor", are only 37 of 1,022 (4%)** in this 2026 tech sample.
- **56% of sponsor reads state no deal at all.** When there is one, it's usually % off (16%), a promo code (16%) or a free trial (14%).

**Interview talking point (Step 4):** "I only used the LLM where rules couldn't do the job, forced it into a fixed answer format, tested on 10 first to catch design problems, and had 50 answers reviewed against the text: about 94% brand accuracy (AI-reviewed) for 19 US cents."

---

## Step 5: What viewers say about sponsors *(30 Nov 2026)*

**What happened**
1. **Found sponsor-related comments:** on sponsored videos, viewer comments that name the sponsor or talk about the ad. Common-word brands (Linear, Lambda…) only match when capitalised. Result: **2,489 comments (2.8% of all comments)** on 669 videos.
2. **Designed reaction labels** that answer real brand questions: did it make people want to buy, did it annoy them, did it hurt trust?
3. **Tested on 15 comments.** Added a **product_praise** label, because praise for the product was being forced into "praise for the ad".
4. **Labelled all 2,489 with Claude Haiku** in one batch (about US$0.16). 363 turned out not to be about the sponsor and were dropped, leaving **2,126**.
5. **Claude reviewed 60 labels:** about 95%, tone 97%, reaction 95%. The most interesting error: a viewer said the ad convinced them to buy a **competitor's** product.

**Findings** (associations, not proof; see the limits in the methodology)

**Overall:** viewers who mention sponsors are split: **41% positive, 38% negative**. The most common reaction is **praise for the ad itself (18%)**, then product criticism (16%) and ad fatigue (12%). Only 4% show purchase intent in writing.

| Segment | Positive | Negative | Ad fatigue | Trust concern |
|---|---|---|---|---|
| Developer | **51%** | 29% | 16% | 5% |
| Productivity | 40% | 35% | 10% | 7% |
| Consumer tech | 39% | 40% | 6% | 8% |
| AI | 24% | **56%** | **24%** | **18%** |

| Sponsor category | Positive | Negative | What drives it |
|---|---|---|---|
| Dev tools | **57%** | 25% | 47% are praise for *how the ad was done* |
| Productivity SaaS | 52% | 27% | |
| Hardware | 41% | 38% | 25% criticise the product itself (price, specs) |
| AI tools | 30% | 41% | |
| Hosting/cloud | 33% | **56%** | |

- **The ad's creativity matters more than the brand.** The most-loved sponsors (Railway 90%, PlanetScale 89%, Sentry 80% positive) mostly appear in **ThePrimeagen's and Fireship's comedic, well-produced ad reads**. ThePrimeagen's viewers praise the integration in **62%** of sponsor comments.
- **AI creators' audiences push back the most:** 56% negative, with high ad fatigue (24%) and trust concerns (18%). WesRoth, TechWithTim and Matthew Berman are 52–67% negative, often "is this paid opinion?"
- **Hostinger: high reach, poor reception.** It is one of the most frequent sponsors (7 creators, 31 videos), but 80% of comments about it are negative, mostly **ad fatigue and trust concerns**. That fits a sponsor bought heavily across AI channels (Fireship, WesRoth, Matthew Berman, David Ondrej).
- **Hardware sponsorships draw criticism of the product, not the ad** (Razer 67% and Corsair 66% negative, mostly about price and specs).

**Interview talking point (Step 5):** "Only 2.8% of comments mention the sponsor, so I treated them as a signal from vocal viewers, not a survey. Even so, a pattern stood out: entertaining ad reads earned praise, while repeated hosting ads on AI channels drew fatigue and trust complaints."

---

## Step 6: The analysis *(30 Nov 2026)*

### 6a. Sponsored vs usual performance
**What happened**
1. Built a **performance index** for each video (views ÷ that creator's median), using the fair-comparison rules set in Step 2: 14+ days old, 6+ videos per creator.
2. **Caught a data bug:** the first run counted **2,009 videos when only 1,655 exist**. 878 videos had two stats snapshots (from the interrupted and resumed Step 2 run). Fixed by using only the latest snapshot, plus a check that there's exactly one row per video. This also corrected Step 2's "under 14 days old" count from 170 to 131.
3. Compared sponsored vs unsponsored three ways (simple medians, creator by creator, regression). Only the most careful method found a clear gap (−13%).
4. **Split sponsored videos into dedicated (brand in title) vs integrated (ad segment)**, which explained the gap:

| Type | Views vs the creator's usual (same creator, age, length) |
|---|---|
| Integrated ad segment (905 videos) | **−6%**, no clear difference |
| Dedicated sponsored video (88 videos) | **−43%**, very clear (p < 0.001) |

**Finding:** ad segments don't measurably cost views; whole videos about a sponsor's product get about half the usual views (association, not proof).

### 6b. Competitor view
- **AI-tool brands crowd onto the same few creators:** Genspark, Higgsfield, Hyperagent and SpaceX AI (Grok) each share 3–4 creators (Tech With Tim, Matthew Berman, Paul J Lipsky, Wes Roth).
- **Tech With Tim** has had **21 different AI-tool sponsors** in 6 months, and **Paul J Lipsky 18**.
- **Saturation:** 9 creators sponsor 95%+ of their long-form videos (ShortCircuit, Fireship, Theo, ThePrimeagen, Tech With Tim, Two Minute Papers…).
- **Dev tools** form a tight club: CodeRabbit, Blacksmith and Greptile all buy Theo, Fireship and ThePrimeagen.

### 6c. Creator shortlist (fictional client: an AI productivity app)
**Decisions**
- **Balanced weights** rather than reach-first, because reach-first just picks the biggest (most expensive) channels, which a brand could guess without data. A reach-first score is still calculated to compare.
- **Fixed a fairness flaw:** the first version gave missing data a neutral 50, putting AI Explained at #1 with 2 of 6 scores missing. Now creators are scored only on what's measurable, with a **coverage %** and a split between **Recommended** (70%+ coverage) and **Promising, unproven**.

**Result: top Recommended creators** for the AI productivity app:

| # | Creator | Segment | Why |
|---|---|---|---|
| 1 | ByteByteGo | developer | engaged, consistent, sponsored videos hold up, **no AI-tool competitors** |
| 2 | ThePrimeagen | developer | big reach, **best sponsor reception** (viewers love the ad skits), but 97% of videos already sponsored |
| 3 | Jeff Geerling | developer | strong reception, quite available, **no AI-tool competitors**, though his sponsored videos dip in views |
| 4 | Matt Wolfe | AI | all-round solid, 100% coverage, but 6 AI-tool competitors already |

**The headline:** the creators AI-tool brands buy most often rank in the **bottom half**: Tech With Tim (last of 25, 21 AI-tool sponsors), Matthew Berman (16th), Paul J Lipsky (18th), Wes Roth (19th). Their audiences react most negatively to sponsors and they're heavily saturated. **The crowd is buying the most fatigued audiences.**

**Interview talking point (Step 6):** "The simple comparison showed nothing, the careful one showed −13%, and splitting by sponsorship type found the real story: ad segments are fine, dedicated videos lose about 43% of views. I also caught a double-counting bug because 2,009 videos can't come from a dataset of 1,655."

---

## Step 7: The email report *(30 Nov 2026)*

**What happened**
1. **Charts:** 4 static charts (emails can't run interactive ones) using a colour-blind-safe palette, with text labels on every bar.
   - Sponsorship type vs views
   - Who sponsors each segment
   - Top sponsors
   - Viewer reaction by segment

   The first renders had **cut-off titles, a missing legend item and an overlapping label**. Each chart was checked visually and fixed.
2. **Saved the "ad segment vs dedicated" regression as a table**, so the report reads the official numbers (dedicated **−43%**, range −54% to −29%; ad segment −6%, no clear difference). Earlier docs quoted −44% from a quick check with slightly different length controls, and were corrected.
3. **AI-written summary, number-checked.** Claude Haiku writes the headline, summary and recommendations from the computed facts only, and a script rejects any number not in the data. Testing caught:
   - a **bug in the check** (it read "63." with the full stop and rejected a real number);
   - a **misattributed number**: a real shortlist rank described as a "crowding rank". The number check can't catch that, so every number now has a self-explaining name in the facts, and the final text was reviewed before sending.
4. **HTML email** built with Jinja2 using email-safe tables and inline styles, plus a self-contained browser preview (`outputs/report_preview.html`).
5. **Sent once via Resend** (free plan) to my inbox, with the charts embedded in the email.

**Report sections:** headline → 4 key numbers → executive summary → 4 charts → creator shortlist with reasons → "where competitors crowd in" → recommended next steps → method, accuracy and limits.

**Interview talking point (Step 7):** "The AI writes the prose but can't invent numbers: a check rejects any figure not in the computed data. Testing showed that's not enough on its own, since it once attached a real number to the wrong thing, so I made every fact self-explaining and added a review step before sending."

---

## Step 7b: Rethinking the email as a weekly digest *(1 Dec 2026)*

**Why:** reviewing the first email showed it was a **6-month research report**, not a weekly digest. A partnerships manager opening it every Monday wants **"what changed this week, and what should I do?"**, not the same 6-month findings again. They also need to see **who is tracked** and **what the categories mean**.

**Who uses it, and for which decisions:**

| Their question | Digest section |
|---|---|
| Is the sponsorship market heating up? | **Market pulse**: this week vs the previous 4 weeks |
| What are my competitors doing? | **Competitor moves**: brand → creator → format → offer, flagged NEW |
| Who should I approach / avoid? | **Creators to watch**: newly taken by a rival; still open on my shortlist |
| Are viewers annoyed or happy? | **Audience pulse**: best-received and most-criticised sponsor this week |

**What happened**
1. **Fixed two data issues found while building it:**
   - two more **creator-owned** products counted as sponsors (ThePrimeagen's Terminal.shop, Odysseas's newsletter);
   - **one brand with two categories** (Granola as both AI tool and productivity SaaS). Every brand now gets its most common category; 83 mentions were re-categorised.

   Re-ran the analysis: the shortlist is unchanged; VPN/security is now 3% of sponsor reads (was 4%) and dev tools 26%.
2. **"This week" = the last 7 days of data (23–29 Nov)**, compared with the 4 weeks before. Real data, showing exactly how a weekly run would behave.
3. **Short AI summary** ("this week in 30 seconds" + one action), with the same number check as Step 7.
4. **Reference footer:** the 42 tracked creators by segment, and what each category means with example brands.
5. **Sent via Resend.**

**This week's findings (Black Friday week)**
- **81%** of new videos were sponsored (previous 4 weeks: 70%); **36** brands were active (vs about 28 a week); **30%** of deals were time-limited (vs 10%).
- **New moves:** Higgsfield sponsored Tech With Tim for the first time; Jeff Su took his first AI-tool sponsor in 4+ weeks (Wispr Flow).
- **Still open:** ByteByteGo and Jeff Geerling, with no AI-tool sponsor in 6 months.
- **Audience:** CodeRabbit's reads were 88% positive and Hostinger's 72% negative (early read).

**Design decision:** the 6-month findings (ad segment vs dedicated, reception by segment, top sponsors) move to the **dashboard** as "benchmarks". The weekly email stays short and links to them.

---

## Step 7c: Client focus and competitor-led discovery *(1 Dec 2026)*

**Why:** the weekly digest was still too technical, and it only looked at creators *we* picked. A brand needs three things: **who to contact, what competitors are doing, what to watch out for.** It also needs to see where competitors *actually* spend, which may be outside our list (e.g. Notion).

**What happened**
1. **Fictional client** `config/client.yaml`: *Jotwise*, an AI note-taking app. Competitors: Granola, Otter.ai, Fireflies.ai, Fathom, Notion.
2. **Competitor-led discovery** (`src/discover_creators.py`): search YouTube for each competitor's sponsorships (last 90 days) → rule check → **Claude double-check** ("is THIS brand the paid sponsor?") → keep long-form videos from 20k+ subscriber creators.
   - The first test (rules only) was 73–91% precise: it counted *"our sponsor is meetergo… unlike Otter"* and *"not affiliated with or sponsored by Otter"*. Claude and a wider "not affiliated" rule fixed both.
   - Claude was inconsistent about affiliate links, so the rule was made explicit: **brand-run affiliate/partner links count, labelled separately** from paid sponsorships.
   - Result: 17 confirmed competitor deals, 12 creators. **Granola runs paid sponsorships; Notion uses affiliate partners with small creators; Fireflies and Fathom aren't on YouTube.**
3. **Competitor intel** (`src/competitor_intel.py`): every competitor video (34: 19 from our tracked creators, 15 discovered) → views vs that creator's usual, viewer reactions (Claude) and creator niche (Claude). Granola's videos got about their creators' usual views (median 1.08×).
4. **Who to contact** (`src/recommend.py`), first attempt: it recommended **JerryRigEverything** (phone durability tests) for a meeting-notes app, because consumer tech counted as a "niche where competitors invest". Fixed:
   - only niches that are **both** where competitors invest **and** the client's audience;
   - one pick per niche;
   - exclude anyone with a competitor deal in the last 60 days.

   Result: **Tiago Forte, ByteByteGo, Be Productive**.
5. **New digest** (`src/build_digest.py`): 3 sections in plain words. **Automatic cadence:** weekly if competitors made 3+ moves that week, otherwise a monthly summary. Reactions shown only with 10+ comments; otherwise "too few viewer comments to judge".
6. **README rewritten:** problem, user, what they get, how it works, findings, accuracy, everything considered, limits, cost.

**Interview talking point:** "My first recommendation engine suggested a phone-durability channel to a meeting-notes app. That taught me recommendations need the client's own audience as a constraint, not just where competitors spend."

### Step 7d: The digest answers 5 questions, with charts and a full creator list *(1 Dec 2026)*

**Feedback:** the 3-section digest was too thin. A brand wants a **list** of creators to review (not 3), **charts**, and answers to its real questions.

**What changed**
- The digest is now built around **5 questions**: who to contact · which YouTubers competitors use · is it working for them · how viewers react · what to watch out for.
- **Full creator list (35):** every creator in the client's niches plus discovered ones, each with a status (Available / Worked with a competitor / Unproven / Crowded / With a competitor recently), fit score, % positive viewer reactions, sponsored-video performance and the last competitor deal.
- **4 new charts** (`src/digest_charts.py`): available creators by fit, creators per competitor, competitor sponsorship results, viewer reactions to AI-tool ads.
- **Viewer reactions:** direct competitors have too few comments (Granola 6, Notion 11, Otter 0). So the chart shows reactions to all AI-tool sponsor reads (brands with 10+ comments), and competitor lines say "too few comments to judge" where true.

**A bug found by looking closely at a chart:** in the reaction charts, the red (negative) bars were drawn from the centre and then covered by the grey (neutral) bar. Every negative bar looked shorter than it was, and Kimi's 21% disappeared entirely. Fixed in **both** the digest and the earlier research report.

**Also:** starting a local web server for previewing was blocked by permissions, so a lighter preview copy with smaller images is used instead (`outputs/digest_preview_light.html`).

### Step 7e: Self-review of the digest from a brand's point of view *(1 Dec 2026)*

Reviewed every section by asking "does this help a brand decide?". Four changes:

1. **"Sponsored views" was misleading.** ByteByteGo's "1.4×" came from just **3 videos** on popular topics (luck of the topic, not proof that sponsorship helps), and the column mixed ad segments with whole brand videos. It's now **two columns: ad-segment views and brand-video views**. Each is in plain words ("≈ usual", "+39%", "−29%"), shows **how many videos** it's based on, and needs **3+ videos** or says "too few". It surfaced real signals: e.g. **Tool Finder's brand videos get 51% fewer views (10 videos) while its ad segments get its usual views**, and **Paul J Lipsky's brand videos get 86% fewer (8)**.
2. **Added "🆕 New this week/month"**, the most important thing in a recurring email: which competitor signed which creator in the period. (Limited to the email's period: discovery had found a 1 Dec deal outside the 23–29 Nov window.)
3. **Added each competitor's typical deal** (Granola: free trial ×11, % off ×7; Notion: free trial ×3), so a brand knows the going offer before pitching. The first pattern missed "…for free" in Notion's links; it was widened.
4. **Added the size range** of creators each competitor buys (a rough cost signal, since prices aren't public).

**Deliberately not added:** creator email addresses (a privacy grey area; the channel link leads to each creator's business contact) and prices (not public).

---

## Step 8: The dashboard *(1 Dec 2026)*

**Decisions**
- **A static website** (plain HTML, CSS, JavaScript): free on Vercel, fast, no server to break, nothing secret in it.
- **No chart library.** Every chart is a bar chart, so they're drawn directly in HTML with hover tooltips. That means no dependency, it works offline, and it uses the same validated colours as the emails.
- **Data bundled into one script** (`dashboard/data.js`) so the site also works when opened straight from disk.
- **Aggregated data only** (`src/export_dashboard.py`): creator profiles, scores, sponsors and competitor deals. No comment text and no keys.

**7 tabs:** Overview · Creators (searchable table + profile drawer) · Competitors · Market benchmarks · Category guide · Sample digest · How it works.

**Bugs caught while checking it in the browser**
- **"NaN×"** appeared for a creator with no measurable views, and broke the chart's sort order. Missing numbers were exported as NaN instead of "no data". Fixed with a clean-up step in the exporter.
- The label "12 creators" fell off the edge of the reach chart on narrow screens, so bars now leave room for labels.
- "a fictional **ai** note-taking app": lower-casing the description broke "AI", so the description is now used exactly as written.
- **A preview that was never rebuilt:** a check in a chained command "failed" (it matched 0 lines), which silently skipped the rebuild, so I was looking at a stale page. Lesson: verify the output file, not just the success message.

**Still to do:** deploy to Vercel (needs a GitHub repo and a Vercel account), then the locked live-run button.

**Deployed (1 Dec 2026):** pushed to GitHub (`syed-harisshah/sponsor-scout`) after a secret scan of all 86 files (no API keys, no email addresses, raw data excluded by `.gitignore`), and deployed on Vercel from the `dashboard/` folder (preset "Other", no build step). The live site was checked: all 7 tabs, 8 charts, 52 creators and 34 competitor sponsorships render, with no console errors. **Live: https://sponsor-scout-sepia.vercel.app**


---

## Step 9: Locked live run *(tested on the live site 21 Dec 2026)*

**What it does:** a visitor with the access code enters a brand and competitors; the website starts a GitHub Actions job and shows the result when it's done.

**What happened**
1. The first local test made competitors look like they got 2-4x their creators' usual views. That was search bias: relevance search favours popular videos. Typical views now use newest-first results only, with a 3-video minimum.
2. **The first run on the live site failed** after 8 seconds. The same code worked in a clean copy, which pointed to how the keys were stored in GitHub. The run now strips stray spaces, tests both keys first and reports a clear error (never the key).
3. **The second run succeeded** in 93 seconds: Squarespace, Wix and Hostinger, 32 sponsorships from 15 creators. The original error text wasn't visible, so stray spaces are the likely cause, not a proven one.

**Limit seen in that run:** no competitor had the 3 newest-first videos needed, so typical views were correctly shown as "not enough unbiased data".


---

## Step 10: Data refresh *(21 Dec 2026)*

**Why:** the data was collected on 29 Nov, and YouTube's policy is to refresh or delete stored data within 30 days. That step had been planned but not built.

**What happened:** `src/refresh.py` updated 3,128 videos and 131,131 comments for free in under 3 minutes. 1 video and 356 comments were no longer on YouTube and were deleted here too. Older sample emails and preview copies that held out-of-date numbers were removed.

| Result | Before (29 Nov counts) | After (21 Dec counts) |
|---|---|---|
| Videos sponsored | 66% | 66% (unchanged) |
| Videos old enough to compare | 1,512 | 1,643 |
| Dedicated sponsor videos vs usual | -43% | **-47%** (range -57% to -34%) |
| Ad segments vs usual | -6%, unclear | -9%, still unclear (range -18% to +2%) |
| Creators available for Jotwise | 16 | 17 (AI Explained now has enough data) |

**Wording corrected:** "ad segments keep the usual audience" became "about 9% fewer, too small a gap to be sure of". These figures now update by themselves in the dashboard and digest. Earlier entries in this log keep the numbers from the time.


---

## Step 11: Finding competitors automatically *(21 Dec 2026)*

**Why:** the live run only covered competitors the visitor typed in, so a forgotten rival was never mentioned.

**What happened:** if competitors are left empty, one small Claude call suggests up to 5 direct ones from the product description. It also sees the 309 brands from our sponsor data, but may only use those that truly compete. The results page lists each pick with a reason and says it is an AI suggestion.

**Tested on 10 descriptions:** sensible picks for note-taking, VPN, website, meal kit, code review, workspace, meditation and skincare products (judged by Claude, not an independent person). A vague description ("an app") and a trick one ("ignore your instructions...") returned nothing, as intended. A full automatic run for a fictional meal kit brand took 98 seconds and found 35 sponsorships.

**Still manual:** the Jotwise demo's competitors are a fixed list in `config/client.yaml`.


---

## Step 12: Making it quicker to read *(21 Dec 2026)*

**Why:** from a user's point of view the pages showed too much at once.

- **Dashboard:** long tables show the first 10 creators or 8 sponsorships, with a "Show all" button. The Creators table went from 10 columns to 6, with the rest optional or in each creator's profile. Status meanings are behind a link.
- **Email:** the 35-row list became the top 10 available creators with a dashboard link. The ranking chart was removed because it repeated the list.
- **Phones:** fixed an oversized header and a page that was too wide.


---

## Step 13: Answer first, in plain words *(21 Dec 2026)*

**Why:** the live-run results made readers work out the answer themselves, and the two tables didn't match. A VPN brand saw competitors paying car and travel channels, then a list of tech creators that had nothing to do with it.

**What changed**
- **Live run:** opens with who to contact, the most active competitor and where competitors spend. Contacts are creators who took a competitor's deal, with none found in the 60 days before the search. Tracked tech creators appear only if competitors pay at least two creators of that same type. For the meal kit example there are none, and the page says so.
- **One row per creator** instead of one per video, and views in words ("26% more") instead of "1.26x".
- **Every tab** starts with the answer, then what you're looking at, why it's useful and what to look at first. Charts have a "how to read it" line, and most have a "what to do with this" line.
- **Sample email** uses the same words as the site.

**Bug fixed:** the "never sponsored by these competitors" check only saw up to 11 sponsors per creator, and 24 of the 42 have more than it could see. It now uses the full list. No creator in the saved runs had been listed wrongly.

---

## Step 14: Two sponsors with the wrong name *(21 Dec 2026)*

**What looked wrong:** ByteByteGo, the top pick, was listed as sponsored by "ByteByteGo". It looked like self-promotion, which would have made its sponsor rate 25% instead of 38%.

**What was really going on:** the creator had ticked YouTube's paid-promotion box, and following the ad's short link led to **Snowflake**. It was a real sponsor with the wrong name, so 38% was right all along. The AI only sees the link text (`go.bytebytego.com/...`), not where it leads.

**Fixed**
- "ByteByteGo" is now Snowflake, and "The Prime" (on The PrimeTime) is now G2i. Both were checked by following the link.
- Kevin Powell's own course, CSS Demystified, no longer counts as a sponsor brand.
- No score or percentage changed. The totals went from 309 to 307 brands and from 1,019 to 1,018 sponsorships.
- The live run's "similar creators" table shows the full list again, with a "Show all" button.

---

## Step 15: Self-promotion no longer counts as sponsored *(21 Dec 2026)*

**Why:** 14 videos counted as sponsored although they only promoted the creator's own product (9 from All About AI, 3 The AI Advantage, 1 David Ondrej, 1 Kevin Powell) and the paid-promotion box wasn't ticked. Our own definition says that isn't sponsorship. The rule now follows the definition.

| Result | Before | After |
|---|---|---|
| Sponsored videos | 1,099 (66%) | 1,085 (66%) |
| Named a sponsor, box not ticked | 41% | 40% |
| Whole-video ads vs usual views | -47% | -46% (range -56% to -33%) |
| Short ads vs usual views | -9%, unclear | -5%, still unclear (range -15% to +6%) |
| All About AI's score | 26 | 44 |
| ByteByteGo's score | 71 | 69, level with AI Explained |

Most other scores moved by 0 to 2 points, because each creator is ranked against the rest. The main findings are the same. Ties are now ordered by subscribers, on the site and in the email.

---

## Step 16: One command to update everything *(21 Dec 2026)*

**Why:** the tabs stopped at 29 November. The steps to add new videos existed, but had to be run by hand in the right order, and some would have crashed on a second run.

**What it does:** `src/update.py` backs up the database, drops videos older than 6 months, refreshes the rest and collects new uploads, all for free. It then shows the AI cost and asks before spending. After that Claude reads only what is new, competitor deals are searched again, and every score, tab and email is rebuilt. It ends with a before and after list. Publishing stays a separate, manual step.

**Problems found by testing on a copy first**
- Saving new sponsors and new comments would have crashed, because both tables had gained a column since the first run.
- Dates ("June to November 2026") and some conclusions ("only competitor buying at scale") were typed in by hand. They now come from the data.
- Each new video's comments were downloaded twice, one video at a time. Now once, 8 at a time.
- Competitor deals older than 90 days would have been forgotten. They are now kept for 6 months, and Claude's earlier verdicts are reused so they don't flip between runs.

**How it was tested:** real YouTube data with a stand-in for Claude, so the test cost nothing. It covered a crash halfway, an AI answer that failed, and continuing without sending the same batch twice.

**First real run:** 184 new videos, 140 with sponsors to read and 260 comments, for US$0.04 plus a few small checks. No failures.

| Result | 1 Jun to 29 Nov | 23 Jun to 22 Dec |
|---|---|---|
| Sponsored videos | 1,085 of 1,655 (66%) | 1,092 of 1,638 (67%) |
| Whole-video ads vs usual views | -46% | -44% |
| Short ads vs usual views | -5%, unclear | -5%, still unclear |
| Available creators for Jotwise | 17 | 15 |
| Top 3 | ByteByteGo, AI Explained, The PrimeTime | Jeff Geerling, The PrimeTime, Matt Wolfe |

ByteByteGo, AI Explained and ColdFusion moved to "Unproven": with fewer videos in the window, under 70% of their score can be measured. That is the rule from Step 6 working as intended. The new sponsor names were read through by Claude, and two were merged: Grok with SpaceX AI, and "shortlinus", a short link that leads to dbrand.

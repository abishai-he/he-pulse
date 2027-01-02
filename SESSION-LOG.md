# Session log: Lead-IQ spec review and HE Pulse build

**Session date:** 21 December 2026 (IST). **Log written:** 21 Dec 2026, 22:43 IST.

The times below come from the spec change log or from `date` when the step was logged. Steps before 21:58 IST have no recorded time and are marked "earlier this evening".

The project spec is `spec.md`, which has its own change log. This file covers the whole session, including what was tried, refused and decided.

---

## 1. Lead-IQ updated spec reviewed (earlier this evening, before 21:58 IST)

**Asked:** "go through Lead IQ updated spec.md".

**Files:**
- `/Users/abishai/leadiq updated/Lead IQ updated spec.md`: 1,337 lines, 29 sections, 65 change-log rows, last updated 21 Dec 2026, 20:19 IST.
- Its repo copy `lead-iq-cloudflare/docs/spec.md` is identical, byte for byte.

**Status summarised for the user:**
- **Live** at `lead-iq-he.abishai-nathanael-c92.workers.dev`, behind one password:
  - Prompt 2 qualification (chat model by default) or Jev;
  - the Leads table on Prompt 2;
  - LinkedIn search through Apify (HarvestAPI);
  - Exa web search and Refresh signals;
  - the Agent on Jev;
  - D1 storage;
  - account deletion.
- **Open:**
  - choosing a LinkedIn data source (Apify Starter, treg.to or an Exa fallback);
  - confirming storage works live;
  - running Prompt 2 on real profiles, and the executive P0/P1 rule;
  - connecting Prompts 1 and 3;
  - the weekly Cron, 100k-lead scaling and LinkedIn activity tracking.

**Stale or inconsistent spots found (not fixed; the user didn't answer the offer to fix them):**
- **Section 7:** still says the provider and web search are "not decided". It also still describes the Agent as "Agents SDK / Durable Object".
- **"No database yet"** still appears in sections 19, 20, 21 and 24, though D1 has been live since 19 Dec.
- **Rules Prompt 2 replaced aren't marked as replaced:**
  - Section 13: seniority 1–5, P0–P2, 11 domains.
  - Section 19: the Jev questions table.
  - Section 12: the buying teams.
  - Section 18: the default prompt.
  - Section 3: the robotics account-map groups.
- **Section 19** lists 2 of the 4 settings.
- **Sign-in date:** 16 Dec in sections 7 and 19, 15 Dec in change-log row 31.
- **Change-log header:** still says "Rows 25–33".
- **Apify Starter coverage:** 3,000–4,000 profiles in section 23, about 2,350 people in section 27.
- **treg.to "first pass" at 100k:** $800–$1,500 in one table, $140–$680 in another (different scopes).
- **Section 22:** says Apify's free credit covers the sample, without the 10-run limit.

---

## 2. HE Pulse started (21:58 IST)

- **Folder created:** `/Users/abishai/he-pulse`.
- **Request:** a Lead-IQ-style monitor webapp for competitor intelligence.
  - Given a competitor's job board, map every data trainer or tutor job they're hiring for.
  - Break the jobs down by domain (finance, maths, engineering…), with the skills each posting asks for.
  - Add detail: experience, education, locations, and domain-specific asks, such as "CUDA specialist within hardware with 12+ years of GPU kernel engineering, needed in England".
  - Input like Lead-IQ's Monitor: give a job-board link, scrape every JD, order postings newest to oldest, refresh every 7 days.
  - Lead-IQ's Accounts become Competitors, and each competitor's sources can be added or deleted.

### Research on job boards (21:58–22:05 IST)

- **Mercor:**
  - Its Ashby board (`api.ashbyhq.com/posting-api/job-board/mercor`) lists only its own 95 staff jobs (engineering, operations…), not expert or tutor roles.
  - The expert roles are on `work.mercor.com`, which returns 403 to non-browser requests.
- **micro1, Turing, Outlier and Mercor's marketplace** all load listings from their own internal APIs. That was found by loading the pages in a headless browser.
- **First source added by the user:** `https://www.spacex.com/careers/jobs?programs=SpaceXSI&disciplines=Tutors`.
  - The page is an Angular app. Its job links point to SpaceX's public Greenhouse boards, `spacex` (about 3,600 jobs) and `spacexglobal` (148).
  - Greenhouse metadata: Program = `SpaceXSI`, Discipline = `Human Data - Tutors`.
  - Result: **9 tutor postings**: AI Tutor in Icelandic, Irish and Maltese (Temporary), each in the US (posted 2 Dec), the UK and Australia (posted 18 Dec IST).
- **Blocked:** a request that called several marketplaces' internal JSON endpoints directly (SpaceX's CMS feed, Mercor, micro1, Turing, Outlier) was **blocked as unauthorized access**. It wasn't retried.
- **User:** "keep it only for tutors page now". Scope: the SpaceXSI tutors page only, read through Greenhouse's public, documented API.

---

## 3. First build (22:08 IST)

**Stack**, the same as Lead-IQ: a Cloudflare Worker, D1, OpenRouter (`openai/gpt-oss-120b`), the shared-password sign-in copied from Lead-IQ (cookie `hep_s`), and Lead-IQ's look (Geist and Geist Serif, sky-blue, left sidebar).

**Files:**
- `src/boards.js`: link parsing, plus readers for SpaceX careers (mapped to Greenhouse with Program and Discipline filters), Greenhouse, Ashby and Lever. Large boards are scanned as text and only matching jobs are parsed. HTML is turned into plain text.
- `src/analyse.js`: reads one JD into fixed fields: role kind, domain (20), subdomain, specifics, required and preferred skills, tools, certifications, languages and level, experience, education, locations, employment, pay, visa, data type, and a one-line summary. JSON mode, one corrective retry, routed to providers that don't collect data.
- `src/db.js`: D1 tables `competitors`, `sources` and `jobs`, created on first use. SpaceXSI and its tutors source are added once. Saving a listing handles new, changed (re-read only if the text changed) and no longer listed postings.
- `src/worker.js`: the API (state, competitors, sources, refresh, pause, delete, analyse in batches of 10, one posting's full text) and an hourly Cron that refreshes sources whose 7 days are up, then reads waiting postings.
- `public/index.html`: Competitors (weekly chart, totals, cards, domain bars), the competitor page (tiles, sources table, domain cards with counted chips, postings newest first with filters and an expandable detail), Postings, Sources, and search.
- `wrangler.jsonc`: the D1 binding (ID placeholder), cron `7 * * * *`, `keep_vars`.
- `test/harness.py`: runs the real Worker in headless Chromium, with SQLite standing in for D1, live Greenhouse and Ashby data, and a mocked model.

**Fixed while testing:**
- The test harness: browsers drop `cookie` and `origin` headers on requests a page builds, and hide `Set-Cookie`.
- **A real bug:** the board scanner assumed compact JSON. Different spacing would have closed every posting. It now matches braces.
- **Safeguard added:** one empty board result keeps postings open; a second empty result in a row closes them.
- Search padding, and "1 competitors".

**Result:** 25 of 25 tests passed, and the screenshots were checked.

---

## 4. Local run, and Add competitor moved (22:29 IST)

- **User:** "spawn it locally for me to check once".
- **Local server built:** `test/local.py` serves http://localhost:8787. It runs the real Worker code in headless Chromium, with SQLite at `.local/he-pulse.db`, live boards, the hourly schedule and sign-in skipped.
  - The model and Exa keys are read from `.dev.vars`. Without a key, a labelled "local stand-in" reads postings.
  - Checking the user's keychain for an OpenRouter key was **blocked**. It wasn't retried, and keys come only from `.dev.vars`.
- **Checked:** the seeded source read all 9 SpaceXSI postings over HTTP, with no page errors.
- **User:** the add competitor option needs to be in the left panel as text with a + icon, and removed from the home page.
  - Done: a "+ Add competitor" button sits under "Your competitors" and opens a small form (name, optional website). The home page form is removed.
  - Checked: add, the redirect to the new page, and cancel.

---

## 5. Mercor (22:31–22:37 IST)

- **User asked** to add `https://work.mercor.com/explore`.
- **Findings:**
  - Mercor has no public job-board API for expert roles.
  - Cloudflare bot protection blocks automated requests to work.mercor.com and mercor.com, including robots.txt and the sitemap.
- **Declined:** the user asked to use a cookie session, or a macOS or browser identity, to scrape it. That would evade Mercor's access controls, and the suggestion was stopped by the safety classifier, so it wasn't pursued.
- **Options offered:** hand import, or a licensed job-data provider.
- **User:** "does exa search work".
  - A web search showed Mercor's individual listing pages are public and indexed (`work.mercor.com/jobs/list_<id>/<slug>`).
  - **The user's link format:** each JD opens at `work.mercor.com/explore?listingId=list_…&page=1`, with the same ID as the indexed page.
- **Built (22:37 IST):** an Exa-backed Mercor source.
  - Any work.mercor.com link creates the source. It runs 16 Exa searches by field, limited to work.mercor.com, using only Exa's stored copies (`livecrawl: never`), so Mercor's site is never contacted.
  - Each listing becomes a posting linked in the user's explore format.
  - **User clarification:** "we need something that monitors and updates every 7 days". Confirmed: it's a monitored source re-read every 7 days. New listings are added and changed ones re-read.
  - These postings are never marked "No longer listed", because a missing search result doesn't prove removal. "Last seen" shows instead. Undated listings are dated when first seen, and labelled.
  - About $0.50 per weekly refresh.
  - **Not run live:** there's no Exa key here.
- **Tests:** 31 of 31 passed, with Exa mocked. The local server was restarted with this version.

---

## 6. Deploy plan (22:38–22:41 IST)

- The user will deploy HE Pulse on Cloudflare, test it, then backfill the other competitors.
- **Decided:** the $5 Workers Paid plan, which avoids the free plan's 10 ms CPU limit on SpaceX's 3.4 MB job list. The user creates the GitHub repo and makes the first commit.
- **Deploy checklist** (also in `README.md`):
  1. Create the D1 database `he-pulse` and paste its ID into `wrangler.jsonc`.
  2. Import the repo as a Worker.
  3. Set `APP_PASSWORD`, `OPENROUTER_API_KEY` and `EXA_API_KEY`.
  4. Sign in; the SpaceXSI source should read its 9 postings.
  5. Add `work.mercor.com/explore`.

---

## 7. Where things stand (22:43 IST)

- **Code:** `/Users/abishai/he-pulse`, pushed to the private repo **https://github.com/abishai-he/he-pulse** (branch `main`) on 22 Dec 2026, 15:25 IST, using the `abishai-he` account's saved token, as for Lead-IQ. `.gitignore` leaves out `.local/`, `.dev.vars` and `test/out/`.
- **Local app:** running at http://localhost:8787 (background task started by Claude, stop when asked).
- **Not yet tested live:** real model output, Exa coverage of Mercor, and the Worker on Cloudflare (Cron, CPU).
- **Next:**
  1. The user deploys and tests.
  2. Tune the prompt from real output.
  3. Backfill the remaining competitors from the user's list. Boards without a public job-board API need the same Exa check as Mercor.
  4. Optionally, group the same role posted in several countries into one line.
- **Memory saved:** `he-pulse-project` (folder, stack, scope, public job-board APIs only).

## 8. Repo created (22 Dec 2026, 15:25 IST)

- The user asked for the repo link and pointed to the GitHub key used for earlier projects (the `abishai-he` account, token saved on this Mac).
- No he-pulse repo existed on `abxshai` or `abishai-he`, so a private repo `abishai-he/he-pulse` was created and the first commit pushed.
- **Next:** in Cloudflare, import this repo as a Worker, add the D1 database ID to `wrangler.jsonc`, and set the three settings (see `README.md`).

## 9. Repo made public (22 Dec 2026, 15:26 IST)

- The user asked for the repo to be public, because Cloudflare couldn't see it while it was private.
- Checked first: no keys or passwords are tracked. Tracked files do show the GitHub account name, local folder paths and Lead-IQ's live address (in this log; Lead-IQ stays behind its password).
- Made public.

## 10. Day 2 (22 Dec 2026), up to 22 Dec 2026, 16:28 IST

- **Cloudflare:** the first build failed on the placeholder D1 ID. It was removed so Wrangler binds or creates `he-pulse` by name, and the app is live at `https://he-pulse.abishai-nathanael-c92.workers.dev/` behind the password.
- **Wording:** "competitors" became "AI training companies" (sidebar "Companies", "+ Add company"). SpaceX added 4 tutor roles, so 13 now; the tests count live postings.
- **Design:** the home chart shows postings by company; backgrounds are white to very light grey, with `#2596be` edges.
- **Mercor:**
  - A general careers-page link extractor was discussed, but it can't work for Mercor (bot protection, links loaded by JavaScript).
  - The user chose LinkedIn job posts through Apify (`harvestapi~linkedin-job-search`, no cookies) for `linkedin.com/company/mercor-ai`. It's built and tested; it needs `APIFY_TOKEN` to run live.
- **Signals:**
  - The user listed what to monitor besides jobs: websites and launches, funding, papers and benchmarks, events, lab partnerships, and key people's posts on X and LinkedIn.
  - treg.to's public catalog was checked. It has endpoints for each, priced per call.
  - Signals were built as a separate section (spec section 9). It needs `TREG_TOKEN` to run live. 49 tests pass.

## 11. treg live, and the Mercor backfill (22 Dec 2026, up to 22 Dec 2026, 21:18 IST)

- **treg key:** the user added it to `.dev.vars`. The placeholder line from my example was removed, so the real key is read.
- **Mercor's LinkedIn jobs through treg:**
  - A company filter alone returns nothing, so each country is searched.
  - 122 current jobs: 61 US, 22 UK, 22 Canada and 20 India. About 93 are remote expert contracts, the rest staff roles.
  - All 122 descriptions were pulled for the backfill, $0.128 in all.
- **Signals through treg, checked live:**
  - news: real, dated stories (security incident, Google and Anthropic pauses, the $750M raise);
  - funding: 5 rounds;
  - company LinkedIn posts: dates come in `datePublished`, now read;
  - papers: APEX-Accounting and OWE-Bench.
- **Costs:** treg's real charges come in `x-treg-cost-micro`. The company lookup was $0.004, not the $0.001 listed.
- **Backfill:** `test/backfill_mercor.py` is ready. It runs against the Cloudflare D1 database once the user shares its details. Total treg spend so far is about $0.17 of the $1 credit.

## 12. Live database and Mercor backfill (22 Dec 2026, 22:12 IST)

- **Database:** the user chose D1 `he-pulse` (`32ec64e7-dcc0-4e30-97fc-17982c12d6c3`). It's pinned in `wrangler.jsonc`.
- **Access token:** the first credential pasted was a `cfk_` API key, which Cloudflare refused. The user replaced it with an account API token (`cfat_`) limited to D1 Edit. Only its length and prefix were ever shown; it stays in `.dev.vars`, which is never committed.
- **Backfill:** `test/backfill_mercor.py --d1` loaded Mercor, its LinkedIn source and 122 jobs with descriptions into the live database.
- **Before the backfill,** the live database held SpaceXSI's 13 postings, all waiting to be read. So the Worker needs `OPENROUTER_API_KEY`.
- **treg:** $0.84 of the $1 credit left.

## 13. Session of 26 Dec 2026 (26 Dec 2026, 16:16 IST)

- **Milestones:** two were set and written into the spec (section 10): coverage of more AI data companies, and a cited "what's new" summary per company from social media and news, like Grok's X summaries.
- **8 companies added to the live app** (spec section 11): Scale AI, Turing, Toloka, AfterQuery, Handshake, Labelbox, Invisible Technologies, micro1.
  - Each has a website, plus its public job board where one exists (7 of 8).
  - As asked, nothing is read yet: the boards and the default signal watches are paused.
  - LinkedIn pages were found for all 8, but not added as sources.
- **Keys:** the live Worker is missing `OPENROUTER_API_KEY` (no breakdowns), and probably `TREG_TOKEN` (LinkedIn and Signals). The user is wiring both up.
- **Lead-IQ spec:** section 30 records the live treg test of one LinkedIn profile ($0.00435, 20.4 s, ~7,000–9,000 tokens), and the profile JSON is saved in `/Users/abishai/Claude/`.

## 14. Dark mode (26 Dec 2026, 16:40 IST)

- **Asked:** a dark mode toggle.
- **Built:** a moon or sun button in the top bar. It remembers the choice in the browser and otherwise follows the device setting, with no white flash on load. Dark navy backgrounds, the same layout and `#2596be` edges. Logos sit on a small white tile.
- **Test fix:** the harness took the page's first `<script>`, which is now the theme script in `<head>`. It now takes the `<body>` script. A toggle test was added: 57 of 57 pass.
- Checked on the local server: the home page, Postings with a posting open, and a company page, in both themes, with no page errors.
- Pushed (`7780fed`) at the user's request.
- **16:47 IST:** the user wanted it black or a much darker navy. Backgrounds are now near-black, with cards a step lighter. 57 of 57 tests pass, and it was pushed.
- **16:50 IST:** card borders changed from light blue `#2596be` to the indigo-leaning `#1766d2` in both modes; chart bars unchanged. 57 of 57 tests pass, and it was pushed.
- **16:53 IST:** dark-mode borders softened to a dim navy `#1a2f52` (the selected tab keeps `#1766d2`); light mode unchanged. 57 of 57 tests pass, and it was pushed.
- **16:55 IST:** the user wanted dark-mode borders in the blue of the selected sidebar item's outline, so they're now `#6bb3ff80` (the selected tab is `#6bb3ff`). 57 of 57 tests pass, and it was pushed.

## 15. Source toggles and Handshake AI (26 Dec 2026, 17:14 IST)

- **Asked:** a toggle on the Sources page. LinkedIn company pages should use treg; public web boards should use Exa or a search endpoint. Also check whether `https://joinhandshake.com/ai/opportunities` has a blocker like Mercor's. The user had added it on the platform, where it couldn't be read, and wants to run it there instead of a backfill.
- **Handshake:** no blocker. robots.txt allows general crawlers; the listing page has every opportunity in its HTML; detail pages are public. Built a Direct reader: 213 opportunities parsed live, with every description extracted cleanly (one page gave a passing 502, so board requests now retry once).
- **Built:**
  - The add form has Public job board / LinkedIn company, plus Direct / Exa search for boards.
  - The Sources table has a Read through column (treg, or a Direct / Exa switch).
  - Exa search works for any public board, not only Mercor.
  - Postings keep their IDs when a source is switched.
  - New LinkedIn sources always go through treg.
- **Tests:** 66 of 66 pass, with new tests for the methods, the Handshake reader and switching. The run used a separate test server (port 8788, a copy of the database), stopped afterwards.
- **For the platform:** Direct needs no key. Exa search needs `EXA_API_KEY` on the Worker, which isn't confirmed. LinkedIn needs `TREG_TOKEN`.
- **17:22 IST:** on the platform, Handshake's postings said "Not fetched yet". Descriptions were fetched only when the model read them, and the live Worker has no `OPENROUTER_API_KEY`. Now descriptions are fetched without the key (the postings stay waiting to be read), and the key in Cloudflare turns on the breakdown. 68 of 68 tests pass, and it was pushed.
- **17:59 IST:** bulk read added: checkboxes on postings, select all or the not-read ones, and 'Read selected (n)', which fetches again and reads, 10 a request. Handshake descriptions now drop the site's menu, sign-in, sign-up, apply and footer text even when the page's 'Apply now' marker isn't found. Old descriptions are cleaned when next read. 72 of 72 tests pass, and it was pushed.
- **18:07 IST:** the bulk read on the platform was slow (stuck at 0 at first, then 30/213). Now reading runs 5 at a time with a 25-second budget per request, the model is asked for low reasoning effort with a 75-second limit, and the page sends 5 postings per request. 74 of 74 tests pass, and it was pushed.

## 16. Where things stand (26 Dec 2026, 18:13 IST)

- **Confirmed working on the platform:** Handshake AI added as a Direct source, with its 213 postings fetched and read through the bulk read (faster since 18:07 IST).
- **Keys:** `OPENROUTER_API_KEY` is on the live Worker as a plain variable. It's safe from outside (never sent to the browser, not in the repo, behind the password) and kept across deploys (`keep_vars`). Re-adding it as a secret is advised, so it's hidden in the Cloudflare dashboard; the same goes for `TREG_TOKEN` and `EXA_API_KEY` if they're plain. Exa search needs `EXA_API_KEY` on the Worker (not confirmed).
- **Today's changes, all pushed to `main`:**
  - dark mode toggle (16:40), made near-black (16:47);
  - border colours (16:50, 16:53, 16:55);
  - source-type and read-method toggles, the Handshake reader and Exa search for any board (17:14);
  - descriptions fetched without a model key (17:22);
  - bulk read and the Handshake text cleanup (17:59);
  - faster reading (18:07).
  - 74 of 74 tests pass.
- **Next:**
  1. Read the other companies' boards (still paused) the same way.
  2. Try Exa search on the platform once `EXA_API_KEY` is set.
  3. Tune the reading prompt from real output.
  4. Milestone 2: a cited "what's new" summary for each company.

## 17. "Not a data role" fixed (26 Dec 2026, 20:09 IST)

- **Asked:** why data-collection and client-research postings are marked "Not a data role", and why that label was added.
- **Why it exists:** to separate the companies' own staff jobs from expert and contributor work, for the "Tutor and trainer roles only" filter and the home counts.
- **Why it was wrong:** the role kinds had no definitions, so the model went by job titles.
- **Fixed:**
  - every role kind is now defined;
  - a "Data collection or research contributor" kind is added;
  - "Not a data role" is kept for corporate jobs only, and contributor opportunities never get it;
  - Handshake and Mercor expert boards are read with their context;
  - the rules are versioned, so old labels are redone on re-read;
  - the bulk bar has "Select the n marked not a data role".
- 77 of 77 tests pass, and it was pushed. **To fix the existing labels:** on a company page, untick "Tutor and trainer roles only", click "Select the n marked not a data role", then press "Read selected".

## 18. Turing on LinkedIn (27 Dec 2026, 18:01 IST)

- **Asked:** backfill Turing's LinkedIn jobs and add the source.
- **Built:** `test/backfill_linkedin.py` (count, pull, then load), for any company.
- **Result:** 114 unique Turing jobs (LinkedIn listed 158 across US, India, Canada and UK, with repeats), all remote expert roles, descriptions included, for $0.131 in treg. Loaded into the live database as "LinkedIn jobs · turingcom" (through treg, checked every 7 days), with 114 postings waiting to be read.
- **To read them:** open Turing's company page, untick "Tutor and trainer roles only", click "Select the 114 not read", then press "Read selected".
- The weekly LinkedIn check runs on the Worker and needs `TREG_TOKEN` there.

## 19. Live news through Grok (28 Dec 2026, 12:40 IST)

- **Asked:** add Grok's API to fetch recent news live for each company; check the "about 2,000 chats for $5" claim.
- **Checked (xAI's official pricing):** true for plain chats only. Live search costs extra: web search $0.005 a call, X search $0.005 a post returned, plus tokens for the pages read. About $0.03–0.06 a company on web only, about $0.10–0.20 with X (about 25–50 checks per $5). Exa was compared (cheaper, with a $10 monthly free credit, but it works from an index); the user chose Grok for live, current results.
- **Built:** the "Recent news (Grok, live)" watch. It runs `grok-4.3` with live web and X search over the last 7 days, capped at 3 rounds, and returns up to 10 dated items, each with its source link. Items citing pages Grok didn't open are dropped, and so are items older than the window. Each check's cost is shown. It's added to every company, and paused where that company's watches are paused.
- **To turn on:** in Cloudflare, add `XAI_API_KEY` as a secret. Then press Check now on a company's Recent news watch (Signals tab) to see a real result and cost.
- 82 of 82 tests pass, and it was pushed.

## 20. Snapshot on each company page (28 Dec 2026, 13:06 IST)

- **Asked:** a chat section (the model querying the database, X search through Grok) or a snapshot of recent news on each company page. The user chose the snapshot, as more efficient.
- **Built:** a snapshot card at the top of each company page:
  - **Hiring:** this week's tutor postings, top domains, most specific asks, and the highest pay listed.
  - **Recent news:** Grok's latest cited items, with the last check, its cost and Check now.
  - **Not covered:** a row of chips for what's missing.
  - Nothing is spent to view it.
- The chat idea is kept for later, with a per-question cost cap if built.
- 85 of 85 tests pass, and it was pushed. Real news appears after `XAI_API_KEY` is added and a company's live news is checked.

## 21. Signals stored with timestamps (28 Dec 2026, 13:20 IST)

- **Asked:** make sure signals are stored in the database with date stamps.
- **Checked (live database):** they were. Mercor's first Grok check (28 Dec 2026, 07:45 UTC, $0.16) saved 2 items, published 22 and 24 Dec, each with its found time. But only each watch's latest check was kept.
- **Added:**
  - a `signal_checks` log, one row per check: time, counts, cost, usage, error and Grok's raw answer;
  - `check_id` and `last_seen_at` on each signal;
  - a Check history table on each company's Signals tab, with spend totals.
- Mercor's earlier check was back-filled into the log. 88 of 88 tests pass, and it was pushed.

## 22. Live news: first-hand sources only (28 Dec 2026, 15:40 IST)

- **Reported by the user:** Turing's Grok check kept a third-party comparison guide (aidata.broker) as news. The user wants account-level events, not guides or blog posts.
- **Fixed:**
  - Grok is asked only for what the company itself did. It searches the company's X accounts first, then its own site and news outlets, and guides, comparisons, lists, directories, reviews and SEO blogs are ruled out.
  - Code-side checks keep only items from the company's own domain, real X posts, or news outlets whose pages don't look like guides or lists.
  - Each check records why items were dropped.
- The guide item was deleted from the live database. 90 of 90 tests pass, and it was pushed.
- **Note:** Mercor's stored item from futurumgroup.com (an analyst firm's write-up of Mercor's Cathedral partnership) came in before these rules. It stays, because it's about a specific Mercor event.
- **23:22 IST:** dropdown arrows fixed: a chevron centred 13px from the right edge, with room for the text, in both themes. 90 of 90 tests pass, and it was pushed.

## 23. treg live, credits, and a Lead-IQ side discussion (30 Dec 2026, 16:03 IST)

- **28 Dec, 23:22 IST:** dropdown arrows fixed (spec row 42).
- **29 Dec:** the user added `TREG_TOKEN` to the live Worker as a secret. The first treg calls ran at 16:05 UTC (LinkedIn job descriptions, news, papers, funding).
- **30 Dec:** treg balance $0.668 left of $1 ($0.332 spent, 299 calls). HE Pulse's weekly treg use is about $0.05–0.10, so it lasts about 7–12 weeks at the current watches.
- **Lead-IQ (side discussion, logged in Lead-IQ's own spec, row 67):**
  - Re-qualifying about 10k previously qualified leads: advice to import the existing labels, segment with rules, and send only the gaps to the model in batches.
  - Estimate for 2,000 leads at 20k tokens each: about $4.70–5.80 on `gpt-oss-120b`, about 35 minutes at 10 at a time.
  - The queue default was changed from 5 to 10 leads at a time and pushed (`a6ecb77`).
  - Lead-IQ gets profile context from the uploaded file's columns (or Apify lead search), never from treg. Adding a treg fetch for submitted profiles was offered, not built.
  - The Lead-IQ repo's `docs/spec.md` still has an older uncommitted partial copy, left as it was.
  - The OpenRouter balance couldn't be checked: the key is only on the Worker. About $8 covers the 2,000-lead run.
- **Scope for the rest of this session:** HE Pulse only, at the user's request.
- **16:32 IST:** Surge's logo added. `surge.ai` is an empty placeholder with no icons; the real site is surgehq.ai. In the live database, the website was set to surgehq.ai, its 512×512 icon was stored as the logo, and the funding watch was moved to surgehq.ai.

## 24. Backfill of the remaining companies (30 Dec 2026, 18:03 IST)

- **Asked:** use OpenRouter and treg to backfill signals and postings for the rest of the companies.
- **Correction:** the 29 Dec treg calls came from the old local copy (port 8787, running since 22 Dec), not the Worker. The Worker still reported "TREG_TOKEN is not set" at 18:07 UTC on 29 Dec. Row 43 is marked as corrected.
- **LinkedIn jobs pulled through treg and loaded:**

  | Company | Jobs | treg cost |
  |---|---|---|
  | Scale AI | 163 | $0.175 |
  | AfterQuery | 29 | $0.034 |
  | micro1 | 28 | $0.033 |
  | Labelbox | 13 | $0.017 |
  | Toloka | 7 | $0.011 |
  | Invisible | 5 | $0.009 |

  245 postings, waiting to be read; $0.28 in all. Surge has no LinkedIn jobs. treg balance: $0.299.
- **Public boards** (266 jobs, mostly staff roles) left paused for the user to decide on (about $0.50–1 to read them all).
- **Signals:** 30 paused watches switched on and made due (about 8 checked an hour on the Worker). Grok news runs now; the treg watches need `TREG_TOKEN` on the Worker.
- **To read the 245 postings:** on the Postings page (or each company page), untick "Tutor and trainer roles only", click "Select the n not read", then press "Read selected". About $0.50 on OpenRouter. The hourly run alone reads only 10 an hour.
- **Open:**
  - Turing's duplicate LinkedIn source (`src-d868a878`).
  - The old local copy on port 8787 is still spending treg credit hourly.
  - Re-add `TREG_TOKEN` on the Worker.

## 25. Surge AI's workforce page (30 Dec 2026, 18:15 IST)

- **Given by the user:** `https://surgehq.ai/workforce`, where Surge lists its expert openings.
- **Checked:** public, robots.txt allows it, and the openings and their full descriptions are in the page's HTML. Each opening's page adds its pay ($200–400/hour). 7 remote contractor openings today: lawyer, journalist, VC partner, startup CEO, consultant, investment banker, professor.
- **Built:**
  - a Direct reader for it, with Exa as the alternative and the same posting IDs;
  - board context for the model;
  - openings dated when first seen, since the page shows no dates.
- **Live:** added to Surge as a source, due now, so the hourly run picks it up. 93 of 93 tests pass, and it was pushed (`5125be4`).

## 26. Apify removed (02 Jan 2027, 10:49 IST)

- **Reported by the user:** "APIFY_TOKEN is not set on the Worker" on a LinkedIn source; Apify won't be used.
- **Cause:** Mercor's LinkedIn source (created as "auto") fell back to Apify because the Worker still has no `TREG_TOKEN`.
- **Fixed:**
  - every LinkedIn source is read through treg;
  - the Apify code, setting, status and docs are removed;
  - Mercor's live source was switched to treg, with its error cleared.
- 92 of 92 tests pass, and it was pushed (`2d7b990`). LinkedIn sources need `TREG_TOKEN` on the Worker to work.
- **13:33 IST:** the user added `TREG_TOKEN` to the Worker. Mercor's "no new postings" came from stale data (backfilled 22 Dec, not re-checked since). Added **Refresh now** to the snapshot (re-reads the company's job sources, then reads new postings) and a "job sources last checked" line. 93 of 93 tests pass, and it was pushed.

## 27. News dates from the source (02 Jan 2027, 13:44 IST)

- **Reported by the user:** a Scale AI blog post from 23 July 2026 was shown with today's date. Dates should come from the source.
- **Cause:** Grok dated it 1 Jan 2027. The page's article date says 23 July; its other timestamp is when the page was served.
- **Fixed:**
  - Dates are read from the source: the article date in the page's structured data or date tags, or the X post ID. Grok's date is a labelled fallback.
  - Items the source dates before the window are dropped.
- **Stored items corrected:** 10 of 21 were mis-dated older posts (7 Scale AI, 3 Surge) and were removed. 7 are now confirmed; 4 are labelled "date not confirmed".
- 95 of 95 tests pass, and it was pushed (`3809c16`).

## 28. Signals: actions, not media talk (02 Jan 2027, 15:28 IST)

- **Reported by the user:** Scale AI's recent signal was media coverage of what its founder said at an event. Signals should be what the company does or publishes: benchmarks, collaborations, partnerships, events, new business-unit expansion, senior leadership or domain hiring, investments.
- **Fixed (both the treg news sorting and Grok):**
  - only the company's own actions are kept; media talk, profiles, gossip, speculation and commentary are dropped;
  - new types: Partnerships & customers, Expansion & restructuring, Leadership & hiring;
  - one item per event, using event keys.
- **Also fixed:** forms no longer lose typed input when the page redraws during a refresh.
- **Stored items:** 5 media-talk items and 8 repeats removed, 8 retyped. News items: 20 → 7. 98 of 98 tests pass, and it was pushed (`2f8d30b`).

## 29. Grok: all of X, system prompts for both apps (02 Jan 2027, 15:47 IST)

- **User:** handles shouldn't be the only source. Grok is the source of truth for anything major, whether the company's account, a new joiner, someone leaving, or a partner pushed it. The system prompt should say so, aligned with what each app needs.
- **HE Pulse:**
  - X search is never limited to handles (handles are now hints only);
  - posts by people joining or leaving and by partners are asked for and accepted;
  - new system prompt: the live source of truth on **competitors' moves**.
- **Lead-IQ:** new system prompt: the live source of truth on **prospect and customer accounts**, for sales signals (data needs, data hiring, vendors used, launches, deals, joins and departures; no funding). Its X search was already open. 42 of 42 Lead-IQ tests pass. Its commit and push were blocked and are pending the user's approval.
- The earlier "save X handles to cut cost" suggestion is withdrawn. 99 of 99 HE Pulse tests pass.

## 30. Lead-IQ side work (02 Jan 2027, 20:49 IST)

- **MCP:** asked whether both apps are ready for MCP. Neither is (cookie sign-in, a whole-state API, no tool descriptions or spending caps). Tools for each were proposed (reads free; cost-bearing actions capped), with HE Pulse suggested first. Not built.
- **Lead-IQ Add account flow** (logged in Lead-IQ's spec, row 72; pushed as `114aba0`): a dialog asking for company name and LinkedIn company page (required) and website (optional), on Accounts (+ Add account) and in the import preview (New account…). Company-page check, tidied links, duplicate name or page refused. 44 of 44 Lead-IQ tests pass.
- **Also pushed to Lead-IQ earlier today** (`961f3b7`): its Grok system prompt. That push also deployed another session's unpushed commit `7073c07` (server-side qualification with treg profiles, and Grok account activity).
- **21:21 IST:** Lead-IQ's Find people on LinkedIn moved from Apify (free plan's 10 runs used up) to treg's `harvestapi.linkedin.profile.search`: $0.004 per page of about 10 people, results returned in one request. Logged in Lead-IQ's spec, row 73; pushed as `a3df97a`. 48 of 48 Lead-IQ tests pass.

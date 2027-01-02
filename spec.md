# HE Pulse spec

Started 21 December 2026. HE Pulse tracks competitors' hiring of AI data trainers and tutors. You give it a job-board link for a competitor. It reads every posting, breaks each one down by domain, skills, experience, education, location and specific requirements, lists the postings newest first, and reads the board again every 7 days. It's built like Lead-IQ's Monitor, and Lead-IQ's Accounts become Competitors.

Folder: `/Users/abishai/he-pulse/`. **Milestones: section 10.** Repo: `https://github.com/abishai-he/he-pulse` (public). Not deployed yet.

## Change log

Times are India Standard Time (IST).

| # | Date and time | Change | Section | Files changed |
|---|---|---|---|---|
| 1 | 21 Dec 2026, 21:58 IST | Folder `he-pulse` created; app requested: competitor job boards → domain-wise breakdown of trainer and tutor postings, newest first, refreshed every 7 days, sources added and removed per competitor. | 1 | — |
| 2 | 21 Dec 2026, 22:08 IST | First build: Worker, D1 storage, job-board readers (SpaceX careers, Greenhouse, Ashby, Lever), posting analysis on OpenRouter, hourly schedule with a 7-day refresh per source, and the page (Competitors, competitor page, Postings, Sources). Seeded with SpaceXSI's tutors page, the only source for now (user: "keep it only for tutors page now"). 25 tests pass with live board data and a mocked model. | 2–8 | All (new) |
| 3 | 21 Dec 2026, 22:29 IST | "Add competitor" moved to the left panel as a "+ Add competitor" button under the competitor list; it opens a small form (name, optional website). Removed from the Competitors page. Also: a local server (`test/local.py`, http://localhost:8787) to try the app without deploying. | 5 | `public/index.html`, `test/local.py` (new), `.gitignore` |
| 4 | 21 Dec 2026, 22:31 IST | Asked to add `https://work.mercor.com/explore`. Not added: Mercor has no public job-board API for expert roles, its listings come from an internal API (calling it directly was blocked as unauthorized access), and Cloudflare bot protection blocks all automated requests to work.mercor.com and mercor.com, including robots.txt and the sitemap. Options put to the user: paste or upload listings by hand, or a licensed job-data provider. | 2, 8 | Spec only |
| 5 | 21 Dec 2026, 22:37 IST | Mercor added as a monitored source, read from Exa's search index (`EXA_API_KEY`). Adding `work.mercor.com/explore` (with or without `listingId`) runs 16 Exa searches by field, limited to work.mercor.com and to Exa's stored copies (`livecrawl: never`), so Mercor's site is never contacted. Each listing becomes a posting linked as `work.mercor.com/explore?listingId=…&page=1`. Re-read every 7 days like other sources; new listings are added and changed ones re-read. These postings are never marked "No longer listed" (a missing search result doesn't prove removal); "Last seen" shows instead. Undated listings are dated when first seen, and labelled. Not yet run live: needs an Exa key. 31 tests pass. | 2, 3, 8 | `src/boards.js`, `src/worker.js`, `src/db.js`, `public/index.html`, `test/harness.py`, `test/local.py` |
| 6 | 21 Dec 2026, 22:38 IST | Plan: the user deploys HE Pulse on Cloudflare and tests it; the other competitors are backfilled after that. | 8 | Spec only |
| 7 | 21 Dec 2026, 22:41 IST | Decided: the $5 Workers Paid plan (avoids the free plan's 10 ms CPU limit on SpaceX's 3.4 MB job list). The user creates the GitHub repo and makes the first commit. | 6, 8 | Spec only |
| 8 | 22 Dec 2026, 15:25 IST | Repo created: private `https://github.com/abishai-he/he-pulse` (branch `main`), on the `abishai-he` account like Lead-IQ, with the first commit pushed. `.local/`, `.dev.vars` and `test/out/` are left out. | 6, 8 | Repo (new) |
| 9 | 22 Dec 2026, 15:26 IST | Repo made public at the user's request, because Cloudflare couldn't see the private repo. Checked first: no keys or passwords in it. | 6 | Repo settings |
| 10 | 22 Dec 2026, 15:30 IST | First Cloudflare build failed: "binding DB of type d1 must have a valid `database_id`" (the ID was still a placeholder). Fix: the placeholder is removed so Wrangler binds or creates the D1 database `he-pulse` by name on deploy (automatic provisioning). | 6 | `wrangler.jsonc`, `README.md` |
| 11 | 22 Dec 2026, 15:35 IST | Wording: "competitors" replaced by "AI training companies" across the page. Page title "AI training companies"; sidebar link "Companies"; sidebar list "Companies" with "+ Add company"; labels, filters, menus, search and messages say "company". Routes, API and database names are unchanged. Tests now count SpaceXSI's live postings instead of expecting 9: SpaceX added 4 tutor roles on 22 Dec (Irish in Ireland; Icelandic, Irish and Maltese in Canada), so 13 now. | 5, 7 | `public/index.html`, `src/worker.js`, `test/harness.py` |
| 12 | 22 Dec 2026, 15:38 IST | Home chart now shows open tutor and trainer postings **by company** (one column per company, tallest first, each opening that company's page), replacing new postings by week there. Company pages keep the weekly chart. New colours: backgrounds are a white-to-very-light-grey gradient (page, chart panel, cards, tiles); cards, tiles, the chart panel, the stat boxes in company cards and the domain lines have `#2596be` edges; chart columns and domain bars use a `#2596be` gradient. The chart panel is now light instead of blue. | 5 | `public/index.html` |
| 13 | 22 Dec 2026, 15:47 IST | LinkedIn job posts as a source, through Apify, chosen by the user for Mercor. Adding a LinkedIn company page (for Mercor `https://www.linkedin.com/company/mercor-ai`) starts HarvestAPI's "Advanced LinkedIn Job Scraper (No Cookies)" (`harvestapi~linkedin-job-search`, `APIFY_TOKEN`): no LinkedIn login or cookies, about $1 per 1,000 jobs, full descriptions included. Broad queries (AI trainer, expert, evaluator) in the US, UK, Canada and India, up to 100 jobs each, filtered to that exact company page (unrelated companies also called Mercor are dropped). The run takes minutes: the page shows "LinkedIn search running" and checks back every 10 s; the hourly schedule also collects it. The first run takes everything listed; weekly runs take only the past week. Postings are never marked "No longer listed". A run's spend is capped from its size (about $1.70 for the first). Not yet run live: needs `APIFY_TOKEN`. 35 tests pass. | 2, 3, 6, 8 | `src/boards.js`, `src/worker.js`, `src/db.js`, `public/index.html`, `test/harness.py`, `test/local.py` |
| 14 | 22 Dec 2026, 16:28 IST | **Signals**, a section separate from job postings: what AI training companies do besides hiring. Each company has watches, checked every 7 days or on demand: news (funding, launches, lab partnerships, events), arXiv papers and benchmarks, funding rounds, the company's LinkedIn posts, key people's LinkedIn and X posts, and website pages (fetched directly and compared with the last copy). News, papers, funding and posts come through treg.to (`TREG_TOKEN`), which was checked and chosen for them. The model only sorts items (about this company or not; which type); each signal shows its own text and link. New Signals page, a Jobs/Signals switch on company pages, and "Latest signals" on the home page. Every company starts with news, papers and funding watches. Not yet run live: needs a treg key. 49 tests pass. | 9 | `src/signals.js` (new), `src/db.js`, `src/worker.js`, `src/analyse.js`, `public/index.html`, `test/harness.py`, `test/local.py` |
| 15 | 22 Dec 2026, 21:04 IST | LinkedIn company pages (Mercor first) read **through treg** when `TREG_TOKEN` is set, as the user asked: HarvestAPI's company lookup once (`harvestapi.linkedin.company.profile`, about $0.001), then the company's whole job list by company id, newest first, 25 a page (`harvestapi.linkedin.search.jobs`, about $0.001 a page, up to 40 pages), and each new job's description once (`harvestapi.linkedin.job.get`, about $0.001). So $1 covers about 1,000 job descriptions. Every check reads the whole list, so jobs LinkedIn stops listing are marked "No longer listed" (the Apify route can't). Apify stays as the route without a treg key, or with `?via=apify` on the link. Shared treg helper in `src/treg.js`. 52 tests pass with treg simulated; not yet run live. | 2, 9 | `src/treg.js` (new), `src/boards.js`, `src/worker.js`, `src/signals.js`, `test/harness.py` |
| 16 | 22 Dec 2026, 21:12 IST | **treg tried live with the user's key (about $0.03 spent).** LinkedIn jobs: a company-id filter alone returns nothing, so each country is searched (company id + location); Mercor has **122 current LinkedIn jobs** (61 US, 22 UK, 22 Canada, 20 India; about 93 remote expert contracts, about 29 staff roles), and descriptions come back in full with pay and requirements. Company lookup costs $0.004 (catalog said $0.001); real charges are read from `x-treg-cost-micro`. Signals live: news (10 real, dated stories), funding (5 rounds), company LinkedIn posts (dates are in `datePublished`, now read) and papers (APEX-Accounting, OWE-Bench) all work. Full Mercor backfill estimate: about $0.13. | 2, 9 | `src/boards.js`, `src/treg.js`, `src/signals.js`, `test/harness.py`, `test/local.py` |
| 17 | 22 Dec 2026, 21:18 IST | Mercor backfill prepared, as the user asked: all **122** current LinkedIn jobs and their full descriptions pulled through treg ($0.128 incl. listing; 120 show pay), saved in `.local/mercor-backfill.json` (not committed). `test/backfill_mercor.py` loads Mercor, its LinkedIn source (`linkedin.com/company/mercor-ai`, read through treg) and the 122 jobs into the Cloudflare D1 database through Cloudflare's API (`CF_ACCOUNT_ID`, `CF_API_TOKEN`, optional `D1_DATABASE_ID` in `.dev.vars`), creating the tables if the database is new; safe to re-run. Jobs go in waiting to be read, so the live app reads them with its model key and doesn't fetch them from treg again (checked locally). Checked on an empty SQLite database and on the local app's. Waiting for the database details to run it live. Total treg spend so far about $0.17. | 2, 6 | `test/backfill_mercor.py` (new) |
| 18 | 22 Dec 2026, 21:56 IST | The user gave the Cloudflare D1 database ID (`d289f8c2-53bc-4694-8db8-3d523071a7e3`); it is now pinned in `wrangler.jsonc` as `DB`, replacing the name-only binding (row 10). treg balance checked: $0.84 left of $1 ($0.16 used, 153 calls). | 6 | `wrangler.jsonc`, `README.md` |
| 19 | 22 Dec 2026, 21:58 IST | The user chose a different D1 database for HE Pulse: `32ec64e7-dcc0-4e30-97fc-17982c12d6c3` replaces `d289f8c2-…` (row 18) as `DB` in `wrangler.jsonc`. | 6 | `wrangler.jsonc`, `README.md` |
| 20 | 22 Dec 2026, 22:12 IST | **Mercor backfilled into the live database** (D1 `he-pulse`, `32ec64e7…`) through Cloudflare's API with an account token limited to D1 (a first `cfk_` API key was refused; replaced with a `cfat_` token): company "Mercor", source `linkedin.com/company/mercor-ai` (read through treg), and 122 jobs with full descriptions, all waiting to be read. The live database also holds SpaceXSI's 13 postings, all still waiting to be read, so `OPENROUTER_API_KEY` looks unset on the Worker. | 6, 8 | Live database (no code change) |
| 21 | 22 Dec 2026, 22:19 IST | **Company logos** fetched automatically from each company's website (`src/logo.js`): the icons its home page declares (apple-touch-icon and icon links, by size), then `/apple-touch-icon.png` and `/favicon.ico`, plus Google's public favicon service (which also covers sites that refuse automated requests, such as mercor.com); the largest image wins, ties going to the site's own. Stored with the company as a small data URL (new `logo`, `logo_checked_at` columns, added automatically to existing databases). Fetched when a company is added; companies without one get it on the next page load (tried once); `POST /api/competitors/:id/logo` fetches again. Tiles show the stored logo, otherwise the first letter. Checked live: SpaceX's white X on black (its own icon) and Mercor's purple M (Google's 128 px). Also: the sidebar now says "treg connected (LinkedIn, Signals)" instead of a stale Apify warning. 56 tests pass. | 5, 6 | `src/logo.js` (new), `src/worker.js`, `src/db.js`, `public/index.html`, `test/harness.py` |
| 22 | 22 Dec 2026, 22:23 IST | Logos have no backgrounds (user's request): logo tiles have no fill or border, and a logo whose four corners are one solid colour has that colour made transparent in the page (canvas, once per page load). The fade follows each pixel's distance from the background, scaled to the logo's contrast; a light mark, or any mark on a dark square, is drawn in the page's ink so it stays visible; a cut-out mark keeps its shape. SpaceX's white X on black now shows as a dark X; Mercor's M is unchanged. | 5 | `public/index.html` |
| 23 | 22 Dec 2026, 22:25 IST | **SpaceXSI postings backfilled in the live database** from SpaceX's public Greenhouse boards (no treg, as asked): all 13 had no description or breakdown, because the Worker has no model key. Greenhouse now lists 9 tutor postings (Irish and Maltese: US, UK, Canada, Australia; Irish also Ireland); the 4 Icelandic roles were taken down and are marked "No longer listed". The 9 got their full descriptions and breakdowns, read with exact rules from their shared template (language and CEFR levels, country, 6-month temporary contract, schedule, hours, no visa sponsorship, required and preferred skills, specifics), recorded as "rules on SpaceX's posting text (backfill)". New script `test/backfill_spacex.py` (re-runnable; `--d1` or `--sqlite`). | 2, 4 | `test/backfill_spacex.py` (new); live database |
| 24 | 26 Dec 2026, 16:07 IST | **Two milestones set by the user.** Milestone 1: coverage of many more AI data companies (the user will share the names). Milestone 2: granular, up-to-date intel on what is going on at each company, from social media first: a "what's new" summary of recent posts and news, like Grok's summaries of recent X activity. See section 10. Milestone 2's summary is the first place HE Pulse writes text of its own, so every line must cite its sources. | 10 | Spec only |
| 25 | 26 Dec 2026, 16:16 IST | **Milestone 1 started: 8 AI data companies added to the live app** (Scale AI, Turing, Toloka, AfterQuery, Handshake, Labelbox, Invisible Technologies, micro1), with websites and their public job boards (7 of 8; micro1 has none). As the user asked, nothing is read yet: the boards and the default signal watches (news, papers, funding) are **paused**; logos load on the next page view. LinkedIn pages found for each but not added as sources yet. See section 11. | 10, 11 | `test/add_companies.py` (new); live database |
| 26 | 26 Dec 2026, 16:40 IST | **Dark mode toggle**, as the user asked: a moon or sun button in the top bar, next to search, switches between light and dark. The choice is kept in the browser (`localStorage` `hep-theme`). Without a saved choice, the page follows the device's light or dark setting. It's applied before the page draws, so there's no white flash. The dark theme keeps the layout and the `#2596be` edges, with dark navy backgrounds and lighter text and chips. Logos sit on a small white tile so dark logos stay visible. The test harness now reads the app's script from `<body>`, and a toggle test was added (57 of 57 pass). | 5 | `public/index.html`, `test/harness.py` |
| 27 | 26 Dec 2026, 16:47 IST | Dark theme made much darker, as the user asked ("black or much darker navy"). The page background is near-black (`#030407`), the sidebar and top bar `#05070b`, and cards, inputs, chips and menus a step lighter (around `#0a0d14` to `#0c1018`), so they still stand out. 57 of 57 tests pass. | 5 | `public/index.html` |
| 28 | 26 Dec 2026, 16:50 IST | Card and panel borders changed from the light blue `#2596be` to the indigo-leaning blue `#1766d2` in both light and dark mode, as the user asked. This covers the `--edge` colour, the hero's dividers and the posting line borders. Chart bars keep the light blue gradient. 57 of 57 tests pass. | 5 | `public/index.html` |
| 29 | 26 Dec 2026, 16:53 IST | Dark-mode borders made subtler, as the user asked: cards, panels, dividers, the tab line and posting lines use a dim navy (`#1a2f52`) instead of `#1766d2`. The selected tab's underline keeps `#1766d2`. Light mode is unchanged. 57 of 57 tests pass. | 5 | `public/index.html` |
| 30 | 26 Dec 2026, 16:55 IST | Dark-mode borders changed again, as the user asked: they now use the same blue as the selected sidebar item's outline, sky blue at half opacity (`#6bb3ff80`). This replaces row 29's dim navy. The selected tab's underline is solid `#6bb3ff`. Light mode is unchanged (`#1766d2`). 57 of 57 tests pass. | 5 | `public/index.html` |
| 31 | 26 Dec 2026, 17:14 IST | **Source type and read-method toggles, and Handshake AI.** The user added `https://joinhandshake.com/ai/opportunities` on the platform and it couldn't be read, so they asked for a toggle. The add-source form, on the Sources page and on company pages, now has **Public job board / LinkedIn company**. LinkedIn companies are read through treg: new LinkedIn sources are set to treg, with no fallback to Apify. Public boards have a second toggle, **Direct / Exa search**. Direct reads the board's own public page or API. Exa search reads any public board from Exa's index, using 16 searches by field, limited to the board's site and to its posting links. The Sources table has a **Read through** column: 'treg' for LinkedIn, and a Direct / Exa switch for boards. A method the link can't use is greyed out (SpaceX's filters can't be applied by search; Mercor can't be read directly). Postings keep the same ID under both methods (the job's own ID from its link), so switching updates postings instead of copying them. Links of the wrong type, Direct on Mercor, and Exa on a filtered SpaceX link are refused with a reason. A link given without a method still has to be readable directly (Mercor excepted), so nothing silently becomes a paid search. **Handshake checked first: no blocker like Mercor's.** Its robots.txt allows general crawlers. The opportunities page lists every opportunity in its own HTML (Framer CMS items: title, pay, degrees, domain, created date, Handshake job ID, detail-page link), and each detail page is public. The new Direct reader parsed 213 opportunities live (259 cards, some repeated across screen-size layouts). It fetched every description page, keeping pay, degrees, remote and part-time, overview, details and qualifications, and dropping the menu, footer and sign-up steps. One page answered a passing 502, so board requests now retry once on 502, 503 and 504. The Sources table merges Last checked and Next check into 'Checked', and its buttons wrap, so the new column fits. 66 of 66 tests pass. Live: Direct needs no key; Exa search needs `EXA_API_KEY` on the Worker. | 5, 2 | `src/boards.js`, `src/worker.js`, `public/index.html`, `test/harness.py`, `README.md` |
| 32 | 26 Dec 2026, 17:22 IST | **Descriptions are fetched even without a model key.** On the platform, the Handshake postings were listed, but opening one said "Not fetched yet: it is fetched when the posting is read". Fetching and reading were one step, and reading needs `OPENROUTER_API_KEY`, which the live Worker lacks. Now, without the key, `/api/analyse` and the hourly schedule fetch and save the descriptions of waiting postings, 10 at a time, and the postings stay waiting to be read. Once the key is set, the next Refresh now (or hourly run) reads them. The page fetches after adding or refreshing a source whether or not there's a key: its button shows "Fetching n/N", and it says "descriptions fetched" when there's no key. 68 of 68 tests pass. | 4, 6 | `src/worker.js`, `public/index.html`, `test/harness.py` |
| 33 | 26 Dec 2026, 17:59 IST | **Bulk read, and Handshake descriptions cleaned.** Every postings list (Postings page and company pages) has a checkbox on each posting, a 'Select all n shown' box (part-filled when only some are ticked), 'Select the n not read', 'Read selected (n)' and 'Clear'. Read selected fetches the chosen postings again and reads them with the model, 10 per request, with progress on the button. A posting whose description is unchanged keeps its breakdown (no model call). Without `OPENROUTER_API_KEY`, the button says 'Fetch selected' and only fetches. API: `POST /api/analyse` with `job_ids` (1–10). Handshake descriptions: the user still saw sign-in and log-in text. The cleanup no longer depends on finding the 'Apply now' marker. It cuts at 'The application process' or 'The career network', and drops Handshake's menu, sign-in, sign-up, apply and footer lines wherever they appear, including in Exa's copies of Handshake pages. Already-fetched descriptions are replaced, without that text, the next time they're read (a refresh, or Read selected). 72 of 72 tests pass. | 4, 5 | `src/boards.js`, `src/worker.js`, `public/index.html`, `test/harness.py` |
| 34 | 26 Dec 2026, 18:07 IST | **Reading made faster.** On the platform, a bulk read of Handshake's 213 postings sat at 0 at first, then moved slowly (30/213): each request read 10 postings one after another, each a page fetch plus a model reply. Now each request reads **5 postings at once** and starts no new one after 25 seconds (the rest stay waiting and are sent again). Model calls ask `gpt-oss-120b` for **low reasoning effort**, which is faster and plenty for filling in fields, and each call fails after 75 seconds instead of hanging. The page sends 5 postings per request, so the counter moves steadily, and it gives up on a request after 150 seconds with a clear message (finished postings are saved). 74 of 74 tests pass. | 4, 6 | `src/analyse.js`, `src/worker.js`, `public/index.html`, `test/harness.py` |
| 35 | 26 Dec 2026, 18:13 IST | **Confirmed by the user: reading works on the platform.** `OPENROUTER_API_KEY` was added to the live Worker as a plain variable (not a secret). That works the same way: the key isn't sent to the browser, isn't in the repo, and sits behind the password. `keep_vars: true` keeps it across deploys. Advised: re-add it, and `TREG_TOKEN` and `EXA_API_KEY` if they're plain, as secrets, so they're hidden in the Cloudflare dashboard. Handshake's 213 postings are read through the bulk read. | 6, 11 | Spec only |
| 36 | 26 Dec 2026, 20:09 IST | **Role kinds made clear.** The user found postings that are data collection or research for clients labelled "Not a data role". That label (from the first build) separates the companies' own staff jobs from expert and contributor work, and drives "Tutor and trainer roles only" and the home counts. But the prompt listed the role kinds without saying what they mean, so the model went by job titles. Now the prompt defines every kind, adds **Data collection or research contributor** (counted as a data role), and keeps **Not a data role** for the company's own corporate jobs (sales, marketing, finance, legal, HR, engineers on its own product). It says that any paid expert, fellow, contractor or project opportunity is never "Not a data role", whatever its title, and that when unsure the model should pick a data kind. Postings from boards that list only contributor work (Handshake AI opportunities, Mercor's expert listings) are read with that context. The reading rules are versioned (`rules_v` 2): a breakdown made under older rules is redone when its posting is read again, even if the description is unchanged. The bulk bar has **Select the n marked not a data role**, to re-read those postings. 77 of 77 tests pass. | 4, 5 | `src/analyse.js`, `src/worker.js`, `public/index.html`, `test/harness.py` |
| 37 | 27 Dec 2026, 18:01 IST | **Turing's LinkedIn jobs backfilled and added**, as the user asked. New `test/backfill_linkedin.py`, for any company already in the app, works in three steps: `--count` (company ID and page 1 per country), `--pull` (every job and its description through treg, saved to `.local/<slug>-backfill.json`, not committed), and `--d1` (loads them into the live database). Turing (`linkedin.com/company/turingcom`, company ID 18846814): LinkedIn listed 158 jobs (131 US, 13 India, 12 Canada, 2 UK), which came to **114 unique jobs**, all remote expert roles (finance and trading, equity research, software, backend, full stack, some at $300/hr). All 114 descriptions were pulled for **$0.131** in treg ($0.008 count, $0.123 pull, 128 calls). Loaded as source `src-turing-linkedin` ('LinkedIn jobs · turingcom', read through treg, next check in 7 days), with 114 postings waiting to be read. The live app reads them with its model key (Read selected or Refresh now) without fetching from treg again. Turing's Greenhouse board stays paused. | 11 | `test/backfill_linkedin.py` (new); live database |
| 38 | 28 Dec 2026, 12:40 IST | **Live recent news through xAI Grok**, as the user chose. The user preferred Grok's live web and X search to Exa's index, which can lag behind the newest pages, for an accurate recent summary. Pricing checked on xAI's official page (docs.grok.com/developers/pricing): the user's "about 2,000 chats for $5" holds only for plain chats. Searching is billed on top: web search $5 per 1,000 calls, X search $5 per 1,000 posts returned, and the pages read count as tokens (`grok-4.3`: $1.25 in / $2.50 out per 1M). Estimate: about $0.03–0.06 a company on web only, about $0.10–0.20 with X, so about 25–50 checks per $5 with X. Built: a new signal watch, **Recent news (Grok, live)** (`grok_news`). The target is the company name, optionally with X handles to limit the X search (e.g. `Mercor @mercor_ai`). It makes one Responses API request (`api.grok.com/v1/responses`, `grok-4.3`, tools `web_search` and `x_search` with `from_date`/`to_date` for the last 7 days, `max_turns` 3). Grok returns up to 10 dated, typed items, each with a summary and its source link. An item is kept only if its link is among the pages Grok actually cited (twitter.com and x.com links are treated as the same) and it's from the last 8 days. The cost of each check is worked out from the usage Grok reports and shown in the toast. Every company gets the watch by default; existing companies got it once, switched on where their other watches are on (SpaceXSI, Mercor) and paused for companies not being read yet. It runs weekly with the other signals, or on Check now. Without `XAI_API_KEY`, it says so and nothing is spent. Not yet checked against the live API: that `grok-4.3` takes these tools, and the exact usage field names (both the Responses-style and chat-style names are read). The first live check will confirm. 82 of 82 tests pass. | 9, 10 | `src/signals.js`, `src/db.js`, `src/worker.js`, `public/index.html`, `test/harness.py`, `README.md` |
| 39 | 28 Dec 2026, 13:06 IST | **Snapshot at the top of each company page** (the user chose it over a chat section as more efficient). It shows only what's already collected, so there's no model call and nothing is spent to view it. **Hiring:** new tutor postings in the last 7 days and the open total, the top domains, the most specific asks with counts (falling back to all open postings when nothing is new), and the highest pay listed, which opens that posting. **Recent news:** the latest 5 cited items from the live news watch (Grok), newest first, with date, type and source site, plus when it was last checked, what that check cost (each watch now saves `last_cost`), and Check now or Resume. With no Grok items, it shows the last 14 days from the other watches, labelled as such. **Not covered:** no job sources, job sources paused, LinkedIn jobs not watched, live news paused, missing, failing or without a key, and postings waiting to be read. A chat section (the model querying the database, and Grok searches on request) was weighed and left for later: it's a bigger build, and each question that triggers an X search costs $0.05–0.20. 85 of 85 tests pass. | 5, 9 | `public/index.html`, `src/signals.js`, `src/db.js`, `test/harness.py` |
| 40 | 28 Dec 2026, 13:20 IST | **Signals stored with timestamps, and every check logged**, as the user asked once live news worked. Checked first in the live database: signals were already saved in `signals` with the item's published date (`published_at`) and the time HE Pulse found it (`found_at`). Mercor's first live Grok check (28 Dec, 07:45 UTC, $0.1599) had saved 2 dated items. But each watch kept only its latest check time and cost, overwritten every time. Added: a **`signal_checks`** table with one row per check (time `checked_at`, watch, company, found, new, dropped, cost, Grok's usage counts, error, and Grok's raw answer, up to 20,000 characters). Failed checks are logged too. `signals` gains `check_id` (the check that first found the item) and `last_seen_at` (updated each time a check finds it again, without making a copy). The Signals tab has a **Check history** table (time, watch, found, new, dropped, cost with web searches and X posts, Grok's answer on request via `GET /api/checks/<id>`) and a spend total, overall and for the last 30 days. Signal rows show when each item was found. Mercor's 07:45 UTC check was added to the log from its watch's record (no raw answer kept from it), and its 2 signals were linked to it. 88 of 88 tests pass. | 9 | `src/db.js`, `src/signals.js`, `src/worker.js`, `public/index.html`, `test/harness.py`; live database |
| 41 | 28 Dec 2026, 15:40 IST | **Live news: first-hand, account-level sources only.** Turing's Grok check (28 Dec, 10:03 UTC, $0.0879) kept one item, a claim about Turing's Project Lazarus terms, that cited a third-party comparison guide (`aidata.broker/guides/company-data-buyer-programs-compared`) instead of Turing's own page, its X account or news coverage. The user wants what happened at the account, not guides or third-party blogs. **Prompt:** Grok is asked only for what the company itself did or announced. It searches X first for the company's official and leaders' accounts, then the company's own site and news coverage. Allowed sources, in order: the company's own site, blog or newsroom; posts by its official X account or its leaders; established news outlets reporting a specific, dated event. It must never use guides, comparisons, best/top lists, directories, reviews, explainers, aggregators, SEO, affiliate or marketing blogs, job boards, or pages covering several companies. A fact found only there must be cited to the company's own page or left out. Each item states its `source_kind`. **Code-side checks:** an item is kept only if it's on the company's own domain (any subdomain), an X post (a /status/ link), or a page Grok calls a news outlet whose link and title don't look like a guide, comparison, list, review or directory. Items with no date are dropped too. Each check records why items were dropped (uncited, too old, not first-hand), shown in Check history. The snapshot shows each item's source kind (Company site, Company on X, Leader on X, News). The guide item was deleted from the live database, with a note on its check. 90 of 90 tests pass. | 9 | `src/signals.js`, `public/index.html`, `test/harness.py`; live database |
| 42 | 28 Dec 2026, 23:22 IST | Dropdown arrows fixed, as the user asked: the browser's own arrow sat against the border or out of line. Every dropdown now draws its own chevron, vertically centred and 13px in from the right edge, with 38px of padding so the text never runs under it. It's grey in light mode and lighter grey in dark mode. 90 of 90 tests pass. | 5 | `public/index.html` |
| 43 | 30 Dec 2026, 16:03 IST | **`TREG_TOKEN` for the live Worker:** step-by-step instructions given (Settings → Variables and Secrets, as a secret, copied from `.dev.vars` without showing it). *Corrected on 30 Dec 2026 (row 45): the treg calls on 29 Dec at 16:05 UTC were the old local copy's hourly checks, not the Worker's, and the Worker still answered "TREG_TOKEN is not set" at 18:07 UTC that day.* **treg balance checked on 30 Dec:** $0.668 left of the $1 sign-up credit ($0.332 spent in 299 calls; the paired entries in treg's log are a hold and its settlement for one call, not double charges). treg's balance is read from `GET https://treg.to/orgs/208234/balance` with the treg key. Estimate: HE Pulse's current weekly treg use (LinkedIn checks for Mercor and Turing, news, papers and funding for SpaceXSI and Mercor) is about $0.05–0.10 a week, so about 7–12 weeks, or less if more companies' watches are resumed. | 6, 9 | Spec only (Worker setting by the user) |
| 44 | 30 Dec 2026, 16:32 IST | **Surge's logo added**, as the user asked. Surge (added by the user on 30 Dec, 11:00 UTC, as `surge.ai`) had no logo: `surge.ai` serves an empty placeholder page with no icons, `/apple-touch-icon.png` and `/favicon.ico` answer 404, and Google's favicon service has none. Surge's real site is **surgehq.ai**, which declares icons up to 512×512. In the live database, Surge's website was changed to `https://surgehq.ai` and its own 512×512 icon (a white S on black, 37 KB) was stored as its logo, as the app stores logos. Its funding watch was also moved from `surge.ai` to `surgehq.ai` and set to check on the next run. Its news, papers and live news watches still search for "Surge", which is a common word. | 11 | Live database |
| 45 | 30 Dec 2026, 18:03 IST | **Backfill of the remaining companies (LinkedIn through treg), signals switched on, and a correction.** *Correction to row 43:* the treg calls on 29 Dec at 16:05 UTC were made by the old local copy (`test/local.py`, process 5143, running on this Mac since 22 Dec with the treg key from `.dev.vars`), whose hourly run refreshed Mercor's LinkedIn jobs and news into `.local/he-pulse.db`. The live Worker answered "TREG_TOKEN is not set on the Worker" at 18:07 UTC that day, so the key doesn't appear to be on the Worker yet. **LinkedIn job counts** (`test/backfill_linkedin.py --count`, about $0.008 each): Scale AI 141 listed, AfterQuery 30, micro1 31, Labelbox 14, Toloka 9, Invisible 5. Surge AI (`surge-ai`, and `surgehq` = Surge Inc.) lists none. A shell slip first ran 6 lookups for a company called "--count" ($0.024 wasted, junk file removed). **Pulled and loaded into the live database** (each as "LinkedIn jobs · <slug>", read through treg, next check in 7 days): Scale AI 163 (164 found, one without a description, $0.175), AfterQuery 29 ($0.034), micro1 28 ($0.033), Labelbox 13 ($0.017), Toloka 7 ($0.011), Invisible 5 ($0.009). Total **245 postings, waiting to be read**, $0.28. treg balance now **$0.299**. **Public boards left paused** (to be decided): Scale AI 151, Turing 31, AfterQuery 39, Invisible 20, Labelbox 14, Toloka 11 jobs, mostly staff roles (only Toloka's has several freelance expert roles). Reading them all would cost roughly $0.50–1 on OpenRouter. **Signals:** the 30 paused watches (news, papers, funding, live news) of Scale AI, Turing, Toloka, AfterQuery, Handshake, Labelbox, Invisible and micro1 were switched on and made due; the hourly run checks about 8 an hour on the Worker. Live news (Grok) runs now; the treg watches fail harmlessly until `TREG_TOKEN` is on the Worker. **Found:** Turing has a duplicate LinkedIn source, `src-d868a878` (`…/turingcom/jobs/`, added through the page on 26 Dec, 0 jobs). It would double Turing's weekly treg check. | 11, 6 | Live database; `.local/*-backfill.json` (not committed) |
| 46 | 30 Dec 2026, 18:15 IST | **Surge AI's workforce page added as a source** (`https://surgehq.ai/workforce`, given by the user). Checked first: no blocker (robots.txt allows crawlers; a public Webflow page). Its "Current openings" list carries each opening's title, subtitle, contract type (Contractor), location (Remote) and full description (`data-job` fields: the-role, looking-for, might-do). Each opening's own page (`/workforce/<slug>`) adds its pay line, e.g. "$200–400 / hour, contractor". 7 openings today: Constitutional Lawyer (Supreme Court, DOJ or top-firm partner), Journalist (NYT, New Yorker, Atlantic), Venture Capital Partner, Startup CEO, Management Consultant (McKinsey, Bain, BCG), Investment Banker (bulge bracket), University Professor. Built: a Direct reader (`kind: surge`). One read of the workforce page lists every opening with its description. Each new opening's page is fetched for its pay (falling back to the listing's description if that page can't be read). The page shows no dates, so openings are dated when first seen, and labelled so. Exa search also works for it, with the same posting IDs (`surgehq.ai`, `/workforce/`). The model is told every Surge opening is a paid, remote expert contractor role. Added to Surge in the live database as `src-surge-workforce`, due now: the hourly run reads it, then the model reads the openings (or press Refresh now). 93 of 93 tests pass. | 2, 11 | `src/boards.js`, `src/worker.js`, `public/index.html`, `test/harness.py`; live database |
| 47 | 02 Jan 2027, 10:49 IST | **Apify removed; LinkedIn is always read through treg.** The user got "APIFY_TOKEN is not set on the Worker, so LinkedIn job posts can't be read" and said Apify won't be used. Cause: Mercor's LinkedIn source (created 22 Dec as `via: auto`) used treg only when the Worker had `TREG_TOKEN`, and otherwise fell back to Apify; the Worker has no treg key yet, so it fell back (last check 31 Dec, 17:07 UTC). Changed: every LinkedIn source is read through treg, whatever it was created with (`auto`, or an old `?via=apify` link). The Apify code (runs, polling, collecting), its setting, the sidebar's Apify status, the "LinkedIn search running" state and the README line are removed. In the live database, Mercor's source was switched to `via: treg`, its error cleared, and any leftover run entries deleted. Until `TREG_TOKEN` is on the Worker, LinkedIn sources show "TREG_TOKEN is not set on the Worker" instead. In the tests, the Apify flow test was replaced with treg-only checks, and a stale message that let the treg LinkedIn test run ahead was cleared. 92 of 92 tests pass. | 2, 6 | `src/boards.js`, `src/worker.js`, `public/index.html`, `README.md`, `test/harness.py`; live database |
| 48 | 02 Jan 2027, 13:33 IST | **Refresh now on the snapshot.** The user added `TREG_TOKEN` to the Worker (after the last failed checks, 1 Jan 21:07–23:07 UTC). The snapshot said Mercor had no new postings, which was right for stale data: Mercor's 122 LinkedIn jobs are from the 22 Dec backfill (newest posted 21 Dec) and hadn't been re-checked. Its next scheduled check was 2 Jan 17:07 UTC. Added: a **Refresh now** button beside "Hiring" in each company's snapshot. It re-reads all of the company's job sources that aren't paused, one after another, then reads any new postings (fetches them without a model key), and reports postings listed, new, read and any source that couldn't be read. Under the hiring figures, the snapshot now says when the job sources were last checked. 93 of 93 tests pass. | 5 | `public/index.html`, `test/harness.py` |
| 49 | 02 Jan 2027, 13:44 IST | **Live news dates taken from the source.** The user found Scale AI's blog post `labs.scale.com/blog/terminal-bench-harder-tasks-for-better-agents` (published 23 July 2026) shown with today's date. Cause: Grok dated it 1 Jan 2027, which fell inside the 7-day window, so it was kept. The page carries two dates: the article's (`"datePublished":"2026-07-23"`) and the page's own timestamp (`2027-01-02T08:09`, when it was served). Now, after Grok answers, every kept item's date comes from the source. X posts: from the post ID (its first bits are the time it was posted). Web pages: the article's `datePublished` in its structured data (Article, BlogPosting, NewsArticle and similar types, never the page's WebPage timestamp), then `article:published_time` and other date tags, then `<time datetime>`. An item the source dates before the window is dropped as too old. If a page can't be read or shows no date, Grok's date is kept and labelled "date not confirmed" (in the snapshot and Signals). A later check that confirms a date corrects the stored one. New column `signals.date_source` (page, x or grok). **Stored items corrected** (21 Grok items, each page read with the same logic): 10 had dates that were too recent and were removed as outside their window (Scale AI 7, all older posts from 5 Oct to 22 Dec 2026 dated 31 Dec–1 Jan by Grok; Surge 3, from 7–21 Dec). Of the 11 left, 7 are confirmed (3 from pages, 4 from X post IDs) and 4 keep Grok's date, labelled. 95 of 95 tests pass. | 9 | `src/signals.js`, `src/db.js`, `public/index.html`, `test/harness.py`; live database |
| 50 | 02 Jan 2027, 15:28 IST | **Signals: the company's own actions, not media talk; one item per event.** The user found a Scale AI signal that was the media covering what its founder said at an event (Newsweek, "What Alexandr Wang Said at Event as Meta AI Chief…"), which came from the treg news search (working since the treg key was added) and was filed as "Key people posts". Stored items also showed the same event reported by several outlets (Scale's layoffs 5 times, Google pausing work with Mercor 3 times). **Rules (news sorting and Grok):** keep only an action the company itself took or published: launches and changes to what it sells; benchmarks, datasets and research it published or co-authored; deals with AI labs, other partnerships, collaborations and customer wins or losses; events it hosted, sponsored or presented at; expansion or restructuring (new business units, markets, offices, pivots, layoffs); senior leadership and domain-expert hires and departures; funding, investments and acquisitions; and posts by its official account or current leaders announcing these. Dropped: media coverage of what founders or executives said (interviews, event remarks, opinions, predictions, apologies), profiles and wealth stories, speculation, rumours, gossip, controversy, op-eds, rankings, passing mentions, regulatory or political commentary, and news about former founders or employees in new roles. **New types:** Partnerships & customers, Expansion & restructuring, Leadership & hiring (alongside Website & launches, Papers & benchmarks, Lab partnerships, Events, Funding, Key people posts, Other). **One item per event:** the model gives each item a short event key (new column `signals.event`); repeats within a check, or of an event already stored for the company in the last 30 days, are skipped. Grok is also asked for one item per action. **Forms keep input across re-renders:** what's typed or chosen in the add-source and add-watch forms is kept when the page redraws (such as a refresh's progress), and the forms clear after a successful add. This also fixes an intermittent test timeout. **Stored items cleaned by hand** (the model only runs on the Worker): 5 removed as media talk or commentary (3 Alexandr Wang stories about his Meta role, a "youngest self-made billionaires" profile of Mercor's CEO, congressional scrutiny); 8 removed as repeats (4 of Scale's layoffs, 2 of Google pausing Mercor, 2 of Mercor's security incidents); 8 retyped to the new types with event keys. News items: 20 → 7. 98 of 98 tests pass. | 9 | `src/signals.js`, `src/db.js`, `public/index.html`, `test/harness.py`; live database |
| 51 | 02 Jan 2027, 15:47 IST | **Grok: all of X, and a system prompt for HE Pulse.** The user: company handles shouldn't be the only source. Grok is the source of truth for whatever major information gets pushed, whether by the company's account, a new joiner, someone leaving, or a partner; a system prompt should say so, aligned with what each app needs. **X search is never limited:** handles typed on a live news watch (e.g. `Mercor @mercor_ai`) used to become `allowed_x_handles`, restricting X search to them. They are now only hints in the prompt, and X is searched in full. The request asks for posts by anyone announcing something major about the company: people saying they joined or left it (senior or domain-expert roles), and partners, customers or labs announcing work with it. Those X posts are accepted as sources and labelled Person on X or Partner on X, alongside Company on X and Leader on X. Leadership & hiring includes people announcing on X or LinkedIn that they joined or left; a partner's post announcing work counts as a partnership. **System prompt (`GROK_SYSTEM`):** Grok is the live source of truth for HE Pulse, Human Edge's competitor-intelligence tool. The companies are competitors (AI training-data vendors and expert marketplaces). It must find every major thing at the competitor wherever it was first pushed (its site and accounts, leaders, people joining or leaving, partners, customers, labs, news), covering what it launched or published, who it works with, won or lost, where it is expanding or cutting, who joined or left, and money raised or spent. It searches the live web and all of X, gives facts only (cited and dated from the source), and leaves out media talk and speculation. The specific request stays in the user message. Lead-IQ got its own system prompt, for prospect and customer accounts and sales signals (logged in Lead-IQ's spec). The earlier suggestion to save companies' X handles to cut Grok cost is withdrawn, since handles no longer narrow the search. 99 of 99 tests pass. | 9 | `src/signals.js`, `public/index.html`, `test/harness.py` |

---

## 1. What it's for

- **Input:** a job-board link per competitor, as in Lead-IQ's Monitor. Each competitor can have several sources, added and removed at any time.
- **For each posting:** the job description is read in full, then broken down into fixed fields (section 4).
- **Order:** postings are listed by the date they were posted, newest first.
- **Refresh:** each source is read again 7 days after its last check.
- **Breakdown:** per competitor and per domain (finance, maths, engineering, languages…), what the postings ask for: skills, experience, education, locations, languages, and the most specific requirements, such as "CUDA specialist in hardware with 12+ years of GPU kernel engineering, based in England".
- **Lean, as in Lead-IQ:** the app shows what the postings say, with a link to each one. It writes no commentary of its own.

## 2. Sources and how boards are read

Only public, documented job-board APIs are used. Rendered pages aren't scraped, and no one's private or internal endpoints are called.

| Link | Read through |
|---|---|
| `spacex.com/careers/jobs?programs=…&disciplines=…` | SpaceX's two public Greenhouse boards, `spacex` (US) and `spacexglobal`. The page's filters map onto the Greenhouse fields "Program" and "Discipline". |
| `boards.greenhouse.io/<b>`, `job-boards.greenhouse.io/<b>`, embed links | Greenhouse Job Board API |
| `jobs.ashbyhq.com/<org>` | Ashby Posting API (descriptions and pay included) |
| `jobs.lever.co/<org>` | Lever Postings API |
| `linkedin.com/company/<slug>` (or its `/jobs` tab) | That company's LinkedIn job posts, through Apify (`harvestapi~linkedin-job-search`, no cookies). Queries AI trainer, expert and evaluator in the United States, United Kingdom, Canada and India (`?q=` and `?locations=` on the link change them), up to 100 jobs each, kept only if posted by that exact company page. First run: everything listed; weekly: the past week. About $1 per 1,000 jobs. Runs take minutes and are collected by the page or the hourly schedule. **Apify's free plan may limit HarvestAPI actors to 10 runs in total** (it did for Lead-IQ's profile search), so Apify Starter ($19 a month) may be needed. |
| `linkedin.com/company/<slug>` with `TREG_TOKEN` set | **Through treg (preferred):** the company's LinkedIn id once, then its whole job list newest first, 25 a page, and each new job's description once; about $0.001 per page and per description, so about $1 per 1,000 jobs. Jobs that drop off the list are marked "No longer listed". |
| `work.mercor.com/explore` (any Mercor link) | Exa's search index: 16 searches by field (software, maths, physics, chemistry, biology, medicine, law, finance, accounting, consulting, languages, writing, data science, hardware, engineering, generalist), up to 25 results each, limited to `work.mercor.com/jobs/` pages and Exa's stored copy. About $0.03 per search with page text, so about $0.50 per weekly refresh. |
| Other LinkedIn pages (profiles, posts) | Refused |
| Anything else | Refused for now with "This job board isn't supported yet" |

- **Filter matching:** a filter value matches when it equals the board's value, or when all its words are in it. So "Tutors" matches "Human Data - Tutors", but not "Human Data - Engineering & Operations".
- **Large boards:** SpaceX's US board has about 3,600 jobs (3.4 MB). It's fetched without descriptions and scanned as text, and only the jobs that could match are parsed. That keeps CPU time low on Workers. The matching jobs' descriptions are then fetched one at a time (about 10 KB each).
- **Why not the expert marketplaces yet:** Mercor's, micro1's, Turing's and Outlier's expert job boards load their listings from their own internal APIs, not from a public job-board API. Mercor's Ashby board lists only its own staff roles, not expert or tutor roles. These are left out until there's an approved way to read them.

### First source: SpaceXSI tutors (21 Dec 2026)

- Link: `https://www.spacex.com/careers/jobs?programs=SpaceXSI&disciplines=Tutors`
- On 21 Dec 2026 it lists **9 postings**: AI Tutor in Icelandic, Irish and Maltese (all "Temporary"), each in the United States (posted 2 Dec 2026), the United Kingdom and Australia (posted 18 Dec 2026, IST). The same 9 show on SpaceX's own page.
- SpaceXSI's other human-data roles, such as Human Data Engineer, have a different discipline ("Human Data - Engineering & Operations"), so they aren't included.
- The competitor and source are added to the database once, when it first starts. Deleting them keeps them deleted.

## 3. Refresh, schedule and changes

- **Hourly Cron Trigger** (`7 * * * *`):
  1. It picks up to 2 watched sources whose next check is due and reads their listings again.
  2. It then reads up to 10 postings waiting to be read.
- **After a check,** the next one is 7 days later. A failed check is retried after 1 day, and the error shows on the source.
- **New posting:** added as "Waiting to be read".
- **Changed posting** (the board's update date moved): its description is fetched again. It goes back to the model only if the text actually changed. SpaceX updates every job's date at once, so this check avoids paying to read unchanged postings again.
- **Posting gone from the board:** kept, marked "No longer listed since <date>", and hidden unless "Show no longer listed" is ticked. If it comes back, it reopens without being read again.
- **Safeguard:** if a board that had postings suddenly returns none, the first time the postings stay open and the source shows "No postings were found this time…". Only a second empty result in a row closes them. This stops an outage, or a change in how a board lists jobs, from closing everything.
- **"Refresh now"** on a source reads its listing at once, then reads the new postings in batches of 10. The button shows progress ("Reading 4/9").
- **Paused sources** aren't checked.

## 4. Reading a posting

- **Model:** `openai/gpt-oss-120b` on OpenRouter, the same open-weight model Lead-IQ uses.
  - JSON mode, temperature 0, routed only to providers that don't collect data.
  - One corrective retry when the reply isn't valid JSON.
  - The key is `OPENROUTER_API_KEY` on the Worker and never reaches the browser.
- **Rule:** extract only what the posting states. Anything not stated stays empty.
- **Fields:**

| Field | Values |
|---|---|
| `role_kind` | AI tutor or trainer; Annotator or labeler; Expert reviewer or rater; Human data operations or engineering; Not a data role |
| `domain` | Languages & Linguistics, Mathematics, Physics, Chemistry, Biology & Life Sciences, Medicine & Healthcare, Finance & Accounting, Law, Business & Economics, Software & Coding, Hardware & GPUs, Engineering, Data Science & ML, Humanities & Social Sciences, Writing & Creative, Audio, Music & Voice, Images, Design & Video, Safety & Red-teaming, Generalist, Other |
| `subdomain` | The specialism, as specific as the posting allows (for example Maltese, GPU kernel engineering) |
| `specifics` | The most distinctive requirements (for example "CEFR C1 Maltese", "12+ years GPU kernels") |
| `skills_required`, `skills_preferred`, `tools`, `certifications` | Short lists |
| `languages` | Language and level as written (for example CEFR C1, Native) |
| `experience` | Minimum and maximum years, area, and the posting's wording |
| `education` | Minimum level (None stated, High school, Associate, Bachelor, Master, PhD, Professional degree), fields, required or preferred |
| `locations` | Country, city, remote |
| `employment` | Type (Temporary, Contract, Freelance, Permanent, Internship), schedule, length, hours |
| `pay` | Only when numbers are stated |
| `visa_sponsorship` | Yes, no or not stated |
| `modality` | Data worked on: Text, Audio & speech, Images, Video, Code, Multimodal |
| `spec_line` | One plain line built from those facts, most specific first |

- **Domain** means the expertise the hire brings. A language tutor is "Languages & Linguistics" even when the data is audio, and GPU or CUDA work is "Hardware & GPUs".
- Every value is checked against its list or type before it's saved. Each posting records the model and the date it was read.
- **Cost:** about 3,000–5,000 tokens per posting, well under $0.001 each. The 9 SpaceXSI postings cost under a cent.

## 5. The page

Lead-IQ's layout (left sidebar, Geist Serif headings, Geist text). Since 22 Dec 2026: white-to-very-light-grey gradient backgrounds and `#2596be` edges on cards and their parts (`#1766d2` since 26 Dec 2026, in both modes).

- **AI training companies** (`#competitors`; sidebar link "Companies"; until 22 Dec 2026 called Competitors):
  - A chart panel of open tutor and trainer postings by company (one column each, tallest first; click to open), plus totals: companies, open tutor postings, domains, countries. *Until 22 Dec 2026 this showed new postings by week.*
  - Competitor cards: open postings, countries, newest posting, top domains, and a ⋯ menu with Delete.
  - A bar chart of open postings by domain across all competitors.
- **Competitor page** (`#c/<id>`):
  - **Snapshot** at the top (since 28 Dec 2026): hiring in the last 7 days, the latest cited news from the live news watch (Grok) with its last check and cost, and what isn't covered.
  - Count tiles and the weekly chart, with open, no longer listed, waiting and failed counts.
  - **Sources:** a table with page, postings, last checked, next check, status, and Refresh now, Retry failed, Pause or Resume, and Remove. There's also a form to add a source.
  - **By domain:** one card per domain, with:
    - each posting's line;
    - specialisms, specific asks, required and preferred skills, languages, experience, education, locations, employment, tools, certifications, pay and data worked on;
    - counts on each (for example "Maltese · CEFR C1+ ×3").
  - **Postings:** newest first, with filters for domain and country, "Tutor and trainer roles only" (on by default) and "Show no longer listed". Clicking a posting opens:
    - every field;
    - the board's own fields;
    - when it was first seen and which model read it;
    - "Open the posting" and "Show the full description".
- **Postings** (`#postings`): every posting from every competitor, with the same filters plus competitor and a text search.
- **Sources** (`#sources`):
  - Choose **Public job board** (read **Direct** or through **Exa search**) or **LinkedIn company** (read through treg), add a link, and choose a company or "New company…". Each source's method shows in the table's **Read through** column, where a board can be switched between Direct and Exa (since 26 Dec 2026).
  - The board is read straight away, then its postings are read.
  - Below the form is a table of every source.
- **Search** in the top bar finds competitors and postings, and opens the posting chosen.
- **Deleting** a competitor removes its sources and postings. Removing a source removes its postings. Both ask for confirmation, with counts.
- **Add competitor:** a "+ Add competitor" button in the left panel, under "Your competitors", opens a small form (name and optional website); the new competitor's page opens next. *Until 21 Dec 2026 this form sat on the Competitors page.*
- **Sidebar footer:** database status, whether a model key is set, and Sign out.
- **Dark mode** (since 26 Dec 2026): a moon or sun button in the top bar switches themes. The choice is remembered in the browser; with no saved choice, the page follows the device setting.

## 6. Platform

- **Cloudflare Worker** serving the page and API (`src/worker.js`).
- **Sign-in:** one shared password, `APP_PASSWORD`, the same as Lead-IQ (`src/auth.js`).
  - A signed cookie lasts 30 days.
  - API calls from other sites are refused.
  - With no password set, nothing is served.
- **D1** (binding `DB`, database `he-pulse`). Tables are created on first use (`src/db.js`):
  - `competitors`;
  - `sources`, with config, status, every-7-days timing, last error and count found;
  - `jobs`, with listing fields, description, content hash, status, read fields, model, first seen, last seen and closed.
- **API**, all behind sign-in:

| Method | Path | Does |
|---|---|---|
| GET | `/api/ping` | Is a model key set; is D1 connected |
| GET | `/api/state` | Competitors, sources and up to 5,000 postings (without descriptions) |
| POST | `/api/competitors` | Add a competitor |
| DELETE | `/api/competitors/:id` | Delete it, with its sources and postings |
| POST | `/api/sources` | Add a source, then read its listing at once |
| POST | `/api/sources/:id/refresh` | Read the listing again |
| PATCH | `/api/sources/:id` | Pause or resume |
| DELETE | `/api/sources/:id` | Remove it and its postings |
| POST | `/api/analyse` | Read up to 10 waiting postings; `retryFailed` re-queues failed ones |
| GET | `/api/jobs/:id` | One posting's full description |

- **Limits:** each request makes at most about 22 outgoing calls (10 descriptions, 10 model calls, 2 board lists), inside the free plan's 50. CPU time on the free plan is 10 ms per request; scanning SpaceX's 3.4 MB list is the heaviest step. If it fails on the free plan, the $5 Workers Paid plan is the fix.

## 7. Tests (21 Dec 2026)

`python3 test/harness.py` runs the real Worker code in headless Chromium. Live data came from Greenhouse and Ashby's public APIs; the model was mocked. **25 of 25 passed:**

- **Link handling:**
  - The SpaceX tutors link maps to both boards with both filters.
  - Greenhouse, embed, Ashby and Lever links are recognised.
  - LinkedIn, unsupported boards and non-links are refused with a reason.
- **Board reading:**
  - "Tutors" matches only SpaceXSI's tutor discipline.
  - HTML becomes plain text.
  - The board scan works with any JSON spacing and with braces inside titles.
- **First run:**
  - The seeded source found the 9 SpaceXSI tutor postings.
  - All 9 were read, and one bad model reply was fixed by the retry.
  - The lists were fetched without descriptions, then 9 descriptions one by one.
- **Display:**
  - Postings appear newest first.
  - The domain breakdown shows languages with levels, locations and employment.
  - A posting opens to its fields and full description.
- **Schedule:**
  - A scheduled run re-reads a due source, marks a removed posting "No longer listed" and sets the next check 7 days later.
  - Unchanged postings weren't sent to the model again.
  - An empty board once keeps postings open; twice in a row closes them. When they come back, they reopen without being read again.
- **Managing sources:**
  - Adding Mercor's Ashby board from the Sources page created the competitor and read its 95 postings.
  - A LinkedIn link is refused on the page.
  - Pause and resume work.
  - Deleting a competitor removes it, its sources and its postings.
  - The Postings page and its "Show no longer listed" filter work.
- **Sign-in:** signed-out calls get 401, the page redirects to sign-in, cross-site calls get 403, and with no password set the app answers 503.
- **No page errors.**

**Not yet tested live:** real model output (needs `OPENROUTER_API_KEY`), and the Worker on Cloudflare itself (CPU limit, Cron).

## 8. Open items

1. **Deploy:**
   - a GitHub repo;
   - a Cloudflare Worker built from it;
   - a D1 database `he-pulse` with its ID in `wrangler.jsonc`;
   - `APP_PASSWORD` and `OPENROUTER_API_KEY` in the dashboard.
2. **Check the model's real output** on the 9 SpaceXSI postings.
3. **Mercor:** add `https://www.linkedin.com/company/mercor-ai` as its source (LinkedIn job posts through Apify, row 13) with `APIFY_TOKEN` set; check the queries and countries catch its expert roles. The Exa route (row 5) stays available.
4. **More competitors:** Mercor, micro1, Turing, Outlier, Alignerr, Handshake AI and others list expert roles on their own marketplaces, not public job-board APIs. Decide on an approved way to read them (for example a provider with permission, or the company's own feed if it offers one).
5. **Repeated roles:** the same role posted in several countries appears once per country, so its domain line repeats. These could be grouped into one line listing the countries.
6. **Signals live:** add `TREG_TOKEN` (a treg.to key; new accounts get $1 of credit), run "Check all now" on a company, and check the real answers: dates, links and text read correctly for each kind. Then add key people (for example Sahil Bhaiwala at Handshake) and website pages.

## 9. Signals (22 Dec 2026)

Separate from job postings. What each AI training company does besides hiring, from the user's list:

- **Job postings** stay in Jobs (sections 2–5).
- **Websites and launches:** new products, catalogues, and changes to how they describe what they sell.
- **Funding:** raises, valuations and reported revenue.
- **Papers and benchmarks:** what they publish, and which benchmarks they build or top.
- **Events:** where they speak and what they present.
- **Partnerships with labs:** lab clients and deals they announce.
- **Posts from key people:** what founders and leaders post on X and LinkedIn (for example Sahil Bhaiwala at Handshake).

### Watches

Each company has watches. Each is checked every 7 days by the hourly schedule (8 per run), or with "Check now" or "Check all now". A failed check is retried after a day, and the error shows on the watch.

| Watch | Target | Read through | Type given |
|---|---|---|---|
| News | Search words (default: company name) | treg `treg.web.search.news` (routed, about $0.001 a call) | Sorted by the model |
| Papers & benchmarks | Search words (default: company name) | treg `crawl4ai.research.search.papers` (arXiv, about $0.00015) | Papers & benchmarks (the model checks it is about the company) |
| Funding rounds | Company domain (default: from its website) | treg `aviato.companies.funding_rounds` (about $0.01) | Funding; title like "Series C · $350M raised · valuation $10B" |
| Company LinkedIn posts | LinkedIn company page | treg `treg.linkedin.company.posts` (about $0.00015) | Sorted by the model |
| Key person · LinkedIn | Profile link, and their name | treg `treg.linkedin.user.posts` (about $0.001) | Key people posts |
| Key person · X | Handle, and their name | treg `treg.x.user.posts` (about $0.0003) | Key people posts |
| Website page | A public page | Fetched directly (no cookies); a site that refuses automated requests shows an error | Website & launches; new lines since the last copy, with a plain title from the model |

- **Defaults:** every company starts with News and Papers (its name) and Funding (its domain), added once. Removing them keeps them removed.
- **treg.to** was checked on 22 Dec 2026. Its catalog has an endpoint for every kind above, priced per call, with one key (`X-Treg-Token`). Calls are capped at $0.05 each (`X-Treg-Route-Max-Cost`). Routed endpoints pick a provider, so their answers come in different shapes. HE Pulse reads them generically: the largest list of objects in the answer, then text, link, date, title and author from common field names. **The real shapes are unconfirmed until a live call.**
- **Sorting:** the model (`gpt-oss-120b`) gets up to 15 items at a time. For each it says whether the item is about this company (dropping same-name companies, such as MERCOR S.A.), which type it is (Website & launches, Funding, Papers & benchmarks, Events, Lab partnerships, Key people posts, Other), and a plain title where the item has none. It writes no commentary.
- **No duplicates:** a signal's key is its link (or, without one, its text), so weekly re-checks don't repeat it. X posts link to their own status page when the post ID is known.
- **Cost:** roughly $0.02–$0.05 per company per weekly check with a few key people, plus the model.

### On the page

- **Signals** in the sidebar: every signal, newest first. Filters for company and type, a text search, and the type as a coloured label. Each signal shows its date (or "found" when the item has none), its own text, author and source, and links to the item.
- **Company pages:** a Jobs | Signals switch under the header. Signals shows:
  - counts;
  - the watch table (what, kind, signals, last and next check, status; Check now, Pause or Resume, Remove);
  - a form to add a watch, with hints for each kind;
  - the company's signals.
- **Home page:** "Latest signals" (6), under the companies.
- **Search** in the top bar finds signals too.
- **Removing** a watch removes its signals; deleting a company removes its watches and signals.

### Data

- **`signal_watches`:** company, kind, target, label, status, last and next check, last error, count found, and the last copy of a website page.
- **`signals`:** company, watch, kind, type, title, text, link, author, published date, and when it was found.

## 10. Milestones (set 26 Dec 2026, 16:07 IST)

### Milestone 1: coverage of more AI data companies

**Goal:** every AI data and expert-network company that matters is in HE Pulse, with its jobs and its signals. The user will share the list of names.

For each company:
1. **Company:** name and website (the logo is fetched automatically).
2. **Jobs source,** the best one available, in this order:
   - a public job board (Greenhouse, Ashby or Lever);
   - its LinkedIn company page, through treg (about $0.01 per check, plus $0.001 per new job);
   - for expert marketplaces without either, Exa's search index.
3. **Signals:** news, papers and funding are added automatically. Add the company's LinkedIn page posts, and its key people's LinkedIn and X accounts.
4. **Backfill:** current jobs and recent signals loaded at once, as for Mercor (`test/backfill_mercor.py`) and SpaceXSI (`test/backfill_spacex.py`).

- **Done when:** every company on the list shows jobs (with breakdowns) and signals in the live app, and its weekly checks run without errors.
- **Cost to watch:** treg at about $0.15 per company's first backfill (most of it job descriptions), then about $0.03 per company per week. The $1 credit ($0.84 left on 22 Dec) covers about 5 backfills, so a top-up (from $10) will be needed.
- **Needs:** `TREG_TOKEN` and `OPENROUTER_API_KEY` on the Worker; the user's list of companies.

### Milestone 2: granular intel from social media, as a recent-news summary

**Goal:** for each company, a short, current picture of what is going on, built mainly from social media: what the company and its founders and leaders post on X and LinkedIn, plus news. Like Grok's summaries of recent X activity. One glance shows what changed this week.

**What it should show**, per company, refreshed at least weekly (daily if wanted):
- **"What's new" summary:** 5–10 bullets covering launches, lab partnerships, funding, hiring pushes, incidents, events and benchmarks. Each bullet cites the posts and articles it comes from, with links and dates.
- **Feed underneath:** the posts and articles themselves, newest first (the existing Signals feed).
- **Across companies:** a combined summary on the home page ("this week across AI data companies").
- **Filters:** last 7 or 30 days; by type.

**How (to decide):**
- **Inputs, mostly built:**
  - X posts of the company account and its key people: treg `treg.x.user.posts`, about $0.0003 a call.
  - LinkedIn posts of the company page and its key people: treg, about $0.0002–$0.001.
  - News, papers, funding.
  - Still needed: an **X search** (posts *about* the company, not only by it), and possibly replies and engagement counts. treg's catalog to be checked for X search endpoints.
- **Summary options:**
  - **Our own model:** the model on OpenRouter writes the summary from the signals HE Pulse already stores. Cheap and fully cited, but only as complete as the inputs.
  - **Grok:** xAI's API with live X search. Grok reads X directly, so it would also catch posts by others about the company; available directly or possibly through OpenRouter. Needs an xAI key; cost and citation quality to be tested.
  - **Both:** Grok for the X picture, our model for news and LinkedIn, merged.
- **Rule change:** HE Pulse has so far shown only sourced evidence and written nothing itself (section 1). The summary is new text, so:
  - every bullet must link the items it summarises;
  - nothing goes in that the sources don't say;
  - the raw feed stays visible underneath.
- **Done when:** every company page opens with a dated, cited "What's new" summary, the home page has the combined one, and spot checks find no bullet without a source.
- **Needs:** key people's X and LinkedIn accounts per company (the user, or found through treg people search), and a decision on Grok vs our model after a test on 2–3 companies.

## 11. Session of 26 Dec 2026: Milestone 1, companies added (26 Dec 2026, 16:16 IST)

**Asked:** add Scale AI, Turing, Toloka, AfterQuery, Handshake, Labelbox, Invisible Technologies and micro1 to the page, without scraping them yet.

### What was found (26 Dec 2026)

| Company | Website | Public job board (free) | Jobs on it | LinkedIn page | Notes |
|---|---|---|---|---|---|
| Scale AI | scale.com | Greenhouse `scaleai` | 145 | `scaleai` | Expert roles on the board: "Human Frontier Collective" fellows (finance, legal, medical, STEM, ML, SWE). Its expert marketplace is Outlier. |
| Turing | turing.com | Greenhouse `turing` | 31 | `turingcom` | Board is staff roles only; expert roles are on work.turing.com and LinkedIn. Other companies named Turing exist (`teamturingai`, `turing-ai`). |
| Toloka | toloka.ai | Greenhouse `toloka` | 11 | `toloka` | Freelance ML researcher and technical consultant roles on the board |
| AfterQuery | afterquery.com | Ashby `afterquery` | 41 | `afterquery` | Research fellow, contract technical writer |
| Handshake | joinhandshake.com | Ashby `handshake` | 81 | `team-handshake` | Board is mostly staff roles; expert (MOVE/fellow) work is elsewhere. Other companies named Handshake exist. |
| Labelbox | labelbox.com | Greenhouse `labelbox` | 14 | `labelbox` | Expert marketplace is Alignerr |
| Invisible Technologies | invisibletech.ai | Greenhouse `invisibletech` (a second board, `invisible`, has 5 general listings) | 20 | `invisible-technologies-inc-` | Several Invisible pages exist on LinkedIn; this is the main one |
| micro1 | micro1.ai | None found (Greenhouse, Ashby, Lever) | – | `micro1` | Needs LinkedIn through treg; its own board loads from an internal API |

As with Mercor, public boards are mostly staff jobs; most expert and tutor roles are posted on LinkedIn or the companies' own marketplaces.

### What was done

- **Added:** `test/add_companies.py --d1` put the 8 companies (name, website) and the 7 public boards into the live database. It's re-runnable; `--linkedin` would also add the LinkedIn pages.
- **Paused, as asked:**
  - the 7 board sources are **paused** and show "never read";
  - each company's default signal watches (news, papers, funding) were added **paused**, so the hourly check won't run them once the keys are set.
- **Logos:** fetched by the app on the next page view, from each website (Google's favicon service where a site refuses).
- **Live database now:** 10 companies. SpaceXSI (9 open postings) and Mercor (122 jobs, waiting to be read) are still active, and their 6 signal watches will run once `TREG_TOKEN` is set.

### To start reading a company (when the user says so)

1. **Resume its board source** (Sources → Resume, or Refresh now). Free.
2. **Optionally add its LinkedIn page** for expert roles: `python3 test/add_companies.py --d1 --linkedin`, or add the link on the page. Through treg: about $0.01 a check, plus $0.001 per new job description.
3. **Resume its signal watches** on its Signals tab.

### Keys the live Worker needs for job search

- **Public boards** (Greenhouse, Ashby, Lever, SpaceX careers): no key.
- **`OPENROUTER_API_KEY`:** set on 26 Dec 2026, as a plain variable (re-adding it as a secret is advised, so it's hidden in the dashboard); postings are being read. Without it, descriptions are still fetched, but jobs get no domain, skills or pay breakdown, and Signals aren't sorted.
- **`TREG_TOKEN`:** for LinkedIn job sources (Mercor, micro1) and all Signals except website pages. Not confirmed on the Worker.
- **Optional:** `APIFY_TOKEN` (only for LinkedIn sources forced to Apify); `EXA_API_KEY` (only for Mercor's explore page via Exa, not in use).
- **`APP_PASSWORD`:** set (the app asks for sign-in).

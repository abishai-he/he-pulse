# HE Pulse

Intelligence on AI training companies: watches their job boards, reads every AI tutor and trainer posting, and breaks them down by domain, skills, experience, education, location and specific requirements. Each source is read again every 7 days. **Signals** (separate from jobs) watch news, papers, funding, LinkedIn and X posts from key people, and website pages. The full spec is `spec.md`.

## Set up on Cloudflare

1. **Database:** the D1 database `he-pulse` (ID `32ec64e7-dcc0-4e30-97fc-17982c12d6c3`) is bound as `DB` in `wrangler.jsonc`. For a new account, create a D1 database and put its ID there. Tables are created on first use.
2. **Worker:** go to Workers & Pages → Create → Import a repository, and pick this repo. It deploys on every push.
3. **Settings:** under Worker → Settings → Variables and Secrets, add:
   - `APP_PASSWORD`: the team's sign-in password (required; without it nothing is served).
   - `OPENROUTER_API_KEY`: used to read postings with `openai/gpt-oss-120b`. Without it, postings are listed but not broken down.
   - `EXA_API_KEY`: needed for any source set to "Exa search" (Mercor always is). Without it, those sources show an error.
   - `TREG_TOKEN`: needed for Signals (news, papers, funding, LinkedIn and X posts), through treg.to. Website-page signals work without it.
   - `XAI_API_KEY` (add it as a secret): live recent news for each company through xAI Grok (`grok-4.3` with live web search and X search, last 7 days). Roughly $0.03–0.20 a company a check.
   - `APIFY_TOKEN`: needed for LinkedIn company pages (job posts through Apify's `harvestapi~linkedin-job-search`). Apify's free plan may stop HarvestAPI actors after 10 runs; Starter ($19 a month) lifts that.
4. **Check:** sign in. The SpaceXSI tutors source is read straight away, and the sidebar should say "Saved to the database" and "Reading postings with a model".

The hourly Cron Trigger is set in `wrangler.jsonc`. `keep_vars` keeps dashboard variables on deploy.

## Supported job boards

On the Sources page, choose the source type:

- **LinkedIn company:** a company page such as `https://www.linkedin.com/company/mercor-ai`. Its job posts are read through treg (`TREG_TOKEN`).
- **Public job board**, read one of two ways:
  - **Direct:** the board's own public page or API, for SpaceX careers pages (with their `programs=` and `disciplines=` filters), Handshake AI (`https://joinhandshake.com/ai/opportunities`), Greenhouse, Ashby and Lever. Free; removals are detected.
  - **Exa search:** any public board, from Exa's search index, without contacting the board (Mercor's explore page is read this way). About $0.50 a check; removals aren't marked.

A board's method can be switched in the Sources table. Its postings keep their IDs, so nothing is duplicated.

## Running locally

`python3 test/local.py` serves the app at http://localhost:8787 with a SQLite file standing in for D1. Put `OPENROUTER_API_KEY=`, `EXA_API_KEY=`, `APIFY_TOKEN=` and `TREG_TOKEN=` lines in `.dev.vars` (not committed) to use the real model and Exa.

## Tests

`python3 test/harness.py` (needs Playwright for Python with Chromium). It runs the Worker in headless Chromium against a SQLite stand-in for D1, live public board APIs and a mocked model. Screenshots go to `test/out/`.

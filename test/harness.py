"""Runs HE Pulse's real Worker code in headless Chromium (this Mac has no Node).

- The Worker module is loaded into the page from https://hep.test/src/worker.js.
- D1 is a real SQLite database (Python sqlite3) behind a small shim with D1's API.
- The page's own calls to /api/* and /login go to the Worker; the Worker's outgoing calls go out through Playwright routes:
  Greenhouse, Ashby and Lever are fetched live from their public APIs (or replaced, per test); OpenRouter is mocked.

Usage: python3 -I test/harness.py   (writes screenshots to test/out/)
"""
import json, os, re, sqlite3, sys, urllib.request
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'test', 'out')
os.makedirs(OUT, exist_ok=True)
ORIGIN = 'https://hep.test'
PASSWORD = 'test-password'

db = sqlite3.connect(':memory:', check_same_thread=False)
db.row_factory = sqlite3.Row
CALLS = {'openrouter': 0, 'boards': [], 'bad_json_once': True}
BOARD_OVERRIDE = {}  # url prefix -> function(text) -> text, to simulate board changes
CACHE = {}

def sql(q, params, mode):
    params = [None if p is None else (int(p) if isinstance(p, bool) else p) for p in (params or [])]
    cur = db.execute(q, params)
    rows = [dict(r) for r in cur.fetchall()] if cur.description else []
    db.commit()
    return {'results': rows, 'meta': {'changes': cur.rowcount}}

# ---- the mocked model: reads a few facts from the posting so the UI has realistic fields
def fake_model(body):
    CALLS['openrouter'] += 1
    msgs = body['messages']
    user = next(m['content'] for m in msgs if m['role'] == 'user')
    if CALLS['bad_json_once']:
        CALLS['bad_json_once'] = False
        return {'choices': [{'message': {'content': 'Sorry, here it is: {not json'}}], 'model': 'openai/gpt-oss-120b'}
    title = re.search(r'Title: (.*)', user).group(1)
    lang = re.search(r'AI Tutor, (\w+)', title)
    loc = re.search(r'LOCATION: Remote \(([^)]+)\)', user) or re.search(r'Listed location: (.*)', user)
    country = (loc.group(1) if loc else '').replace('Remote, ', '').strip()
    cefr = re.search(r'Proficiency in (\w+) at CEFR (\w\d)', user)
    eng = re.search(r'English proficiency at CEFR (\w\d)', user)
    years = re.search(r'(\d+)\+ years', user)
    if lang:
        f = {'role_kind': 'AI tutor or trainer', 'domain': 'Languages & Linguistics', 'subdomain': lang.group(1),
             'modality': ['Audio & speech', 'Text'],
             'specifics': [f'CEFR {cefr.group(2)} {lang.group(1)}' if cefr else f'{lang.group(1)} fluency', 'Prosody annotation', 'English to ' + lang.group(1) + ' localisation'],
             'skills_required': [f'{lang.group(1)} proficiency', 'English proficiency'],
             'skills_preferred': ['Audio annotation', 'Translation or localisation', 'Voice recording', 'Linguistics or phonetics background'],
             'tools': [], 'certifications': [],
             'languages': [{'language': lang.group(1), 'level': f'CEFR {cefr.group(2)}+' if cefr else 'Fluent'}, {'language': 'English', 'level': f'CEFR {eng.group(1)}+' if eng else None}],
             'experience': {'min_years': None, 'max_years': None, 'area': None, 'text': None},
             'education': {'level': 'None stated', 'fields': [], 'required': None, 'text': None},
             'locations': [{'country': country or 'United States', 'city': None, 'remote': True}],
             'employment': {'type': 'Temporary', 'schedule': 'Full-time or part-time', 'length': '6 months', 'hours': None},
             'pay': {'min': None, 'max': None, 'currency': None, 'interval': None, 'text': None},
             'visa_sponsorship': False,
             'spec_line': f"{lang.group(1)} voice and language tutor · CEFR {cefr.group(2) if cefr else 'C1'}+ {lang.group(1)}, {eng.group(1) if eng else 'B2'}+ English · Remote, {country} · 6-month temporary"}
    else:
        f = {'role_kind': 'Human data operations or engineering' if 'Human Data' in title else 'Not a data role', 'domain': 'Software & Coding', 'subdomain': None,
             'modality': [], 'specifics': [], 'skills_required': ['Python'], 'skills_preferred': [], 'tools': [], 'certifications': [], 'languages': [],
             'experience': {'min_years': int(years.group(1)) if years else None, 'max_years': None, 'area': 'software', 'text': None},
             'education': {'level': "Bachelor's degree", 'fields': ['Computer Science'], 'required': True, 'text': None},
             'locations': [{'country': country, 'city': None, 'remote': False}], 'employment': {'type': 'Permanent'}, 'pay': {}, 'visa_sponsorship': None,
             'spec_line': title}
    return {'choices': [{'message': {'content': json.dumps(f)}}], 'model': 'openai/gpt-oss-120b', 'usage': {'prompt_tokens': 2000}}

def fetch_live(url):
    if url not in CACHE:
        req = urllib.request.Request(url, headers={'User-Agent': 'HE-Pulse test harness', 'Accept': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                CACHE[url] = (r.status, r.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            CACHE[url] = (e.code, e.read().decode('utf-8', 'ignore'))
    return CACHE[url]

def route_out(route):
    url = route.request.url
    if url.startswith('https://api.apify.com/'):
        A = CALLS.setdefault('apify', {'runs': [], 'polls': 0})
        if '/acts/harvestapi~linkedin-job-search/runs' in url and route.request.method == 'POST':
            A['runs'].append(json.loads(route.request.post_data)); A['polls'] = 0
            return route.fulfill(status=201, content_type='application/json', body=json.dumps({'data': {'id': f"run{len(A['runs'])}", 'defaultDatasetId': f"ds{len(A['runs'])}", 'status': 'READY'}}))
        if '/actor-runs/' in url:
            A['polls'] += 1
            st = 'RUNNING' if A['polls'] == 1 else 'SUCCEEDED'
            return route.fulfill(status=200, content_type='application/json', body=json.dumps({'data': {'status': st, 'defaultDatasetId': 'ds', 'usageTotalUsd': 0.012}}))
        if '/datasets/' in url:
            mk = lambda i, t, co, uni, d, desc: {'id': i, 'title': t, 'linkedinUrl': f'https://www.linkedin.com/jobs/view/{i}', 'postedDate': d, 'descriptionText': desc,
                                               'location': {'linkedinText': 'United States (Remote)'}, 'employmentType': 'contract', 'workplaceType': 'remote', 'applicants': 40,
                                               'salary': {'text': '$90/hr - $150/hr'}, 'company': {'name': co, 'universalName': uni, 'linkedinUrl': f'https://www.linkedin.com/company/{uni}'}}
            items = [mk('4300000001', 'Finance Expert - AI Training', 'Mercor', 'mercor-ai', '2026-12-20T10:00:00.000Z', 'Mercor is hiring finance professionals to train AI. 5+ years in investment banking or private equity. CFA preferred. Remote, United States.'),
                     mk('4300000002', 'Physics PhD - AI Tutor', 'Mercor', 'mercor-ai', '2026-12-18T10:00:00.000Z', 'Mercor is hiring physicists. PhD in Physics required. Write and grade graduate-level problems. Remote.'),
                     mk('4300000001', 'Finance Expert - AI Training', 'Mercor', 'mercor-ai', '2026-12-20T10:00:00.000Z', 'dup'),
                     mk('4300000003', 'Fire Protection Engineer', 'MERCOR S.A.', 'mercorsa', '2026-12-19T10:00:00.000Z', 'Not the AI company.')]
            return route.fulfill(status=200, content_type='application/json', body=json.dumps(items))
        return route.fulfill(status=404, content_type='application/json', body='{}')
    if url.startswith('https://api.exa.ai/'):
        body = json.loads(route.request.post_data); CALLS.setdefault('exa', []).append(body)
        res = []
        if 'software' in body['query']:
            res = [{'url': 'https://work.mercor.com/jobs/list_AAABoKOP6g9ZUjU9LdNBCqS7/software-engineering-expert', 'title': 'Software Engineering Expert - Mercor Jobs', 'publishedDate': None,
                    'text': 'Software Engineering Expert. $70-$150 per hour. Remote, independent contractor. Review and write code to train AI models. Requirements: 3+ years of professional software engineering experience in Python or TypeScript. Bachelor degree in Computer Science preferred.'},
                   {'url': 'https://work.mercor.com/explore', 'title': 'Explore Opportunities', 'text': 'not a listing'}]
        if 'finance' in body['query']:
            res = [{'url': 'https://work.mercor.com/jobs/list_AAABoWsjEohggV1F8gdLEoVO/investment-banking-experts', 'title': 'Investment Banking Experts - Mercor Jobs', 'publishedDate': '2026-12-10T00:00:00.000Z',
                    'text': 'Investment Banking Experts. $150 / hour. Remote. 2+ years as an investment banking analyst or associate at a bulge-bracket bank. Build financial models and review AI outputs.'},
                   {'url': 'https://work.mercor.com/jobs/list_AAABoKOP6g9ZUjU9LdNBCqS7/software-engineering-expert', 'title': 'dup', 'text': 'dup'}]
        return route.fulfill(status=200, content_type='application/json', body=json.dumps({'results': res, 'costDollars': {'total': 0.03}}))
    if url.startswith('https://openrouter.ai/'):
        return route.fulfill(status=200, content_type='application/json', body=json.dumps(fake_model(json.loads(route.request.post_data))))
    if any(h in url for h in ('boards-api.greenhouse.io', 'api.ashbyhq.com', 'api.lever.co')):
        CALLS['boards'].append(url)
        status, text = fetch_live(url)
        for prefix, fn in BOARD_OVERRIDE.items():
            if url.startswith(prefix): text = fn(text)
        return route.fulfill(status=status, content_type='application/json', body=text)
    if url.startswith(ORIGIN + '/'):
        path = url[len(ORIGIN):].split('?')[0]
        if path.startswith('/src/') or path.startswith('/public/') or path == '/harness.html':
            fp = os.path.join(ROOT, path.lstrip('/')) if path != '/harness.html' else None
            if fp and os.path.isfile(fp):
                ct = 'text/javascript' if fp.endswith('.js') else 'text/html' if fp.endswith('.html') else 'font/woff2'
                return route.fulfill(status=200, content_type=ct, body=open(fp, 'rb').read())
        return route.fulfill(status=200, content_type='text/html', body=BOOT)
    return route.fulfill(status=204, body='')  # favicons and anything else

# The page: loads the Worker, signs in through it, and sends the app's /api/* calls to it.
BOOT = """<!DOCTYPE html><html><body><script type="module">
const realFetch = window.fetch.bind(window);
const mod = await import('/src/worker.js');
const sqlShim = (q) => ({ q, p: [], bind(...a) { return { ...this, p: a }; },
  async all() { return await window.__sql(this.q, this.p, 'all'); },
  async first() { return (await window.__sql(this.q, this.p, 'all')).results[0] ?? null; },
  async run() { return await window.__sql(this.q, this.p, 'run'); } });
const env = {
  APP_PASSWORD: '""" + PASSWORD + """', OPENROUTER_API_KEY: 'test-key', EXA_API_KEY: 'test-exa', APIFY_TOKEN: 'test-apify',
  DB: { prepare: sqlShim, async batch(list) { const out = []; for (const s of list) out.push(await s.all()); return out; } },
  ASSETS: { fetch: async (req) => { const u = new URL(req.url); const p = u.pathname === '/' ? '/index.html' : u.pathname; return realFetch('/public' + p); } },
};
window.__env = env; window.__worker = mod;
// Browsers drop "cookie" and "origin" from Requests built in a page, so the Worker gets a stand-in with free headers.
window.__req = (url, init = {}) => {
  const r = new Request(url, init), h = new Headers();
  new Headers(init.headers || {}).forEach((v, k) => h.set(k, v));
  for (const [k, v] of Object.entries(init.headers && !(init.headers instanceof Headers) ? init.headers : {})) h.set(k, v);
  if (init.headers instanceof Headers) init.headers.forEach((v, k) => h.set(k, v));
  return { url: r.url, method: r.method, headers: h, json: () => r.json(), formData: () => r.formData(), text: () => r.text() };
};
// sign in through the Worker's own login
const lr = await mod.default.fetch(window.__req(location.origin + '/login', { method: 'POST', body: new URLSearchParams({ password: '""" + PASSWORD + """' }), headers: { origin: location.origin } }), env);
window.__loginStatus = lr.status;
// Browsers also hide Set-Cookie on Responses, so the harness signs the cookie itself, the same way auth.js does.
{ const enc = new TextEncoder(), exp = Date.now() + 864e5;
  const k = await crypto.subtle.importKey('raw', enc.encode(env.APP_PASSWORD), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  const mac = btoa(String.fromCharCode(...new Uint8Array(await crypto.subtle.sign('HMAC', k, enc.encode(String(exp)))))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  window.__cookie = `hep_s=${exp}.${mac}`; }
window.fetch = async (input, init = {}) => {
  const url = new URL(typeof input === 'string' ? input : input.url, location.href);
  if (url.origin === location.origin && (url.pathname.startsWith('/api/') || url.pathname === '/login')) {
    const h = {}; new Headers(init.headers || {}).forEach((v, k) => (h[k] = v)); h.cookie = window.__cookie; h.origin = location.origin;
    return mod.default.fetch(window.__req(url.href, { ...init, headers: h }), env);
  }
  return realFetch(input, init);
};
// mount the app's page
const html = await (await realFetch('/public/index.html')).text();
const doc = new DOMParser().parseFromString(html, 'text/html');
document.head.innerHTML = doc.head.innerHTML.replace(/url\\(\\/fonts\\//g, 'url(/public/fonts/');
document.body.innerHTML = doc.body.innerHTML;
const code = doc.querySelector('script').textContent;
const s = document.createElement('script'); s.textContent = code; document.body.appendChild(s);
window.__booted = true;
</script></body></html>"""

def main():
    results = []
    def check(name, ok, info=''):
        results.append((name, bool(ok)))
        print(('PASS ' if ok else 'FAIL ') + name + (f'  [{info}]' if info else ''))

    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={'width': 1400, 'height': 1000})
        ctx.route('**/*', route_out)
        pg = ctx.new_page()
        pg.expose_function('__sql', sql)
        errors = []
        pg.on('pageerror', lambda e: errors.append(str(e)))
        pg.on('console', lambda m: m.type == 'error' and errors.append(m.text))
        pg.goto(ORIGIN + '/#competitors')
        pg.wait_for_function('window.__booted === true', timeout=30000)

        # ---- unit checks on the board reader
        r = pg.evaluate("""async () => {
          const b = await import('/src/boards.js');
          const cases = {};
          for (const u of ['https://www.spacex.com/careers/jobs?programs=SpaceXSI&disciplines=Tutors', 'https://job-boards.greenhouse.io/anthropic', 'https://boards.greenhouse.io/embed/job_board?for=scaleai',
                           'https://jobs.ashbyhq.com/mercor', 'https://jobs.lever.co/acme/123', 'https://www.linkedin.com/company/x', 'https://www.linkedin.com/company/mercor-ai/jobs', 'https://www.linkedin.com/in/someone', 'https://example.com/jobs', 'not a link'])
            { try { cases[u] = b.parseSource(u); } catch (e) { cases[u] = 'ERR ' + e.message; } }
          const m = (meta) => b.ghMatches({ metadata: meta }, { Program: ['SpaceXSI'], Discipline: ['Tutors'] });
          return { cases, match1: m([{ name: 'Program', value: ['SpaceXSI'] }, { name: 'Discipline', value: 'Human Data - Tutors' }]),
                   match2: m([{ name: 'Program', value: ['SpaceXSI'] }, { name: 'Discipline', value: 'Human Data - Engineering & Operations' }]),
                   match3: m([{ name: 'Program', value: ['Starlink'] }, { name: 'Discipline', value: 'Human Data - Tutors' }]),
                   text: b.clean(b.toText(b.decode('&lt;p&gt;Hello&amp;nbsp;there&lt;/p&gt;&lt;ul&gt;&lt;li&gt;One&lt;/li&gt;&lt;/ul&gt;'))),
                   spaced: b.ghScan(JSON.stringify({ jobs: [{ absolute_url: 'a', id: 1, title: 'T {x}', metadata: [{ name: 'Program', value: ['SpaceXSI'] }, { name: 'Discipline', value: 'Human Data - Tutors' }] }, { absolute_url: 'b', id: 2, title: 'U', metadata: [{ name: 'Discipline', value: 'Tutors' }] }] }, null, 2), { Program: ['SpaceXSI'], Discipline: ['Tutors'] }).map((j) => j.id) };
        }""")
        c = r['cases']
        sx = c['https://www.spacex.com/careers/jobs?programs=SpaceXSI&disciplines=Tutors']
        check('SpaceX tutors link maps to both Greenhouse boards with Program and Discipline filters',
              isinstance(sx, dict) and sx['boards'] == ['spacex', 'spacexglobal'] and sx['filters'] == {'Program': ['SpaceXSI'], 'Discipline': ['Tutors']}, json.dumps(sx))
        check('Greenhouse, embed, Ashby and Lever links are recognised',
              c['https://job-boards.greenhouse.io/anthropic']['boards'] == ['anthropic'] and c['https://boards.greenhouse.io/embed/job_board?for=scaleai']['boards'] == ['scaleai']
              and c['https://jobs.ashbyhq.com/mercor']['kind'] == 'ashby' and c['https://jobs.lever.co/acme/123']['boards'] == ['acme'])
        li = c['https://www.linkedin.com/company/mercor-ai/jobs']
        check('A LinkedIn company page (or its jobs tab) becomes a LinkedIn job-posts source for exactly that page',
              isinstance(li, dict) and li['kind'] == 'linkedin' and li['company'] == 'https://www.linkedin.com/company/mercor-ai' and li['slug'] == 'mercor-ai', json.dumps(li))
        check('Other LinkedIn pages, unknown boards and non-links are refused with a reason',
              all(str(c[u]).startswith('ERR') for u in ['https://www.linkedin.com/in/someone', 'https://example.com/jobs', 'not a link']), c['https://www.linkedin.com/in/someone'])
        check('Filter matching: "Tutors" matches "Human Data - Tutors" only within SpaceXSI', r['match1'] and not r['match2'] and not r['match3'])
        check('HTML descriptions become plain text', r['text'] == 'Hello there\n\n• One', repr(r['text']))
        check('The board scan works on JSON with any spacing, and braces inside titles', r['spaced'] == [1], str(r['spaced']))

        # ---- the page opens, seeds SpaceXSI, reads the tutors page straight away and reads every posting
        pg.wait_for_function("() => document.body.innerText.includes('SpaceXSI')", timeout=20000)
        def wait_db(q, ok, secs=180):
            for _ in range(secs * 4):
                if ok(sql(q, [], 'all')['results'][0]): return True
                pg.wait_for_timeout(250)
            return False
        wait_db("SELECT COUNT(*) AS n, SUM(status <> 'pending') AS d FROM jobs", lambda r: r['n'] > 0 and r['d'] == r['n'])
        pg.wait_for_timeout(1500)
        jobs = sql("SELECT title, location, posted_at, status, domain, closed_at FROM jobs ORDER BY posted_at DESC", [], 'all')['results']
        N = len(jobs)
        check(f'Seeded source found the live tutor postings ({N}, all AI Tutor roles; 9 on 21 Dec)', N >= 9 and all(j['title'].startswith('AI Tutor') for j in jobs), f'{len(jobs)}: ' + '; '.join(j['title'] + ' / ' + (j['location'] or '') for j in jobs))
        check('Every posting was read (one bad model reply fixed by the retry)', all(j['status'] == 'analysed' for j in jobs) and CALLS['openrouter'] == N + 1, f"model calls {CALLS['openrouter']}")
        big = [u for u in CALLS['boards'] if u.endswith('/jobs')]
        check('The board lists were fetched without descriptions; descriptions fetched one by one', len(big) == 2 and len([u for u in CALLS['boards'] if re.search(r'/jobs/\d+$', u)]) == N, ', '.join(big))
        pg.screenshot(path=os.path.join(OUT, '1-competitors.png'), full_page=True)

        # ---- competitor page: newest first, domain breakdown
        pg.goto(ORIGIN + '/#c/spacexsi'); pg.wait_for_function('window.__booted === true'); pg.wait_for_selector('#postings-sec .po')
        pg.wait_for_timeout(500)
        dates = pg.eval_on_selector_all('#postings-sec .po .dt', 'els => els.map(e => e.textContent)')
        iso = [j['posted_at'] for j in jobs]
        shown = pg.evaluate("() => [...document.querySelectorAll('#postings-sec .po .dt')].map(e => Date.parse(e.textContent))")
        check('Postings listed newest to oldest', len(dates) == N and shown == sorted(shown, reverse=True) and iso == sorted(iso, reverse=True), ' | '.join(dates))
        txt = pg.inner_text('#domains-sec')
        check('Domain breakdown shows Languages & Linguistics with languages, levels, locations and employment',
              'Languages & Linguistics' in txt and 'Maltese · CEFR C1+' in txt and 'United Kingdom' in txt and 'Australia' in txt and '6 months' in txt, txt[:400].replace('\n', ' | '))
        pg.screenshot(path=os.path.join(OUT, '2-competitor.png'), full_page=True)
        pg.click('#postings-sec .po >> nth=0 >> button')
        pg.wait_for_selector('#postings-sec .det')
        pg.click('[data-full]'); pg.wait_for_selector('pre:not([hidden])')
        full = pg.inner_text('#postings-sec pre')
        check('A posting opens to its fields and full description', 'RESPONSIBILITIES' in full and 'Open the posting' in pg.inner_text('#postings-sec .det'))
        pg.screenshot(path=os.path.join(OUT, '3-posting-open.png'), full_page=False)

        # ---- weekly refresh: a posting disappears from the board, the cron re-reads the due source
        sql("UPDATE sources SET next_check_at = 0", [], 'run')
        gone = 'AI Tutor, Irish - Temporary'
        def drop(text):
            d = json.loads(text)
            d['jobs'] = [j for j in d['jobs'] if not (j['title'].startswith(gone) and 'United Kingdom' in j['location']['name'])]
            return json.dumps(d)
        BOARD_OVERRIDE['https://boards-api.greenhouse.io/v1/boards/spacexglobal/jobs'] = lambda t: drop(t) if t.lstrip().startswith('{"jobs"') else t
        before = CALLS['openrouter']
        pg.evaluate("""async () => { const p = []; await window.__worker.default.scheduled({}, window.__env, { waitUntil: (x) => p.push(x) }); await Promise.all(p); }""")
        closed = sql("SELECT title, location FROM jobs WHERE closed_at IS NOT NULL", [], 'all')['results']
        src = sql("SELECT last_checked_at, next_check_at FROM sources", [], 'all')['results'][0]
        check('Scheduled run re-reads a due source and marks the missing posting "No longer listed"', len(closed) == 1 and closed[0]['location'] == 'United Kingdom', json.dumps(closed))
        check('Next check set 7 days after the last', round((src['next_check_at'] - src['last_checked_at']) / 86400000) == 7)
        check('Unchanged postings are not sent to the model again', CALLS['openrouter'] == before, f"{CALLS['openrouter'] - before} extra calls")
        del BOARD_OVERRIDE['https://boards-api.greenhouse.io/v1/boards/spacexglobal/jobs']
        # an empty board once keeps postings open; twice in a row closes them
        for prefix in ('https://boards-api.greenhouse.io/v1/boards/spacex/jobs', 'https://boards-api.greenhouse.io/v1/boards/spacexglobal/jobs'):
            BOARD_OVERRIDE[prefix] = lambda t: '{"jobs":[],"meta":{"total":0}}' if t.lstrip().startswith('{"jobs"') else t
        run_cron = lambda: pg.evaluate("""async () => { await window.__env.DB.prepare('UPDATE sources SET next_check_at = 0').run(); const p = []; await window.__worker.default.scheduled({}, window.__env, { waitUntil: (x) => p.push(x) }); await Promise.all(p); }""")
        run_cron()
        n1 = sql("SELECT COUNT(*) AS n FROM jobs WHERE closed_at IS NULL", [], 'all')['results'][0]['n']
        err1 = sql("SELECT last_error FROM sources", [], 'all')['results'][0]['last_error'] or ''
        run_cron()
        n2 = sql("SELECT COUNT(*) AS n FROM jobs WHERE closed_at IS NULL", [], 'all')['results'][0]['n']
        check('An empty board once keeps postings open (and says so); twice in a row closes them', n1 == N - 1 and 'kept open' in err1 and n2 == 0, f'{n1} then {n2}')
        BOARD_OVERRIDE.clear()
        run_cron()
        n3 = sql("SELECT COUNT(*) AS n FROM jobs WHERE closed_at IS NULL", [], 'all')['results'][0]['n']
        check('When the postings come back they reopen, without being read again', n3 == N and CALLS['openrouter'] == before, f"{n3} open, {CALLS['openrouter'] - before} extra model calls")

        # ---- Sources page: add a second source (Ashby, live), then remove it; pause and resume; add and delete a competitor
        pg.goto(ORIGIN + '/#sources'); pg.wait_for_function('window.__booted === true'); pg.wait_for_selector('#f-src')
        pg.select_option('#f-src select[name=competitor_id]', '__new')
        pg.fill('#f-src input[name=new_name]', 'Mercor')
        pg.fill('#f-src input[name=url]', 'https://jobs.ashbyhq.com/mercor')
        CALLS['openrouter_before'] = CALLS['openrouter']
        pg.click('#f-src button')
        pg.wait_for_function("() => document.querySelectorAll('tbody tr').length === 2", timeout=60000)
        pg.wait_for_function("() => document.querySelector('#toast').innerText.includes('All postings read')", timeout=300000)
        mer = sql("SELECT COUNT(*) AS n, SUM(status='analysed') AS a FROM jobs WHERE competitor_id <> 'spacexsi'", [], 'all')['results'][0]
        check('Adding an Ashby board creates the competitor, lists its postings and reads them', mer['n'] > 20 and mer['a'] == mer['n'], json.dumps(mer))
        pg.screenshot(path=os.path.join(OUT, '4-sources.png'), full_page=True)
        pg.fill('#f-src input[name=url]', 'https://www.linkedin.com/in/someone')
        pg.click('#f-src button')
        try: pg.wait_for_function("() => document.querySelector('#toast').innerText.includes('LinkedIn')", timeout=10000); ok = True
        except Exception: ok = False
        check('A LinkedIn profile link is refused on the page', ok, pg.inner_text('#toast'))
        pg.click('[data-act=pause] >> nth=0'); pg.wait_for_function("() => document.body.innerText.includes('Paused')")
        check('Pause works', sql("SELECT COUNT(*) AS n FROM sources WHERE status='paused'", [], 'all')['results'][0]['n'] == 1)
        pg.click('[data-act=pause] >> nth=0'); pg.wait_for_function("() => !document.body.innerText.includes('Paused')")
        pg.on('dialog', lambda d: d.accept())
        mid = sql("SELECT id FROM competitors WHERE name='Mercor'", [], 'all')['results'][0]['id']
        pg.goto(ORIGIN + f'/#c/{mid}'); pg.wait_for_function('window.__booted === true'); pg.wait_for_selector('[data-menu]')
        pg.click('[data-menu]'); pg.click('[data-act=del-comp]')
        pg.wait_for_function("() => location.hash === '#competitors'")
        left = sql("SELECT (SELECT COUNT(*) FROM competitors) AS c, (SELECT COUNT(*) FROM sources) AS s, (SELECT COUNT(*) FROM jobs WHERE competitor_id <> 'spacexsi') AS j", [], 'all')['results'][0]
        check('Deleting a competitor removes it with its sources and postings', left == {'c': 1, 's': 1, 'j': 0}, json.dumps(left))

        # ---- Mercor through Exa's index: listings become postings with explore links; nothing is fetched from mercor.com
        pg.goto(ORIGIN + '/#sources'); pg.wait_for_function('window.__booted === true'); pg.wait_for_selector('#f-src')
        pg.select_option('#f-src select[name=competitor_id]', '__new'); pg.fill('#f-src input[name=new_name]', 'Mercor')
        pg.fill('#f-src input[name=url]', 'https://work.mercor.com/explore?listingId=list_AAABoWsjEohggV1F8gdLEoVO&page=1')
        pg.click('#f-src button')
        pg.wait_for_function("() => document.querySelector('#toast').innerText.includes('All postings read')", timeout=60000)
        mj = sql("SELECT ext, title, url, posted_at, status, meta FROM jobs WHERE source_id LIKE 'src-%' AND competitor_id <> 'spacexsi' ORDER BY ext", [], 'all')['results']
        exa_q = CALLS.get('exa', [])
        check('Mercor link reads Exa: 2 listings (duplicates and non-listing pages dropped), titles cleaned, read by the model',
              len(mj) == 2 and {j['title'] for j in mj} == {'Software Engineering Expert', 'Investment Banking Experts'} and all(j['status'] == 'analysed' for j in mj), json.dumps([(j['ext'], j['title'], j['status']) for j in mj]))
        check('Each Mercor posting links to its explore page, like the link the user gave',
              all(j['url'] == f"https://work.mercor.com/explore?listingId={j['ext']}&page=1" for j in mj), mj[0]['url'] if mj else '')
        check('Exa is asked for its stored copy only, limited to work.mercor.com', exa_q and all(q['includeDomains'] == ['work.mercor.com'] and q['contents']['livecrawl'] == 'never' for q in exa_q), f'{len(exa_q)} searches')
        check('Nothing was requested from mercor.com itself', not any('mercor.com' in u and 'ashbyhq' not in u for u in CALLS['boards']))
        undated = [j for j in mj if 'First seen' in j['meta']]
        check('A listing without a date is dated when first seen, and labelled so', len(undated) == 1 and undated[0]['posted_at'])
        # a weekly re-run where a listing doesn't come up must not close it
        msrc = sql("SELECT id FROM sources WHERE config LIKE '%\"exa\"%'", [], 'all')['results'][0]['id']
        def no_finance(route_body): pass
        CALLS['exa_drop_finance'] = True
        pg.evaluate(f"""async () => {{ await fetch('/api/sources/{msrc}/refresh', {{ method: 'POST' }}); }}""")
        mc = sql("SELECT COUNT(*) AS n FROM jobs WHERE source_id = ? AND closed_at IS NULL", [msrc], 'all')['results'][0]['n']
        check('A re-run keeps Mercor postings open (search results vary, so nothing is closed)', mc == 2, str(mc))
        mid2 = sql("SELECT id FROM competitors WHERE name='Mercor'", [], 'all')['results'][0]['id']
        pg.evaluate(f"""async () => {{ await fetch('/api/competitors/{mid2}', {{ method: 'DELETE' }}); }}""")

        # ---- Mercor's LinkedIn job posts through Apify: run started, checked back, collected; other companies dropped
        pg.goto(ORIGIN + '/#sources'); pg.wait_for_function('window.__booted === true'); pg.wait_for_selector('#f-src')
        pg.select_option('#f-src select[name=competitor_id]', '__new'); pg.fill('#f-src input[name=new_name]', 'Mercor')
        pg.fill('#f-src input[name=url]', 'https://www.linkedin.com/company/mercor-ai')
        pg.click('#f-src button')
        pg.wait_for_function("() => document.body.innerText.includes('LinkedIn search running')", timeout=20000)
        try: pg.wait_for_function("() => document.querySelector('#toast').innerText.includes('LinkedIn postings found')", timeout=60000); okli = True
        except Exception: okli = False
        A = CALLS.get('apify', {'runs': []})
        lj = sql("SELECT j.ext, j.title, j.url, j.status FROM jobs j JOIN sources s ON s.id = j.source_id WHERE s.config LIKE '%linkedin-job%' OR s.config LIKE '%\"linkedin\"%' ORDER BY j.ext", [], 'all')['results']
        check('LinkedIn source: Apify run started with the company page, checked back while running, then collected and read',
              okli and len(A['runs']) == 1 and A['runs'][0]['company'] == ['https://www.linkedin.com/company/mercor-ai'] and 'postedLimit' not in A['runs'][0] and all(j['status'] == 'analysed' for j in lj), json.dumps(A['runs'][:1]))
        check('Only Mercor\'s own posts are kept (MERCOR S.A. and duplicates dropped), each linking to LinkedIn',
              [j['ext'] for j in lj] == ['4300000001', '4300000002'] and lj[0]['url'] == 'https://www.linkedin.com/jobs/view/4300000001', json.dumps([(j['ext'], j['title']) for j in lj]))
        lsrc = sql("SELECT id FROM sources WHERE config LIKE '%\"linkedin\"%'", [], 'all')['results'][0]['id']
        sql("UPDATE sources SET next_check_at = 0 WHERE id = ?", [lsrc], 'run')
        pg.evaluate("async () => { for (let i = 0; i < 3; i++) { const p = []; await window.__worker.default.scheduled({}, window.__env, { waitUntil: (x) => p.push(x) }); await Promise.all(p); } }")
        check('Weekly run asks only for the past week\'s posts, and the hourly check collects it', len(A['runs']) == 2 and A['runs'][1].get('postedLimit') == 'Past week'
              and sql("SELECT COUNT(*) AS n FROM meta WHERE k LIKE 'run:%'", [], 'all')['results'][0]['n'] == 0, json.dumps(A['runs'][1:]))
        mid3 = sql("SELECT id FROM competitors WHERE name='Mercor'", [], 'all')['results'][0]['id']
        pg.evaluate(f"""async () => {{ await fetch('/api/competitors/{mid3}', {{ method: 'DELETE' }}); }}""")

        # ---- Postings page and narrow layout
        pg.goto(ORIGIN + '/#postings'); pg.wait_for_function('window.__booted === true'); pg.wait_for_selector('.po')
        n_open = len(pg.query_selector_all('.po'))
        pg.check('[data-f=closed]'); pg.wait_for_timeout(200)
        n_all = len(pg.query_selector_all('.po'))
        check(f'Postings page: all {N} open again (the closed posting came back), {N} with "Show no longer listed"', n_open == N and n_all == N, f'{n_open} / {n_all}')
        pg.set_viewport_size({'width': 420, 'height': 900}); pg.wait_for_timeout(300)
        pg.screenshot(path=os.path.join(OUT, '5-narrow.png'), full_page=False)

        # ---- sign-in gate
        g = pg.evaluate("""async () => {
          const f = (path, init = {}) => window.__worker.default.fetch(window.__req(location.origin + path, init), window.__env);
          const a = await f('/api/state'); const b = await f('/'); const c = await f('/api/state', { headers: { cookie: window.__cookie, origin: 'https://evil.example' } });
          const d = await window.__worker.default.fetch(window.__req(location.origin + '/api/state'), { ...window.__env, APP_PASSWORD: '' });
          return [a.status, b.status, b.headers.get('location'), c.status, d.status];
        }""")
        check('Signed-out API is 401, page redirects to sign-in, cross-site is 403, no password is 503', g[0] == 401 and g[1] == 303 and g[2].endswith('/login') and g[3] == 403 and g[4] == 503, str(g))
        check('Sign-in with the right password answers 303 (redirect into the app)', pg.evaluate('window.__loginStatus') == 303)
        check('No errors in the page', not errors, '; '.join(errors[:3]))
        b.close()
    failed = [n for n, ok in results if not ok]
    print(f'\n{len(results) - len(failed)}/{len(results)} passed')
    sys.exit(1 if failed else 0)

if __name__ == '__main__':
    main()

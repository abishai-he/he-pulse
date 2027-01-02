"""Runs HE Pulse's real Worker code in headless Chromium (this Mac has no Node).

- The Worker module is loaded into the page from https://hep.test/src/worker.js.
- D1 is a real SQLite database (Python sqlite3) behind a small shim with D1's API.
- The page's own calls to /api/* and /login go to the Worker; the Worker's outgoing calls go out through Playwright routes:
  Greenhouse, Ashby and Lever are fetched live from their public APIs (or replaced, per test); OpenRouter is mocked.

Usage: python3 -I test/harness.py   (writes screenshots to test/out/)
"""
import json, os, re, sqlite3, sys, time, urllib.request, urllib.parse
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'test', 'out')
os.makedirs(OUT, exist_ok=True)
ORIGIN = 'https://hep.test'
PASSWORD = 'test-password'

db = sqlite3.connect(':memory:', check_same_thread=False)
db.row_factory = sqlite3.Row
CALLS = {'openrouter': 0, 'boards': [], 'bad_json_once': True}
XSID = str((int(time.time() * 1000) - 1288834974657) << 22)  # an X post id from right now (its first bits are the time)
BOARD_OVERRIDE = {}  # url prefix -> function(text) -> text, to simulate board changes
CACHE = {}

def sql(q, params, mode):
    params = [None if p is None else (int(p) if isinstance(p, bool) else p) for p in (params or [])]
    cur = db.execute(q, params)
    rows = [dict(r) for r in cur.fetchall()] if cur.description else []
    db.commit()
    return {'results': rows, 'meta': {'changes': cur.rowcount}}

# ---- the mocked model: reads a few facts from the posting so the UI has realistic fields
def fake_sort(user):
    CALLS['sort'] = CALLS.get('sort', 0) + 1
    out = []
    for blk in re.split(r'\n(?=#\d+\n)', user)[0:]:
        m = re.match(r'#(\d+)\n', blk.strip() + '\n')
        if not m: continue
        low = blk.lower()
        t = 'Funding' if 'raise' in low or 'series' in low else 'Lab partnerships' if 'openai' in low or 'anthropic' in low else 'Events' if 'conference' in low or 'keynote' in low else 'Website & launches' if 'launch' in low or 'new' in low else 'Other'
        gossip = 'said at' in low or 'billionaire' in low or 'interview' in low
        if 'layoff' in low or 'cuts jobs' in low: t = 'Expansion & restructuring'
        out.append({'i': int(m.group(1)), 'keep': 'mercor s.a.' not in low and 'fire protection' not in low and not gossip, 'type': t, 'event': 'mercor layoffs dec 2026' if ('layoff' in low or 'cuts jobs' in low) else None,
                    'title': 'Pricing page adds an Enterprise plan' if 'enterprise plan' in low else None})
    return {'choices': [{'message': {'content': json.dumps({'items': out})}}], 'model': 'openai/gpt-oss-120b'}

def fake_model(body):
    msgs = body['messages']
    if msgs[0]['content'].startswith('You sort items'):
        return fake_sort(next(m['content'] for m in msgs if m['role'] == 'user'))
    CALLS['openrouter'] += 1
    user = next(m['content'] for m in msgs if m['role'] == 'user')
    CALLS.setdefault('prompts', []).append((msgs[0]['content'], user))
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

def png(w):
    import struct, zlib
    raw = b''.join(b'\x00' + b'\x22\x96\xbe\xff' * w for _ in range(w))
    chunk = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, w, 8, 6, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b'')

def fetch_live(url):
    if url not in CACHE:
        req = urllib.request.Request(url, headers={'User-Agent': 'HE-Pulse test harness', 'Accept': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                CACHE[url] = (r.status, r.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            CACHE[url] = (e.code, e.read().decode('utf-8', 'ignore'))
    return CACHE[url]


# A cut-down Handshake AI opportunities page and two opportunity pages, in the page's real structure (Framer CMS items).
def hs_card(slug, title, pay, jid, created, domain, degrees):
    degs = ''.join(f'<div aria-label="opportunity-degree" data-framer-name="degree value"><div><p dir="auto"><span style="x">{d}</span></p></div></div>' for d in degrees)
    return (f'<div aria-label="cmsitem" data-framer-name="Opportunity result"><div id="job-title" class="t"><p dir="auto"><span style="a">{title}</span></p></div>'
            f'<div><p dir="auto">Up to ${pay}/hr</p></div><a href="https://app.joinhandshake.com/signup?destination_hai_path=%2Fauth&amp;hai_job_id={jid}">Apply</a>'
            f'<a data-framer-name="Link_Block" href="./opportunities/{slug}"></a><div aria-label="opportunity-metadata">{degs}'
            f'<div aria-label="opportunity-domain"><div><p dir="auto"><span style="y">{domain}</span></p></div></div>'
            f'<div aria-label="opportunity-created"><p><span><time datetime="{created}">x</time></span></p></div>'
            f'<div aria-label="opportunity-trending"><p><span>No</span></p></div></div></div>')
HS_LIST = ('<html><head><title>Opportunities</title></head><body><div data-framer-name="Opportunity results">'
           + hs_card('physics-expert', 'Physics Expert', 75, '10748538', '2025-03-10T10:59:50.335Z', 'Physics', ['Ph.Ds', 'Postdocs'])
           + hs_card('finance-professional', 'Finance Professional', 80, '11014309', '2026-11-02T08:00:00.000Z', 'Finance', ["Bachelor's", "Master's"])
           + hs_card('physics-expert', 'Physics Expert', 75, '10748538', '2025-03-10T10:59:50.335Z', 'Physics', ['Ph.Ds'])  # repeated for another breakpoint
           + '</div></body></html>')
def hs_detail(title, body):
    return (f'<html><head><title>{title}</title></head><body><nav>Employers Job seekers Log in</nav><main><h1>{title}</h1><a>Apply now</a><p>Up to $75/hr</p>'
            f'<p>Ph.D\'s</p><p>,</p><p>Postdocs</p><p>Remote</p><h2>Overview</h2><p>{body}</p><h2>The application process</h2><p>Sign up and create an account</p></main><footer>©2026 Handshake</footer></body></html>')
HS_PAGES = {'physics-expert': hs_detail('Physics Expert', 'Handshake is seeking Physics PhDs to evaluate AI-generated content on classical mechanics, electromagnetism and quantum mechanics. Fully remote, 5–20 hours a week.'),
            'finance-professional': hs_detail('Finance Professional', 'Handshake is seeking finance professionals with 3+ years in corporate finance or FP&A to review AI financial analysis. Remote, part-time.')}


# A cut-down Surge AI workforce page (Webflow list items with data-job fields) and one opening's page.
def surge_item(slug, title, sub, role):
    return (f'<div data-slug="{slug}" role="listitem"><a href="/workforce/{slug}"><div><div data-job="title">{title}</div></div></a>'
            f'<div><div data-job="location">Remote</div></div><div data-job="pay-rate">Contractor</div><div data-job="subtitle">{sub}</div>'
            f'<div data-job="about"><p>Our mission is to raise AGI.</p></div><div data-job="the-role"><p>{role}</p></div>'
            f'<div data-job="looking-for"><ul><li><strong>Pedigree</strong> – Current or former partner</li></ul></div><div data-job="might-do"><ul><li>Rewriting model analyses</li></ul></div>'
            f'<div data-job="apply"><p>Please email talent@surgehq.ai</p></div></div>')
SURGE_LIST = ('<html><head><title>Workforce | Surge AI</title></head><body><nav>Blog Careers Login</nav><h2>Current openings</h2><div role="list">'
              + surge_item('investment-banker-bulge-bracket', 'Investment Banker', 'Bulge Bracket or Equivalent', 'You will translate dealmaking rigor into datasets for training AI.')
              + surge_item('university-professor', 'University Professor', '', 'Surge is seeking professors to help train AI.') + '</div></body></html>')
SURGE_DETAIL = ('<html><head></head><body><nav>Blog Login</nav><main><p>$200–400 / hour, contractor</p><h2>Investment Banker</h2><p>About</p><p>Our mission is to raise AGI.</p>'
                '<h3>The Role</h3><p>You will translate dealmaking rigor into datasets for training AI, structuring M&amp;A scenarios.</p><h3>How to Apply</h3><p>Please email</p></main></body></html>')

def route_out(route):
    url = route.request.url
    if url.startswith('https://treg.to/call/'):
        ep = url.split('/call/')[1].split('?')[0]
        T = CALLS.setdefault('treg', []); T.append((ep, route.request.headers.get('x-treg-token'), route.request.post_data))
        R = {
          'harvestapi.linkedin.company.profile': {'element': {'id': '96009457', 'universalName': 'mercor-ai', 'name': 'Mercor'}, 'status': 200, 'cost': 0.001},
          'harvestapi.linkedin.search.jobs': None,
          'harvestapi.linkedin.job.get': None,
          'treg.web.search.news': {'results': [
              {'title': 'Mercor raises $350M Series C at a $10B valuation', 'url': 'https://news.example/mercor-raise', 'description': 'The AI hiring startup raised a Series C.', 'page_age': '2026-12-15T09:00:00Z'},
              {'title': 'Mercor signs data deal with OpenAI', 'url': 'https://news.example/mercor-openai', 'description': 'Mercor will supply expert data to OpenAI.', 'page_age': '2026-12-10T09:00:00Z'},
              {'title': 'MERCOR S.A. wins fire protection contract', 'url': 'https://news.example/mercor-sa', 'description': 'Polish fire protection firm MERCOR S.A. ...', 'page_age': '2026-12-12T09:00:00Z'},
              {'title': "What Mercor's CEO said at event about AI jobs", 'url': 'https://news.example/mercor-ceo-said', 'description': 'Remarks at a conference panel.', 'page_age': '2026-12-14T09:00:00Z'},
              {'title': 'Mercor layoffs hit operations team', 'url': 'https://news.example/mercor-layoffs-a', 'description': 'Mercor cuts jobs in a restructuring.', 'page_age': '2026-12-16T09:00:00Z'},
              {'title': 'Mercor cuts jobs in operations (layoffs)', 'url': 'https://news2.example/mercor-layoffs-b', 'description': 'The same layoffs, another outlet.', 'page_age': '2026-12-16T10:00:00Z'}]},
          'crawl4ai.research.search.papers': {'data': {'recipe': 'arxiv-search'}, 'rows': [{'title': 'APEX: The AI Productivity Index', 'abstract': 'We introduce APEX, a benchmark from Mercor measuring AI on economically valuable work.', 'authors': 'A. Author, B. Author', 'url': 'https://arxiv.org/abs/2509.00001', 'published': '2026-09-01'}]},
          'aviato.companies.funding_rounds': {'fundingRounds': [{'id': 1, 'announcedOn': '2026-02-17T00:00:00.000Z', 'moneyRaised': 350000000, 'stage': 'Series C', 'valuation': {'exact': 10000000000}, 'leadCompanyInvestorList': [{'name': 'Example Capital'}]}]},
          'treg.linkedin.user.posts': {'data': {'posts': [{'text': 'We just opened 500 new expert roles in finance and law.', 'postUrl': 'https://www.linkedin.com/feed/update/1', 'postedAt': '2026-12-19T10:00:00Z'}, {'text': 'Speaking at NeurIPS next week.', 'postUrl': 'https://www.linkedin.com/feed/update/2', 'postedAt': '2026-12-01T10:00:00Z'}]}},
          'treg.x.user.posts': {'tweets': [{'id': '1', 'text': 'APEX v2 is out.', 'created_at': 'Fri Dec 19 10:00:00 +0000 2026'}, {'id': '2', 'text': 'Hiring!', 'created_at': 1797700000}]},
          'treg.linkedin.company.posts': {'output': {'posts': [{'text': 'Announcing our new enterprise evals product launch.', 'url': 'https://www.linkedin.com/feed/update/3', 'datePublished': '2026-12-18T01:11:56.767Z', 'id': '7540947201108160514'}]}, '_treg': {'served_by': 'scrapecreators.v1-linkedin-company-posts', 'tried': [{'endpoint_id': 'crawl4ai.linkedin.company.posts', 'outcome': 'error'}]}},
        }.get(ep, {'error': 'unknown'})
        if ep == 'harvestapi.linkedin.search.jobs':
            q = dict(urllib.parse.parse_qsl(url.split('?', 1)[1])) if '?' in url else {}
            CALLS.setdefault('li_pages', []).append(q)
            jobs = [('4400000001', 'Mathematics Expert - AI Training', 'mercor-ai', '2026-12-21T10:00:00.000Z'), ('4400000002', 'Software Engineer (Contract) - Code Review', 'mercor-ai', '2026-12-20T10:00:00.000Z'),
                    ('4400000003', 'Medical Doctor - AI Evaluator', 'mercor-ai', '2026-12-15T10:00:00.000Z'), ('4400000004', 'Fire Safety Engineer', 'mercorsa', '2026-12-14T10:00:00.000Z')]
            if CALLS.get('li_drop'): jobs = [j for j in jobs if j[0] != '4400000003']
            els = [{'id': i, 'title': t, 'postedDate': d, 'company': {'name': 'Mercor', 'universalName': u}, 'location': {'linkedinText': 'United States (Remote)'}, 'easyApply': True} for i, t, u, d in jobs]
            pgn = int(q.get('page', '1')); per = 2
            R = {'pagination': {'totalElements': len(els), 'totalPages': (len(els) + per - 1) // per, 'pageNumber': pgn, 'pageSize': per}, 'elements': els[(pgn - 1) * per: pgn * per], 'status': 200, 'cost': 0.001}
        if ep == 'harvestapi.linkedin.job.get':
            jid = dict(urllib.parse.parse_qsl(url.split('?', 1)[1])).get('jobId')
            CALLS.setdefault('li_gets', []).append(jid)
            R = {'element': {'id': jid, 'descriptionText': f'Mercor is hiring for job {jid}. 5+ years of experience. PhD preferred. Remote, United States. $90-$150 per hour.', 'employmentType': 'contract', 'workplaceType': 'remote', 'salary': {'text': '$90/hr - $150/hr'}, 'location': {'linkedinText': 'United States (Remote)'}}, 'status': 200, 'cost': 0.001}
        return route.fulfill(status=200 if ep in str(R) or 'error' not in R else 404, content_type='application/json', body=json.dumps(R))
    if url.startswith('https://www.google.com/s2/favicons'):
        CALLS.setdefault('google_logo', []).append(url)
        return route.fulfill(status=200, content_type='image/png', body=png(128 if 'blocked-logo.test' in url else 16))
    if url.startswith('https://logo-site.test/'):
        path = url[len('https://logo-site.test'):]
        if path in ('/', ''): return route.fulfill(status=200, content_type='text/html', body='<html><head><link rel="icon" href="/favicon-32.png" sizes="32x32"><link rel="apple-touch-icon" href="/icons/touch.png"></head></html>')
        if path == '/icons/touch.png': return route.fulfill(status=200, content_type='image/png', body=png(180))
        if path == '/favicon-32.png': return route.fulfill(status=200, content_type='image/png', body=png(32))
        return route.fulfill(status=404, body='')
    if url.startswith('https://blocked-logo.test/'):
        return route.fulfill(status=403, content_type='text/html', body='<html>Attention Required</html>')
    if url.startswith('https://example-ai.test/'):
        v = CALLS.get('site_version', 1)
        lines = ['Our pricing for AI training data, updated weekly by the team.', 'Starter plan for research labs with expert reviewers included.']
        if v >= 2: lines.append('Enterprise plan with private codebases and dedicated expert pods.')
        return route.fulfill(status=200, content_type='text/html', body='<html><nav>Menu items here for navigation</nav><main>' + ''.join(f'<p>{l}</p>' for l in lines) + '</main></html>')
    if url.startswith('https://news.example/mercor-apex-agents') or url.startswith('https://news.example/mercor-old-benchmark'):
        when = time.strftime('%Y-%m-%d') if 'apex' in url else '2026-07-23'
        ld = json.dumps({'@context': 'https://schema.org', '@graph': [{'@type': 'WebPage', 'datePublished': time.strftime('%Y-%m-%dT%H:%M:%SZ')}, {'@type': 'BlogPosting', 'headline': 'x', 'datePublished': when}]})
        return route.fulfill(status=200, content_type='text/html', body=f'<html><head><script type="application/ld+json">{ld}</script></head><body><p>Story</p></body></html>')
    if url.startswith('https://surgehq.ai/workforce'):
        CALLS.setdefault('surge', []).append(url)
        if url.rstrip('/') == 'https://surgehq.ai/workforce': return route.fulfill(status=200, content_type='text/html', body=SURGE_LIST)
        if url.endswith('/investment-banker-bulge-bracket'): return route.fulfill(status=200, content_type='text/html', body=SURGE_DETAIL)
        return route.fulfill(status=404, body='')
    if url.startswith('https://joinhandshake.com/ai/opportunities/'):
        CALLS.setdefault('hs', []).append(url)
        slug = url.split('/ai/opportunities/')[1].strip('/')
        if not slug: return route.fulfill(status=200, content_type='text/html', body=HS_LIST)
        if slug in HS_PAGES: return route.fulfill(status=200, content_type='text/html', body=HS_PAGES[slug])
        return route.fulfill(status=404, body='')
    if url.startswith('https://api.apify.com/'):
        CALLS['apify_called'] = True
        return route.fulfill(status=410, body='')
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
        if body['query'].startswith('Handshake AI') and 'physics' in body['query']:
            res = [{'url': 'https://joinhandshake.com/ai/opportunities/physics-expert/', 'title': 'Physics Expert | Handshake', 'publishedDate': None,
                    'text': 'Physics Expert. Up to $75/hr. Handshake is seeking Physics PhDs to evaluate AI-generated content. Remote.'},
                   {'url': 'https://joinhandshake.com/ai/opportunities', 'title': 'Opportunities', 'text': 'the index page, not a posting'},
                   {'url': 'https://joinhandshake.com/blog/ai-fellows', 'title': 'Blog', 'text': 'not a posting'}]
        return route.fulfill(status=200, content_type='application/json', body=json.dumps({'results': res, 'costDollars': {'total': 0.03}}))
    if url.startswith('https://api.grok.com/v1/responses'):
        body = json.loads(route.request.post_data); CALLS.setdefault('grok', []).append((route.request.headers.get('authorization'), body))
        items = [{'date': time.strftime('%Y-%m-%d'), 'title': 'Mercor launches APEX-Agents benchmark', 'summary': 'Mercor released a benchmark for AI agents.', 'type': 'Papers & benchmarks', 'url': 'https://news.example/mercor-apex-agents', 'source_kind': 'news outlet'},
                 {'date': time.strftime('%Y-%m-%d'), 'title': 'Made-up story', 'summary': 'Not from any page Grok opened.', 'type': 'Funding', 'url': 'https://invented.example/story', 'source': 'web'},
                 {'date': '2025-01-01', 'title': 'Old news', 'summary': 'Too old.', 'type': 'Other', 'url': 'https://news.example/old', 'source': 'web'},
                 {'date': time.strftime('%Y-%m-%d'), 'title': 'CEO post on hiring experts', 'summary': 'The CEO posted about hiring 1,000 experts.', 'type': 'Key people posts', 'url': 'https://twitter.com/BrendanFoody/status/' + XSID, 'source_kind': 'leader X'},
                 {'date': time.strftime('%Y-%m-%d'), 'title': 'Mercor releases an older benchmark', 'summary': 'Grok dated it today; the page says July.', 'type': 'Papers & benchmarks', 'url': 'https://news.example/mercor-old-benchmark', 'source_kind': 'news outlet'},
                 {'date': time.strftime('%Y-%m-%d'), 'title': 'Mercor updates its data buyer programme terms', 'summary': 'From a comparison guide.', 'type': 'Website & launches', 'url': 'https://aidata.broker/guides/company-data-buyer-programs-compared', 'source_kind': 'news outlet'}]
        text = '```json\n' + json.dumps({'items': items}) + '\n```'
        out = {'id': 'resp_1', 'output': [{'type': 'web_search_call'}, {'type': 'message', 'content': [{'type': 'output_text', 'text': text, 'annotations': [
                    {'type': 'url_citation', 'url': 'https://news.example/mercor-apex-agents', 'title': '1'}, {'type': 'url_citation', 'url': 'https://news.example/old', 'title': '2'},
                    {'type': 'url_citation', 'url': 'https://x.com/BrendanFoody/status/' + XSID, 'title': '3'}, {'type': 'url_citation', 'url': 'https://news.example/mercor-old-benchmark', 'title': '5'}, {'type': 'url_citation', 'url': 'https://aidata.broker/guides/company-data-buyer-programs-compared', 'title': '4'}]}]}],
               'usage': {'input_tokens': 20000, 'output_tokens': 800, 'server_side_tool_usage_details': {'web_search_calls': 2, 'x_search_calls': 1, 'x_posts_fetched': 10, 'x_users_fetched': 0}}}
        return route.fulfill(status=200, content_type='application/json', body=json.dumps(out))
    if url.startswith('https://openrouter.ai/'):
        CALLS.setdefault('reasoning', set()).add(json.dumps(json.loads(route.request.post_data).get('reasoning')))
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
  APP_PASSWORD: '""" + PASSWORD + """', OPENROUTER_API_KEY: 'test-key', EXA_API_KEY: 'test-exa', TREG_TOKEN: 'test-treg',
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
const code = doc.querySelector('body script').textContent;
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
        pg.on('console', lambda m: m.type == 'error' and not m.text.startswith('Failed to load resource') and errors.append(m.text))  # simulated sites answer 403/404 on purpose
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
        rm = pg.evaluate('''async () => {
          const b = await import('/src/boards.js');
          const t = (u, o) => { try { const c = b.parseSource(u, o); return c.kind + '/' + c.method + (c.via ? '/' + c.via : ''); } catch (e) { return 'ERR ' + e.message; } };
          const hs = b.parseSource('https://joinhandshake.com/ai/opportunities', { type: 'board', method: 'exa' });
          const gh = b.parseSource('https://job-boards.greenhouse.io/anthropic', { type: 'board', method: 'exa' });
          return {
            methods: Object.fromEntries(['https://joinhandshake.com/ai/opportunities', 'https://www.spacex.com/careers/jobs?programs=SpaceXSI&disciplines=Tutors', 'https://work.mercor.com/explore',
              'https://www.linkedin.com/company/mercor-ai', 'https://example.com/jobs', 'https://jobs.ashbyhq.com/acme'].map((u) => [u, b.readMethods(u)])),
            liBoard: t('https://www.linkedin.com/company/mercor-ai', { type: 'board' }), boardLi: t('https://joinhandshake.com/ai/opportunities', { type: 'linkedin' }),
            li: t('https://www.linkedin.com/company/mercor-ai', { type: 'linkedin' }), mercorDirect: t('https://work.mercor.com/explore', { type: 'board', method: 'direct' }),
            spacexExa: t('https://www.spacex.com/careers/jobs?programs=SpaceXSI&disciplines=Tutors', { type: 'board', method: 'exa' }), hsDirect: t('https://joinhandshake.com/ai/opportunities', { type: 'board', method: 'direct' }),
            unknownDefault: t('https://example.com/jobs'), unknownExa: t('https://example.com/jobs', { type: 'board', method: 'exa' }),
            ext: [b.exaExt(hs, 'https://joinhandshake.com/ai/opportunities/physics-expert/'), b.exaExt(hs, 'https://joinhandshake.com/ai/opportunities'), b.exaExt(hs, 'https://joinhandshake.com/blog/x'),
                  b.exaExt(gh, 'https://job-boards.greenhouse.io/anthropic/jobs/4012345008'), b.exaExt(gh, 'https://boards.greenhouse.io/anthropic/jobs/4012345008?gh_src=x'), b.exaExt(gh, 'https://job-boards.greenhouse.io/other/jobs/1')],
          };
        }''')
        M = rm['methods']
        check('Read methods: Handshake direct or Exa; SpaceX direct only (filters); Mercor Exa only; LinkedIn treg; unknown boards Exa only',
              M['https://joinhandshake.com/ai/opportunities'] == ['direct', 'exa'] and M['https://www.spacex.com/careers/jobs?programs=SpaceXSI&disciplines=Tutors'] == ['direct']
              and M['https://work.mercor.com/explore'] == ['exa'] and M['https://www.linkedin.com/company/mercor-ai'] == ['treg'] and M['https://example.com/jobs'] == ['exa']
              and M['https://jobs.ashbyhq.com/acme'] == ['direct', 'exa'], json.dumps(M))
        check('The source-type toggle refuses a link of the other type, with a reason; LinkedIn companies are read through treg',
              rm['liBoard'].startswith('ERR') and 'LinkedIn company' in rm['liBoard'] and rm['boardLi'].startswith('ERR') and rm['li'] == 'linkedin/treg/treg', json.dumps([rm['liBoard'], rm['boardLi'], rm['li']]))
        check('Direct on Mercor and Exa on filtered SpaceX are refused with a reason; an unknown link needs Exa chosen explicitly',
              rm['mercorDirect'].startswith('ERR') and 'Exa search' in rm['mercorDirect'] and rm['spacexExa'].startswith('ERR') and rm['hsDirect'] == 'handshake/direct'
              and rm['unknownDefault'].startswith('ERR') and rm['unknownExa'] == 'exa/exa', json.dumps([rm['mercorDirect'], rm['spacexExa'], rm['unknownDefault'], rm['unknownExa']]))
        check('Exa result links map to the same posting ids as the direct reader; other pages are ignored',
              rm['ext'] == ['physics-expert', None, None, 'anthropic:4012345008', 'anthropic:4012345008', None], json.dumps(rm['ext']))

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
        pg.click('#f-src >> text=Exa search')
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

        # ---- LinkedIn is always read through treg (Apify removed on 1 Jan 2027), even for sources created as "auto" or with ?via=apify
        lt = pg.evaluate('''async () => { const b = await import('/src/boards.js');
          return [b.parseSource('https://www.linkedin.com/company/mercor-ai?via=apify', { type: 'linkedin' }).via, b.useTreg({ kind: 'linkedin', via: 'auto' }), b.useTreg({ kind: 'linkedin', via: 'apify' }), b.useTreg({ kind: 'greenhouse' })]; }''')
        check('Every LinkedIn source is read through treg, whatever it was created with (auto, ?via=apify)', lt == ['treg', True, True, False], json.dumps(lt))

        # ---- Mercor's LinkedIn jobs through treg: company id, the whole list paged, descriptions fetched per job, closed jobs marked
        pg.goto(ORIGIN + '/#sources'); pg.wait_for_function('window.__booted === true'); pg.wait_for_selector('#f-src')
        pg.select_option('#f-src select[name=competitor_id]', '__new'); pg.fill('#f-src input[name=new_name]', 'Mercor')
        pg.click('#f-src >> text=LinkedIn company')
        pg.fill('#f-src input[name=url]', 'https://www.linkedin.com/company/mercor-ai')
        pg.evaluate("document.querySelector('#toast').textContent = ''")  # the previous test's message mustn't count
        pg.click('#f-src button')
        try: pg.wait_for_function("() => document.querySelector('#toast').innerText.includes('All postings read')", timeout=60000); okt = True
        except Exception: okt = False
        tj = sql("SELECT j.ext, j.title, j.status, j.url, j.content FROM jobs j JOIN sources s ON s.id = j.source_id WHERE s.config LIKE '%\"slug\":\"mercor-ai\"%' ORDER BY j.ext", [], 'all')['results']
        pages = CALLS.get('li_pages', [])
        check('LinkedIn through treg: company id looked up, all pages read by company id in each country (newest first), repeats and MERCOR S.A. dropped',
              okt and [j['ext'] for j in tj] == ['4400000001', '4400000002', '4400000003'] and len(pages) == 8 and all(p.get('companyId') == '96009457' and p.get('sortBy') == 'date' for p in pages) and {p.get('location') for p in pages} == {'United States', 'United Kingdom', 'Canada', 'India'}, json.dumps(pages[:3]))
        check('Each job\'s description is fetched once through treg, then read by the model', sorted(CALLS.get('li_gets', [])) == ['4400000001', '4400000002', '4400000003'] and all(j['status'] == 'analysed' and 'Mercor is hiring' in (j['content'] or '') for j in tj), json.dumps([(j['ext'], j['status']) for j in tj]))
        tsrc = sql("SELECT id FROM sources WHERE config LIKE '%\"slug\":\"mercor-ai\"%'", [], 'all')['results'][0]['id']
        CALLS['li_drop'] = True; gets_before = len(CALLS['li_gets'])
        pg.evaluate(f"""async () => fetch('/api/sources/{tsrc}/refresh', {{ method: 'POST' }})""")
        cl = sql("SELECT ext FROM jobs WHERE source_id = ? AND closed_at IS NOT NULL", [tsrc], 'all')['results']
        check('Weekly re-read through treg marks a job LinkedIn no longer lists, and fetches nothing again', [c['ext'] for c in cl] == ['4400000003'] and len(CALLS['li_gets']) == gets_before, json.dumps(cl))
        mid4 = sql("SELECT id FROM competitors WHERE name='Mercor'", [], 'all')['results'][0]['id']
        pg.evaluate(f"""async () => {{ await fetch('/api/competitors/{mid4}', {{ method: 'DELETE' }}); }}""")

        # ---- Signals: separate from jobs; default watches; treg.to sources; website changes; sorting; no duplicates
        dw = sql("SELECT kind, target FROM signal_watches WHERE competitor_id = 'spacexsi' ORDER BY kind", [], 'all')['results']
        check('Every company gets default signal watches (news and papers by name, funding by domain, live news through Grok)',
              [(w['kind'], w['target']) for w in dw] == [('funding', 'spacex.com'), ('grok_news', 'SpaceXSI'), ('news', 'SpaceXSI'), ('papers', 'SpaceXSI')], json.dumps(dw))
        mer = pg.evaluate("async () => (await (await fetch('/api/competitors', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ name: 'Mercor', website: 'mercor.com' }) })).json()).competitor.id")
        add = lambda kind, target, label='': pg.evaluate("async ([c, k, t, l]) => { const r = await fetch('/api/watches', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ competitor_id: c, kind: k, target: t, label: l }) }); return [r.status, await r.json()]; }", [mer, kind, target, label])
        r1 = [add('li_person', 'https://www.linkedin.com/in/someone-founder/', 'A Founder'), add('x_person', '@somefounder', 'A Founder'), add('li_company', 'https://www.linkedin.com/company/mercor-ai/posts'), add('website', 'https://example-ai.test/pricing')]
        bad = [add('x_person', 'not a handle!'), add('li_person', 'https://www.linkedin.com/company/x'), add('funding', 'nope'), add('website', 'https://www.linkedin.com/company/x')]
        check('Watches are added with tidied targets; bad ones are refused with a reason',
              all(x[0] == 200 for x in r1) and r1[0][1]['watch']['target'] == 'https://www.linkedin.com/in/someone-founder' and r1[1][1]['watch']['target'] == 'somefounder' and r1[2][1]['watch']['target'] == 'https://www.linkedin.com/company/mercor-ai' and all(x[0] == 400 for x in bad), json.dumps([b[1].get('error') for b in bad]))
        pg.evaluate('load()'); pg.wait_for_timeout(300)
        pg.goto(ORIGIN + f'/#c/{mer}/signals'); pg.wait_for_function('window.__booted === true'); pg.wait_for_selector('[data-act=sigall]')
        pg.click('[data-act=sigall]')
        pg.wait_for_function("() => /new signal/.test(document.querySelector('#toast').innerText)", timeout=30000)
        sg = sql("SELECT kind, type, title, url, author, published_at FROM signals WHERE competitor_id = ? ORDER BY kind, published_at", [mer], 'all')['results']
        by = {}
        for x in sg: by.setdefault(x['kind'], []).append(x)
        check('Check all reads every watch through treg: news (3 kept: funding, lab deal, one of two layoff reports), papers (1), funding (1), LinkedIn person (2), X (2), company page (1)',
              {k: len(v) for k, v in by.items()} == {'news': 3, 'papers': 1, 'funding': 1, 'li_person': 2, 'x_person': 2, 'li_company': 1} and by['papers'][0]['type'] == 'Papers & benchmarks', json.dumps({k: len(v) for k, v in by.items()}))
        check('News about another company with the same name (MERCOR S.A.) is dropped', not any('S.A.' in (x['title'] or '') for x in sg))
        check('News that is media talk (what the CEO said at an event) is dropped, and the same layoffs reported twice are kept once',
              not any('said at' in (x['title'] or '') for x in sg) and sum('layoff' in (x['title'] or '').lower() or 'cuts jobs' in (x['title'] or '').lower() for x in sg) == 1
              and any(x['type'] == 'Expansion & restructuring' for x in sg), json.dumps([(x['title'], x['type']) for x in sg if x['kind'] == 'news']))
        sp = pg.evaluate("async () => { const m = await import('/src/signals.js'); return m.grokRequest({ target: 'Mercor' }, { name: 'Mercor', website: 'mercor.com' }).input.map((x) => x.content).join(' '); }")
        check('Grok searches all of X: posts by anyone announcing they joined or left, and partners announcing work with the company, are asked for and accepted',
              'across all of X' in sp and 'joined or left' in sp and pg.evaluate('''async () => { const m = await import('/src/signals.js'); const c = { website: 'https://mercor.com' };
                return [m.sourceKind({ source_kind: 'person X (joined or left)' }, 'https://x.com/jane/status/1874000000000000000', c), m.sourceKind({ source_kind: 'partner X' }, 'https://x.com/openai/status/1874000000000000001', c)]; }''') == ['Person on X', 'Partner on X'])
        check('Grok is asked for the company\'s own actions (launches, benchmarks, deals, events, expansion, hires, funding), not media talk, one item per action',
              'actions Mercor' in sp and 'Do NOT keep: media coverage of what founders or executives said' in sp and 'Expansion & restructuring' in sp and '"event"' in sp, sp[:200])
        check('Types come from the model for news and company posts; funding and people posts are typed directly',
              {x['type'] for x in by['news']} == {'Funding', 'Lab partnerships', 'Expansion & restructuring'} and by['funding'][0]['type'] == 'Funding' and by['funding'][0]['title'] == 'Series C · $350M raised · valuation $10B' and all(x['type'] == 'Key people posts' for x in by['li_person'] + by['x_person']), json.dumps([(x['kind'], x['type'], x['title']) for x in sg]))
        check('Dates are read from each provider\'s own field (ISO, Twitter style and Unix time)', all(x['published_at'] for x in sg), json.dumps([x['published_at'] for x in sg]))
        check('X posts link to their own status pages', sorted(x['url'] for x in by['x_person']) == ['https://x.com/somefounder/status/1', 'https://x.com/somefounder/status/2'], json.dumps([x['url'] for x in by['x_person']]))
        tk = [t for t in CALLS.get('treg', []) if t[1] == 'test-treg']
        check('treg is called with the key in X-Treg-Token and each endpoint\'s own inputs', len(tk) >= 6 and any(t[0] == 'treg.x.user.posts' and '"username": "somefounder"' in (t[2] or '').replace('":"', '": "') for t in tk), str([t[0] for t in tk][:8]))
        n_before = len(sg)
        CALLS['site_version'] = 2
        wid = r1[3][1]['watch']['id']
        pg.evaluate(f"""async () => fetch('/api/signals/refresh', {{ method: 'POST', headers: {{ 'content-type': 'application/json' }}, body: JSON.stringify({{ watch_id: '{wid}' }}) }})""")
        ws = sql("SELECT type, title, text FROM signals WHERE watch_id = ?", [wid], 'all')['results']
        check('A website page: the first check saves a copy, the next one turns new lines into a "Website & launches" signal with a plain title',
              len(ws) == 1 and ws[0]['type'] == 'Website & launches' and 'Enterprise plan' in ws[0]['text'] and 'Menu items' not in ws[0]['text'] and ws[0]['title'] == 'Pricing page adds an Enterprise plan', json.dumps(ws))
        sql("UPDATE signal_watches SET next_check_at = 0", [], 'run')
        pg.evaluate("async () => { const p = []; await window.__worker.default.scheduled({}, window.__env, { waitUntil: (x) => p.push(x) }); await Promise.all(p); }")
        n_after = sql("SELECT COUNT(*) AS n FROM signals WHERE competitor_id = ?", [mer], 'all')['results'][0]['n']
        check('The weekly check runs the watches again without duplicating signals', n_after == n_before + 1, f'{n_before} + 1 -> {n_after}')
        pg.evaluate('load()'); pg.wait_for_timeout(300)
        pg.goto(ORIGIN + '/#signals'); pg.wait_for_function('window.__booted === true'); pg.wait_for_selector('.sg')
        rows = len(pg.query_selector_all('.sg'))
        tabs = None
        pg.goto(ORIGIN + f'/#c/{mer}/signals'); pg.wait_for_selector('.tabs'); tabs = pg.inner_text('.tabs')
        pg.screenshot(path=os.path.join(OUT, '6-signals.png'), full_page=True)
        n_all = sql("SELECT COUNT(*) AS n FROM signals", [], 'all')['results'][0]['n']
        check('Signals page lists them all, separate from postings; company pages switch between Jobs and Signals', rows == n_all and 'Jobs' in tabs and 'Signals' in tabs, f'{rows} rows; tabs: {tabs!r}')
        pg.goto(ORIGIN + '/#competitors'); pg.wait_for_selector('.ck')
        check('Home page shows the latest signals', 'Latest signals' in pg.inner_text('main') and len(pg.query_selector_all('main .sg')) == 6)
        pg.evaluate(f"""async () => fetch('/api/watches/{wid}', {{ method: 'DELETE' }})""")
        check('Removing a watch removes its signals', sql("SELECT COUNT(*) AS n FROM signals WHERE watch_id = ?", [wid], 'all')['results'][0]['n'] == 0)
        pg.evaluate(f"""async () => fetch('/api/competitors/{mer}', {{ method: 'DELETE' }})""")
        check('Deleting a company removes its watches and signals', sql("SELECT (SELECT COUNT(*) FROM signals WHERE competitor_id = ?) + (SELECT COUNT(*) FROM signal_watches WHERE competitor_id = ?) AS n", [mer, mer], 'all')['results'][0]['n'] == 0)

        # ---- Logos: from the site's own icons (largest wins), Google's favicon service for sites that refuse, letter otherwise
        mk = lambda n, w: pg.evaluate("async ([n, w]) => (await (await fetch('/api/competitors', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ name: n, website: w }) })).json()).competitor", [n, w])
        a1, a2, a3 = mk('Logo Site', 'logo-site.test'), mk('Blocked Logo', 'https://blocked-logo.test'), mk('No Logo Co', 'https://nologo.test')
        size = lambda d: int.from_bytes(__import__('base64').b64decode(d.split(',', 1)[1])[16:20], 'big') if d else None
        check('A new company gets its logo from its own site: the 180 px touch icon beats the 32 px icon and Google\'s 16 px',
              a1.get('logo', '').startswith('data:image/png;base64,') and size(a1['logo']) == 180, str(size(a1.get('logo'))))
        check('A site that refuses automated requests gets Google\'s 128 px icon', a2.get('logo', '').startswith('data:image/png') and size(a2['logo']) == 128, str(size(a2.get('logo'))))
        check('No usable logo: none stored (the letter tile stays), and it is not retried on every load',
              not a3.get('logo') and sql("SELECT logo_checked_at FROM competitors WHERE id = ?", [a3['id']], 'all')['results'][0]['logo_checked_at'], str(a3.get('logo'))[:40])
        pg.evaluate('load()'); pg.wait_for_timeout(300)
        pg.goto(ORIGIN + '/#competitors'); pg.wait_for_selector('.ck')
        imgs = pg.eval_on_selector_all('#side-c .tile', 'els => els.map(e => e.querySelector("img") ? "img" : e.textContent)')
        check('Tiles show stored logos, or the first letter', 'img' in imgs and 'N' in imgs, str(imgs))
        for c in (a1, a2, a3): pg.evaluate(f"""async () => fetch('/api/competitors/{c['id']}', {{ method: 'DELETE' }})""")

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
        # ---- Handshake AI: read directly from its public page, then switched to Exa search from the Sources table
        pg.goto(ORIGIN + '/#sources'); pg.wait_for_function('window.__booted === true'); pg.wait_for_selector('#f-src')
        pg.select_option('#f-src select[name=competitor_id]', '__new'); pg.fill('#f-src input[name=new_name]', 'Handshake')
        pg.fill('#f-src input[name=url]', 'https://joinhandshake.com/ai/opportunities')
        pg.click('#f-src button.p')
        pg.wait_for_function("() => document.querySelector('#toast').innerText.includes('All postings read')", timeout=60000)
        hsrc = sql("SELECT id, config FROM sources WHERE url = 'https://joinhandshake.com/ai/opportunities'", [], 'all')['results'][0]
        hj = sql("SELECT ext, title, url, posted_at, meta, content, status FROM jobs WHERE source_id = ? ORDER BY ext", [hsrc['id']], 'all')['results']
        phys = next((j for j in hj if j['ext'] == 'physics-expert'), {})
        check('Handshake is read directly: 2 opportunities (repeat card dropped), with pay, degrees, domain and created date, all read',
              [j['ext'] for j in hj] == ['finance-professional', 'physics-expert'] and json.loads(phys.get('meta') or '{}').get('Pay') == 'Up to $75/hr'
              and json.loads(phys.get('meta') or '{}').get('Degrees') == 'Ph.Ds, Postdocs' and json.loads(phys.get('meta') or '{}').get('Domain') == 'Physics'
              and phys.get('posted_at', '').startswith('2025-03-10') and all(j['status'] == 'analysed' for j in hj), json.dumps([(j['ext'], j['meta'], j['status']) for j in hj]))
        check('Each opportunity\'s description comes from its own page, without the site menu, footer or sign-up steps',
              'classical mechanics' in (phys.get('content') or '') and 'Log in' not in phys['content'] and 'Sign up and create' not in phys['content'] and 'Handshake 2026' not in phys['content']
              and "Ph.D's, Postdocs" in phys['content'], (phys.get('content') or '')[:200])
        row = pg.locator('tr', has_text='Handshake AI')
        btns = row.locator('[data-act=method]').evaluate_all("els => els.map((e) => [e.textContent, e.getAttribute('aria-pressed'), e.disabled])")
        check('The Sources table shows Direct (on) and Exa for Handshake', btns == [['Direct', 'true', False], ['Exa', 'false', False]], json.dumps(btns))
        n_exa = len(CALLS.get('exa', []))
        row.locator('[data-act=method][data-m=exa]').click()
        pg.wait_for_function("() => /postings found|read/.test(document.querySelector('#toast').innerText) && !document.querySelector('#toast').innerText.includes('Checking')", timeout=60000)
        pg.wait_for_timeout(500)
        hsrc2 = sql("SELECT config, label FROM sources WHERE id = ?", [hsrc['id']], 'all')['results'][0]
        hj2 = sql("SELECT ext, closed_at FROM jobs WHERE source_id = ? ORDER BY ext", [hsrc['id']], 'all')['results']
        q = CALLS.get('exa', [])[n_exa:]
        check('Switching Handshake to Exa: searches limited to joinhandshake.com, the same postings updated (no copies), none closed',
              json.loads(hsrc2['config'])['kind'] == 'exa' and hsrc2['label'].endswith('(via Exa)') and q and all(x['includeDomains'] == ['joinhandshake.com'] for x in q)
              and [j['ext'] for j in hj2] == ['finance-professional', 'physics-expert'] and all(j['closed_at'] is None for j in hj2), json.dumps([hsrc2, hj2, len(q)]))
        pg.locator('tr', has_text='Handshake AI').locator('[data-act=method][data-m=direct]').click()
        pg.wait_for_function("() => /postings found|read/.test(document.querySelector('#toast').innerText) && !document.querySelector('#toast').innerText.includes('Checking')", timeout=60000)
        pg.wait_for_timeout(500)
        back = json.loads(sql("SELECT config FROM sources WHERE id = ?", [hsrc['id']], 'all')['results'][0]['config'])
        check('…and back to Direct', back['kind'] == 'handshake' and back['method'] == 'direct', json.dumps(back))

        # ---- Surge AI: its workforce page read directly (openings with full descriptions; each opening's page adds the pay)
        pg.goto(ORIGIN + '/#sources'); pg.wait_for_function('window.__booted === true'); pg.wait_for_selector('#f-src')
        pg.select_option('#f-src select[name=competitor_id]', '__new'); pg.fill('#f-src input[name=new_name]', 'Surge')
        pg.fill('#f-src input[name=url]', 'https://surgehq.ai/workforce')
        pg.click('#f-src button.p')
        pg.wait_for_function("() => document.querySelector('#toast').innerText.includes('All postings read')", timeout=60000)
        ssrc = sql("SELECT id, config FROM sources WHERE url = 'https://surgehq.ai/workforce'", [], 'all')['results'][0]
        sj = sql("SELECT ext, title, location, url, posted_at, meta, content, status FROM jobs WHERE source_id = ? ORDER BY ext", [ssrc['id']], 'all')['results']
        ib = next((j for j in sj if j['ext'] == 'investment-banker-bulge-bracket'), {})
        su = [u for _, u in CALLS['prompts'] if 'Title: Investment Banker' in u]
        check('Surge AI workforce read directly: 2 openings with subtitles, remote, dated when first seen, all read; the opening page adds the pay',
              json.loads(ssrc['config'])['kind'] == 'surge' and [j['ext'] for j in sj] == ['investment-banker-bulge-bracket', 'university-professor'] and ib.get('title') == 'Investment Banker (Bulge Bracket or Equivalent)'
              and all(j['location'] == 'Remote' and j['posted_at'] and j['status'] == 'analysed' for j in sj) and 'Pay: $200–400 / hour' in (ib.get('content') or '')
              and 'First seen' in ib.get('meta', '') and ib.get('url') == 'https://surgehq.ai/workforce/investment-banker-bulge-bracket', json.dumps([(j['ext'], j['title'], j['location'], j['status']) for j in sj]))
        check('Surge postings are read with its board context (every opening is a paid expert contractor role), and the professor uses the listing\'s own description',
              su and su[-1].startswith('Board: Surge AI workforce') and 'Surge is seeking professors' in (next((j for j in sj if j['ext'] == 'university-professor'), {}).get('content') or ''), (su or [''])[-1][:90])
        sx = pg.evaluate('''async () => { const b = await import('/src/boards.js'); const c = b.parseSource('https://surgehq.ai/workforce', { type: 'board', method: 'exa' });
          return [b.readMethods('https://surgehq.ai/workforce'), c.sites, b.exaExt(c, 'https://surgehq.ai/workforce/startup-ceo'), b.exaExt(c, 'https://surgehq.ai/workforce'), b.exaExt(c, 'https://surgehq.ai/blog/x')]; }''')
        check('Surge can also be read through Exa, with the same posting ids', sx == [['direct', 'exa'], ['surgehq.ai'], 'startup-ceo', None, None], json.dumps(sx))

        # ---- no model key: descriptions are still fetched (and can be opened); postings stay waiting to be read
        sql("UPDATE jobs SET status = 'pending', content = NULL, content_hash = NULL, fields = NULL WHERE source_id = ?", [hsrc['id']], 'run')
        nf = pg.evaluate(f"""async () => {{ const k = window.__env.OPENROUTER_API_KEY; window.__env.OPENROUTER_API_KEY = '';
          try {{ const r = await fetch('/api/analyse', {{ method: 'POST', headers: {{ 'content-type': 'application/json' }}, body: JSON.stringify({{ source_id: '{hsrc['id']}' }}) }}); return [r.status, await r.json()]; }}
          finally {{ window.__env.OPENROUTER_API_KEY = k; }} }}""")
        hj3 = sql("SELECT status, content FROM jobs WHERE source_id = ?", [hsrc['id']], 'all')['results']
        check('Without a model key, descriptions are still fetched and saved; the postings stay waiting to be read',
              nf[0] == 200 and nf[1].get('fetchOnly') and nf[1].get('done') == 2 and nf[1].get('pending') == 0 and all(j['status'] == 'pending' and 'Handshake is seeking' in (j['content'] or '') for j in hj3), json.dumps(nf))
        r3 = pg.evaluate(f"""async () => (await fetch('/api/analyse', {{ method: 'POST', headers: {{ 'content-type': 'application/json' }}, body: JSON.stringify({{ source_id: '{hsrc['id']}' }}) }})).json()""")
        check('…and once the key is set they are read', r3.get('done') == 2 and all(j['status'] == 'analysed' for j in sql("SELECT status FROM jobs WHERE source_id = ?", [hsrc['id']], 'all')['results']), json.dumps(r3))

        # ---- bulk read: tick postings (select all), read them together; Handshake's site text is removed from descriptions
        sql("UPDATE jobs SET content = 'Employers\nLog in\nSign up\nPhysics Expert\nold text', content_hash = 'old' WHERE source_id = ?", [hsrc['id']], 'run')
        hcid = sql("SELECT id FROM competitors WHERE name = 'Handshake'", [], 'all')['results'][0]['id']
        pg.goto(ORIGIN + f'/#c/{hcid}'); pg.wait_for_function('window.__booted === true'); pg.wait_for_selector('#postings-sec .bulk')
        role = pg.locator('#postings-sec [data-f=role]')
        if role.count() and role.is_checked(): role.uncheck(); pg.wait_for_timeout(200)
        pg.wait_for_selector('#postings-sec .po')
        nrows = pg.locator('#postings-sec .po').count()
        pg.locator('#postings-sec [data-sel]').first.check(); pg.wait_for_timeout(100)
        one = pg.inner_text('#postings-sec [data-act=bulkread]'); mixed = pg.evaluate("document.querySelector('#postings-sec [data-selall]').indeterminate")
        pg.locator('#postings-sec [data-selall]').check(); pg.wait_for_timeout(100)
        allt = pg.inner_text('#postings-sec [data-act=bulkread]')
        n_model = CALLS['openrouter']
        pg.click('#postings-sec [data-act=bulkread]')
        pg.wait_for_function("() => /read|fetched/.test(document.querySelector('#toast').innerText) && !document.querySelector('[data-act=bulkread]').innerText.includes('Reading')", timeout=60000)
        pg.wait_for_timeout(300)
        hj4 = sql("SELECT status, content FROM jobs WHERE source_id = ?", [hsrc['id']], 'all')['results']
        check('Bulk read: one ticked shows "Read selected (1)" and a part-filled select-all; select all ticks every shown posting',
              one == 'Read selected (1)' and mixed and allt == f'Read selected ({nrows})' and nrows == 2, json.dumps([one, mixed, allt, nrows]))
        check('Read selected fetches the postings again and reads them; the selection clears',
              CALLS['openrouter'] - n_model == 2 and all(j['status'] == 'analysed' for j in hj4) and pg.locator('#postings-sec [data-sel]:checked').count() == 0, f"{CALLS['openrouter'] - n_model} model calls")
        check('After reading, the Handshake descriptions have no sign-in or menu text',
              all('Log in' not in j['content'] and 'Sign up' not in j['content'] and 'Employers' not in j['content'] and 'Handshake is seeking' in j['content'] for j in hj4), hj4[0]['content'][:120])
        tidy = pg.evaluate('''async () => (await import('/src/boards.js')).handshakeTidy("Employers\\nJob seekers\\nLog in\\nSign up\\nLog in\\nPhysics Expert\\nApply now\\nUp to $75/hr\\nPh.D's\\n,\\nPostdocs\\nOverview\\nEvaluate physics answers.\\nSee our Help Center article\\nfor more information.\\nThe application process\\nSign up and create an account\\n©2026 Handshake")''')
        check('Handshake tidy, on a whole page\'s text: menu, sign-in, apply, sign-up steps and footer removed, the opportunity kept',
              tidy == "Physics Expert\nUp to $75/hr\nPh.D's, Postdocs\nOverview\nEvaluate physics answers.\nSee our Help Center article for more information.", repr(tidy))

        check('Model requests ask for low reasoning effort (faster replies)', CALLS.get('reasoning') == {json.dumps({'effort': 'low'})}, str(CALLS.get('reasoning')))
        # bulk read of more postings than one request: sent 5 at a time, the counter moves, everything is read
        ids_all = [r['id'] for r in sql("SELECT id FROM jobs WHERE status = 'analysed' AND closed_at IS NULL ORDER BY id LIMIT 12", [], 'all')['results']]
        sql(f"UPDATE jobs SET content_hash = 'stale' WHERE id IN ({','.join('?' * len(ids_all))})", ids_all, 'run')
        pg.goto(ORIGIN + '/#postings'); pg.wait_for_function('window.__booted === true'); pg.wait_for_selector('#main .bulk')
        if pg.locator('#main [data-f=role]').is_checked(): pg.locator('#main [data-f=role]').uncheck()
        pg.evaluate("(ids) => { ids.forEach((id) => S.sel.add(id)); render(); }", ids_all)
        pg.evaluate("""() => { window.__sent = []; const f = window.fetch; window.fetch = (u, o = {}) => { if (String(u).endsWith('/api/analyse')) window.__sent.push((JSON.parse(o.body || '{}').job_ids || []).length); return f(u, o); }; }""")
        pg.click('#main [data-act=bulkread]')
        pg.wait_for_function("() => !document.querySelector('[data-act=bulkread]').innerText.includes('Reading')", timeout=120000)
        pg.wait_for_timeout(300)
        sent = pg.evaluate('window.__sent')
        st = sql(f"SELECT status FROM jobs WHERE id IN ({','.join('?' * len(ids_all))})", ids_all, 'all')['results']
        check('Bulk read of more postings than one request: sent 5 at a time, all read', len(ids_all) > 5 and all(x['status'] == 'analysed' for x in st) and sent and max(sent) <= 5 and sum(sent) >= len(ids_all), json.dumps([len(ids_all), sent, [x['status'] for x in st]]))

        # ---- role kinds: defined in the prompt; Handshake postings carry the board's context; old-rule breakdowns are redone
        sysp = CALLS['prompts'][-1][0]
        hs_users = [u for _, u in CALLS['prompts'] if 'Title: Physics Expert' in u or 'Title: Finance Professional' in u]
        check('The prompt defines each role kind and keeps "Not a data role" for the company\'s own corporate jobs',
              'Data collection or research contributor' in sysp and 'ONLY the company\'s own corporate jobs' in sysp and 'Luxury Travel Advisor' in sysp, sysp[sysp.find('role_kind'):][:120])
        check('Handshake postings are read with the board\'s context (every posting is contributor work)',
              hs_users and all(u.startswith('Board: Handshake AI opportunities') for u in hs_users), (hs_users or [''])[0][:100])
        pj = sql("SELECT id, fields FROM jobs WHERE source_id = ? ORDER BY ext", [hsrc['id']], 'all')['results']
        old = json.loads(pj[0]['fields']); old.pop('rules_v', None); old['role_kind'] = 'Not a data role'
        sql("UPDATE jobs SET fields = ?, role_kind = 'Not a data role' WHERE id = ?", [json.dumps(old), pj[0]['id']], 'run')
        nd_ids = sorted(r['id'] for r in sql("SELECT id FROM jobs WHERE source_id = ? AND role_kind = 'Not a data role'", [hsrc['id']], 'all')['results'])
        pg.goto(ORIGIN + f'/#c/{hcid}'); pg.wait_for_function('window.__booted === true'); pg.wait_for_selector('#postings-sec .bulk')
        if pg.locator('#postings-sec [data-f=role]').is_checked(): pg.locator('#postings-sec [data-f=role]').uncheck(); pg.wait_for_timeout(200)
        nd = pg.locator('#postings-sec [data-act=selnotdata]')
        ndt = nd.inner_text() if nd.count() else ''
        if nd.count(): nd.click(); pg.wait_for_timeout(100)
        picked = pg.evaluate('[...S.sel]')
        pg.locator('#postings-sec [data-sel]').nth(1).check(); pg.wait_for_timeout(100)  # plus one read under the current rules
        n_model = CALLS['openrouter']
        pg.click('#postings-sec [data-act=bulkread]')
        pg.wait_for_function("() => !document.querySelector('[data-act=bulkread]').innerText.includes('Reading')", timeout=60000)
        pg.wait_for_timeout(300)
        rk = json.loads(sql("SELECT fields FROM jobs WHERE id = ?", [pj[0]['id']], 'all')['results'][0]['fields'])
        check('"Select the n marked not a data role" picks them; reading again redoes an old-rules breakdown but keeps one made under the current rules',
              ndt == f'Select the {len(nd_ids)} marked not a data role' and sorted(picked) == nd_ids and CALLS['openrouter'] - n_model == 1 and rk.get('rules_v') == 2, json.dumps([ndt, picked, CALLS['openrouter'] - n_model, rk.get('rules_v')]))

        # ---- live news through Grok: web + X search for the last 7 days; uncited and old items dropped; cost from usage
        mg = sql("SELECT id FROM competitors WHERE name = 'Handshake'", [], 'all')['results'][0]['id']
        gw = pg.evaluate("async ([c]) => { const r = await fetch('/api/watches', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ competitor_id: c, kind: 'grok_news', target: 'Mercor @mercor_ai @BrendanFoody' }) }); return [r.status, await r.json()]; }", [mg])
        nokey = pg.evaluate("async (id) => (await (await fetch('/api/signals/refresh', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ watch_id: id }) })).json()).results[0]", gw[1]['watch']['id'])
        pg.evaluate("window.__env.XAI_API_KEY = 'test-xai'")
        gr = pg.evaluate("async (id) => (await (await fetch('/api/signals/refresh', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ watch_id: id }) })).json()).results[0]", gw[1]['watch']['id'])
        auth, req = CALLS['grok'][-1]
        xs = next((t for t in req['tools'] if t['type'] == 'x_search'), {})
        check('Grok watch: target tidied (name + X handles); without XAI_API_KEY it says so and nothing is spent',
              gw[0] == 200 and gw[1]['watch']['target'] == 'Mercor @mercor_ai @BrendanFoody' and gw[1]['watch']['label'] == 'Mercor' and 'XAI_API_KEY' in (nokey.get('error') or '') and len(CALLS['grok']) == 1, json.dumps([gw, nokey]))
        check('Grok request: a system prompt (HE Pulse\'s live source of truth on competitors), grok-4.3, live web + X search over the last 7 days across all of X (handles only as hints), max 3 turns',
              auth == 'Bearer test-xai' and req['model'] == 'grok-4.3' and {'type': 'web_search'} in req['tools'] and 'allowed_x_handles' not in xs and '@mercor_ai, @BrendanFoody' in req['input'][1]['content']
              and len(xs.get('from_date', '')) == 10 and xs['from_date'] < xs['to_date'] and req['max_turns'] == 3 and 'Mercor' in req['input'][1]['content'] and req['input'][0]['role'] == 'system' and 'source of truth for HE Pulse' in req['input'][0]['content'] and 'competitors' in req['input'][0]['content'], json.dumps(req)[:300])
        gs = sql("SELECT title, url, type, author, published_at FROM signals WHERE watch_id = ? ORDER BY title", [gw[1]['watch']['id']], 'all')['results']
        check('Grok items: kept only if cited, recent and first-hand (an invented link, an old story and a third-party comparison guide dropped); X links matched across twitter.com/x.com',
              [g['title'] for g in gs] == ['CEO post on hiring experts', 'Mercor launches APEX-Agents benchmark'] and gr.get('dropped') == 4 and gs[0]['author'] == 'Leader on X' and gs[1]['author'] == 'News'
              and gr['usage']['dropped'] == {'uncited': 1, 'old': 2, 'not_primary': 1} and gs[1]['type'] == 'Papers & benchmarks', json.dumps([gs, gr.get('dropped'), gr.get('usage')]))
        sk = pg.evaluate('''async () => { const m = await import('/src/signals.js'); const c = { website: 'https://www.turing.com' };
          return [m.sourceKind({ source_kind: 'news outlet', title: 'Turing updates terms' }, 'https://aidata.broker/guides/company-data-buyer-programs-compared', c),
                  m.sourceKind({ source_kind: 'company site' }, 'https://lazarus.turing.com/datasets', c), m.sourceKind({ source_kind: 'news outlet', title: 'Turing raises $100M' }, 'https://techcrunch.com/2026/12/20/turing-raises', c),
                  m.sourceKind({ source_kind: 'other' }, 'https://someblog.example/turing-thoughts', c), m.sourceKind({ source_kind: 'company X' }, 'https://x.com/turingcom', c),
                  m.sourceKind({ source_kind: 'news outlet', title: 'Best AI data vendors' }, 'https://news.example/best-ai-data-vendors-2026', c)]; }''')
        check('Source rules: comparison guides, lists, profiles without a post and unnamed blogs are refused; the company\'s own site (any subdomain) and news outlets are kept',
              sk == [None, 'Company site', 'News', None, None, None], json.dumps(sk))
        check('The prompt asks only for what the company itself did, first-hand sources first, and rules out guides and comparisons',
              'itself took or published' in req['input'][1]['content'] and 'Never use as a source: guides, comparisons' in req['input'][1]['content'] and 'source_kind' in req['input'][1]['content'])
        gd = sql("SELECT title, published_at, date_source FROM signals WHERE watch_id = ? ORDER BY title", [gw[1]['watch']['id']], 'all')['results']
        check('Item dates come from the source: the article\'s date on its page (not the page\'s own timestamp), the X post\'s id; a story Grok dated today but its page dates July is dropped',
              [g['date_source'] for g in gd] == ['x', 'page'] and all(g['published_at'][:10] == time.strftime('%Y-%m-%d', time.gmtime()) or g['published_at'][:10] == time.strftime('%Y-%m-%d') for g in gd)
              and not any('older benchmark' in g['title'] for g in gd), json.dumps(gd))
        rd = pg.evaluate('''async () => { const m = await import('/src/signals.js');
          return m.pageDate('<script type="application/ld+json">{"@graph":[{"@type":"WebPage","datePublished":"2027-01-02T08:09:14Z"},{"@type":"BlogPosting","datePublished":"2026-07-23"}]}</script>'); }''')
        check('The Scale AI case: a blog post served today but published on 23 July 2026 is dated 23 July 2026', rd == '2026-07-23T00:00:00.000Z', str(rd))
        check('Grok cost is worked out from its usage: 20k in, 800 out at $1.25/$2.50 per 1M + 2 web searches + 10 X posts = $0.087',
              abs((gr.get('cost') or 0) - 0.087) < 1e-6 and gr['usage']['web'] == 2 and gr['usage']['xPosts'] == 10, json.dumps(gr))
        gst = sql("SELECT kind, status FROM signal_watches WHERE kind = 'grok_news' AND competitor_id IN ('spacexsi')", [], 'all')['results']
        check('Existing companies get the Grok watch once (on where their other watches are on)', gst == [{'kind': 'grok_news', 'status': 'watching'}], json.dumps(gst))

        # ---- every check is stored with its time; signals link to the check that found them; a repeat check updates last seen
        ck = sql("SELECT id, checked_at, found, added, dropped, cost, usage, error, raw FROM signal_checks WHERE watch_id = ? ORDER BY checked_at", [gw[1]['watch']['id']], 'all')['results']
        ok_ck = [x for x in ck if not x['error']]
        check('Each check is stored with its time: the no-key check with its error, the Grok check with found 2, dropped 4, cost $0.087, usage and Grok\'s raw answer',
              len(ck) == 2 and 'XAI_API_KEY' in (ck[0]['error'] or '') and len(ok_ck) == 1 and ok_ck[0]['found'] == 2 and ok_ck[0]['added'] == 2 and ok_ck[0]['dropped'] == 4
              and abs(ok_ck[0]['cost'] - 0.087) < 1e-6 and json.loads(ok_ck[0]['usage'])['web'] == 2 and 'Mercor launches APEX-Agents benchmark' in (ok_ck[0]['raw'] or '') and ok_ck[0]['checked_at'] > 0,
              json.dumps([{k: v for k, v in x.items() if k != 'raw'} for x in ck]))
        sg1 = sql("SELECT id, check_id, found_at, last_seen_at FROM signals WHERE watch_id = ? ORDER BY id", [gw[1]['watch']['id']], 'all')['results']
        time.sleep(0.05)
        pg.evaluate("async (id) => (await fetch('/api/signals/refresh', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ watch_id: id }) })).json()", gw[1]['watch']['id'])
        sg2 = sql("SELECT id, check_id, found_at, last_seen_at FROM signals WHERE watch_id = ? ORDER BY id", [gw[1]['watch']['id']], 'all')['results']
        check('Signals keep the check that first found them and their found time; checked again, no copies are made and "last seen" moves on',
              len(sg1) == 2 and all(x['check_id'] == ok_ck[0]['id'] and x['found_at'] == x['last_seen_at'] for x in sg1)
              and len(sg2) == 2 and all(b['check_id'] == a2['check_id'] and b['found_at'] == a2['found_at'] and b['last_seen_at'] > a2['last_seen_at'] for a2, b in zip(sg1, sg2)), json.dumps([sg1, sg2]))
        pg.evaluate('load()'); pg.wait_for_timeout(300)
        pg.goto(ORIGIN + f'/#c/{mg}/signals'); pg.wait_for_function('window.__booted === true'); pg.wait_for_selector('[data-raw]')
        hist = pg.inner_text('#main')
        pg.locator('[data-raw]').first.click(); pg.wait_for_function("() => [...document.querySelectorAll('.rawp')].some((p) => p.textContent.includes('APEX'))", timeout=10000)
        check('The Signals tab shows the check history (3 checks, spend total) and opens Grok\'s raw answer', 'Check history' in hist and '3 checks' in hist and 'spent $0.174' in hist, hist[hist.find('Check history'):][:200])

        # ---- Refresh now on the snapshot: re-reads all of the company's job sources, then reads new postings
        pg.goto(ORIGIN + f'/#c/{hcid}'); pg.wait_for_function('window.__booted === true'); pg.wait_for_selector('.snap [data-act=refreshall]')
        n_hs = len(CALLS.get('hs', []))
        pg.evaluate("document.querySelector('#toast').textContent = ''")
        pg.click('.snap [data-act=refreshall]')
        pg.wait_for_function("() => /postings? listed/.test(document.querySelector('#toast').innerText)", timeout=60000)
        rt = pg.inner_text('#toast')
        pg.wait_for_function("() => document.querySelector('.snap [data-act=refreshall]')?.innerText === 'Refresh now'", timeout=10000)
        check('Snapshot "Refresh now" re-reads the company\'s job sources and reports what it found; the button and source buttons are free again after',
              len(CALLS.get('hs', [])) > n_hs and '2 postings listed' in rt and pg.locator('.snap [data-act=refreshall]').inner_text() == 'Refresh now'
              and 'Job sources last checked today' in pg.inner_text('.snap') and not pg.evaluate('Object.keys(S.busy).length'), json.dumps([rt, pg.locator('.snap [data-act=refreshall]').inner_text(), pg.inner_text('.snap')[-300:], pg.evaluate('S.busy')]))

        # ---- snapshot at the top of a company page: hiring this week, Grok's cited news with cost, what isn't covered
        pg.evaluate('load()'); pg.wait_for_timeout(300)
        pg.goto(ORIGIN + f'/#c/{mg}'); pg.wait_for_function('window.__booted === true'); pg.wait_for_selector('.snap')
        snap = pg.inner_text('.snap')
        check('Snapshot: Grok\'s cited news (newest first) with its last check and cost, and a Check now button',
              'Mercor launches APEX-Agents benchmark' in snap and 'CEO post on hiring experts' in snap and 'Leader on X' in snap and 'Made-up story' not in snap and '$0.087' in snap and 'checked today' in snap
              and pg.locator('.snap [data-act=wcheck]').count() == 1, snap[-500:])
        check('Snapshot: hiring in the last 7 days and the open total; coverage gaps listed (no LinkedIn source)',
              'new tutor posting' in snap and 'open' in snap and 'Not covered:' in snap and 'LinkedIn jobs not watched' in snap, snap[-300:])
        sx = pg.evaluate('''() => { const c = S.competitors.find((x) => x.id === 'spacexsi'); const d = document.createElement('div'); d.innerHTML = snapshot(c); return d.textContent.replace(/\\s+/g, ' '); }''')
        check('Snapshot for a company without live news yet: says why (no key here), and still shows its hiring', 'Live news (Grok):' in sx and 'XAI_API_KEY' in sx and 'new tutor posting' in sx, sx[-300:])
        gl = pg.locator('.snap [data-goto]')
        if gl.count():
            gl.first.click(); pg.wait_for_timeout(400)
            check('"Highest pay listed" opens that posting below', pg.locator('[data-open][aria-expanded=true]').count() == 1)

        # ---- dark mode toggle: switches the theme, relabels the button, remembers the choice
        pg.evaluate("document.documentElement.dataset.theme = 'light'; localStorage.removeItem('hep-theme')")
        pg.click('#theme')
        th = pg.evaluate("({ t: document.documentElement.dataset.theme, s: localStorage.getItem('hep-theme'), l: document.querySelector('#theme').getAttribute('aria-label'), bg: getComputedStyle(document.body).backgroundColor })")
        pg.click('#theme')
        back = pg.evaluate("[document.documentElement.dataset.theme, localStorage.getItem('hep-theme')]")
        check('Dark mode toggle switches the theme, relabels the button and remembers the choice',
              th['t'] == 'dark' and th['s'] == 'dark' and th['l'] == 'Switch to light mode' and th['bg'] != 'rgb(255, 255, 255)' and back == ['light', 'light'], f"{th} {back}")
        check('Nothing ever calls Apify', not CALLS.get('apify_called'))
        # typing in the add-source form survives a re-render (such as a refresh's progress)
        pg.goto(ORIGIN + '/#sources'); pg.wait_for_function('window.__booted === true'); pg.wait_for_selector('#f-src')
        pg.click('#f-src >> text=Exa search'); pg.select_option('#f-src select[name=competitor_id]', '__new'); pg.fill('#f-src input[name=new_name]', 'Half-typed Co'); pg.fill('#f-src input[name=url]', 'https://example.com/jobs')
        pg.evaluate('render()'); pg.wait_for_timeout(100)
        kept = pg.evaluate("(() => { const f = document.getElementById('f-src'); return [f.elements.url.value, f.elements.new_name.value, f.elements.competitor_id.value, f.elements.method.value, document.getElementById('new-comp').hidden]; })()")
        check('What is typed in the add-source form survives a re-render (link, new company name, choices)', kept == ['https://example.com/jobs', 'Half-typed Co', '__new', 'exa', False], json.dumps(kept))
        check('No errors in the page', not errors, '; '.join(errors[:3]))
        b.close()
    failed = [n for n, ok in results if not ok]
    print(f'\n{len(results) - len(failed)}/{len(results)} passed')
    sys.exit(1 if failed else 0)

if __name__ == '__main__':
    main()

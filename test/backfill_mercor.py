"""Backfills Mercor's current LinkedIn jobs (pulled through treg) into HE Pulse's database.

Input: .local/mercor-backfill.json (job list + full descriptions, pulled through treg; not committed).
Target, one of:
  --sqlite PATH   a local SQLite file (for checking, e.g. .local/he-pulse.db)
  --d1            the Cloudflare D1 database, through Cloudflare's API. Reads from .dev.vars (never committed):
                    CF_ACCOUNT_ID, CF_API_TOKEN (with D1 edit permission), and D1_DATABASE_ID
                    (or leave D1_DATABASE_ID out to find the database named "he-pulse").

Jobs go in as "pending": the live app reads them with its own model key (Refresh now on the source, or the hourly
schedule), and doesn't fetch their descriptions from treg again. Re-running is safe: rows are updated, not duplicated.

Usage: python3 test/backfill_mercor.py --sqlite .local/he-pulse.db
       python3 test/backfill_mercor.py --d1
"""
import hashlib, json, os, re, sqlite3, sys, time, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LINK = 'https://www.linkedin.com/company/mercor-ai'
CONFIG = {'kind': 'linkedin', 'company': LINK, 'slug': 'mercor-ai', 'label': 'LinkedIn jobs · mercor-ai', 'noClose': True, 'via': 'auto',
          'queries': ['AI trainer', 'expert', 'evaluator'], 'locations': ['United States', 'United Kingdom', 'Canada', 'India']}

def setting(name):
    p = os.path.join(ROOT, '.dev.vars')
    v = os.environ.get(name, '')
    if not v and os.path.isfile(p):
        for line in open(p):
            if line.strip().startswith(name + '='): v = line.split('=', 1)[1].strip().strip('"\'')
    return v

# The schema exactly as the Worker creates it (src/db.js), so a fresh database matches.
def schema():
    src = open(os.path.join(ROOT, 'src', 'db.js')).read()
    block = src[src.index('const SCHEMA = ['):src.index('];', src.index('const SCHEMA = ['))]
    return [m.group(1) or m.group(2) for m in re.finditer(r"`(CREATE[^`]*)`|'(CREATE[^']*)'", block)]

def clean(s):
    s = str(s).replace(' ', ' ')
    s = re.sub(r'[ \t]+', ' ', s); s = re.sub(r' *\n *', '\n', s); s = re.sub(r'\n{3,}', '\n\n', s)
    return s.strip()[:20000]

def iso(v):
    try: return time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.strptime(v[:19], '%Y-%m-%dT%H:%M:%S')) if v else None
    except Exception: return None

class SQLite:
    def __init__(self, path): self.db = sqlite3.connect(path)
    def q(self, sql, params=()):
        cur = self.db.execute(sql, params); rows = [dict(zip([c[0] for c in cur.description], r)) for r in cur.fetchall()] if cur.description else []
        self.db.commit(); return rows

class D1:
    def __init__(self):
        self.acct, self.token = setting('CF_ACCOUNT_ID'), setting('CF_API_TOKEN')
        if not (self.acct and self.token): sys.exit('Add CF_ACCOUNT_ID and CF_API_TOKEN to .dev.vars.')
        self.dbid = setting('D1_DATABASE_ID') or self.find()
        print('D1 database:', self.dbid)
    def call(self, method, path, body=None):
        req = urllib.request.Request(f'https://api.cloudflare.com/client/v4/accounts/{self.acct}{path}', data=json.dumps(body).encode() if body else None, method=method,
                                     headers={'Authorization': f'Bearer {self.token}', 'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=60) as r: return json.loads(r.read())
        except urllib.error.HTTPError as e:
            sys.exit(f'Cloudflare API {e.code}: {e.read().decode()[:400]}')
    def find(self):
        r = self.call('GET', '/d1/database?name=he-pulse')
        dbs = [d for d in r.get('result') or [] if d.get('name') == 'he-pulse']
        if not dbs: sys.exit('No D1 database named "he-pulse" in this account. Create it, or set D1_DATABASE_ID.')
        return dbs[0]['uuid']
    def q(self, sql, params=()):
        r = self.call('POST', f'/d1/database/{self.dbid}/query', {'sql': sql, 'params': list(params)})
        if not r.get('success'): sys.exit(f'D1 error: {r.get("errors")}')
        res = r.get('result') or []
        return (res[0].get('results') if res else []) or []

def main():
    if '--sqlite' in sys.argv: db = SQLite(sys.argv[sys.argv.index('--sqlite') + 1])
    elif '--d1' in sys.argv: db = D1()
    else: sys.exit(__doc__)
    data = json.load(open(os.path.join(ROOT, '.local', 'mercor-backfill.json')))
    now = int(time.time() * 1000)

    for s in schema(): db.q(s)
    print('tables ready')

    c = db.q("SELECT id FROM competitors WHERE lower(name) = 'mercor'")
    cid = c[0]['id'] if c else 'mercor'
    if not c: db.q('INSERT INTO competitors (id, name, website, created_at) VALUES (?, ?, ?, ?)', (cid, 'Mercor', 'https://mercor.com', now))
    print('company:', cid, '(existing)' if c else '(added)')

    sr = db.q('SELECT id FROM sources WHERE competitor_id = ? AND url = ?', (cid, LINK))
    sid = sr[0]['id'] if sr else 'src-mercor-linkedin'
    if not sr:
        db.q('INSERT INTO sources (id, competitor_id, url, label, config, next_check_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)',
             (sid, cid, LINK, CONFIG['label'], json.dumps(CONFIG, ensure_ascii=False), now + 7 * 86400000, now))
    print('source:', sid, '(existing)' if sr else '(added)')
    db.q('INSERT OR REPLACE INTO meta (k, v) VALUES (?, ?)', ('liid:mercor-ai', data['company_id']))

    added = updated = 0
    for e in data['listing']:
        jid = str(e['id']); el = data['details'].get(jid)
        if not el: continue
        sal = (el.get('salary') or {}).get('text'); loc = (el.get('location') or {}).get('linkedinText') or (e.get('location') or {}).get('linkedinText')
        content = clean('\n\n'.join(x for x in [el.get('descriptionText'), el.get('employmentType') and f"Employment type: {el['employmentType']}",
                                                 el.get('workplaceType') and f"Workplace: {el['workplaceType']}", sal and f'Salary: {sal}', loc and f'Location: {loc}'] if x))
        h = hashlib.sha256(content.encode()).digest()[:12].hex()
        meta = {'Source': 'LinkedIn (treg)', 'Company': (e.get('company') or {}).get('name') or 'Mercor', 'Easy Apply': e.get('easyApply'),
                'Employment Type': el.get('employmentType'), 'Workplace': el.get('workplaceType'), 'Applicants': el.get('applicants'), 'Salary': sal}
        posted = iso(e.get('postedDate') or el.get('postedDate'))
        row = f'{sid}:{jid}'
        was = db.q('SELECT content_hash FROM jobs WHERE id = ?', (row,))
        if was:
            db.q("""UPDATE jobs SET title = ?, url = ?, location = ?, meta = ?, posted_at = COALESCE(?, posted_at), src_updated = ?, last_seen_at = ?, closed_at = NULL,
                    status = CASE WHEN content_hash IS NULL OR content_hash <> ? THEN 'pending' ELSE status END, content = ?, content_hash = ? WHERE id = ?""",
                 (e['title'], f'https://www.linkedin.com/jobs/view/{jid}', loc, json.dumps(meta), posted, posted, now, h, content, h, row)); updated += 1
        else:
            db.q("""INSERT INTO jobs (id, source_id, competitor_id, ext, title, url, location, meta, posted_at, src_updated, content, content_hash, status, first_seen_at, last_seen_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)""",
                 (row, sid, cid, jid, e['title'], f'https://www.linkedin.com/jobs/view/{jid}', loc, json.dumps(meta), posted, posted, content, h, now, now)); added += 1
    db.q('UPDATE sources SET last_checked_at = ?, next_check_at = ?, last_error = NULL, found = ? WHERE id = ?', (now, now + 7 * 86400000, len(data['details']), sid))
    tot = db.q("SELECT COUNT(*) AS n, SUM(status = 'pending') AS p, SUM(status = 'analysed') AS a FROM jobs WHERE source_id = ?", (sid,))[0]
    print(f'jobs: {added} added, {updated} updated · now {tot["n"]} for Mercor ({tot["p"]} waiting to be read, {tot["a"]} read)')

if __name__ == '__main__':
    main()

"""Backfills a company's current LinkedIn jobs (pulled through treg) into HE Pulse, as its "LinkedIn company" source.

Works like backfill_mercor.py, for any company already in the app. Three steps, so nothing is spent blind:
  --count   company id once (about $0.004), then page 1 per country: how many jobs LinkedIn lists (a few cents)
  --pull    every current job, paged by country, and each job's description: saved to .local/<slug>-backfill.json
            (not committed). About $0.001 a page and $0.001 a description. Re-running reuses descriptions already saved.
  --d1 / --sqlite PATH   loads that file into the database: the company's LinkedIn source (read through treg, checked
            every 7 days from then) and its jobs, as "pending", so the live app reads them with its model key
            (Read selected, Refresh now, or the hourly check) without fetching them from treg again.

Keys from .dev.vars (never committed): TREG_TOKEN; for --d1 also CF_ACCOUNT_ID, CF_API_TOKEN (D1 edit), D1_DATABASE_ID.
Usage: python3 test/backfill_linkedin.py --company turing --slug turingcom --count
       python3 test/backfill_linkedin.py --company turing --slug turingcom --pull
       python3 test/backfill_linkedin.py --company turing --slug turingcom --d1
"""
import hashlib, json, os, sys, time, urllib.parse, urllib.request, importlib.util

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location('bf', os.path.join(ROOT, 'test', 'backfill_mercor.py'))
bf = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(bf)

LOCATIONS = ['United States', 'United Kingdom', 'Canada', 'India']  # as the app's LinkedIn reader (src/boards.js LI_LOCATIONS)
PAGES = 20  # up to 500 jobs per country, as the app
SPENT = {'usd': 0.0, 'calls': 0}

def arg(name):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else None

def treg(endpoint, query):
    token = bf.setting('TREG_TOKEN')
    if not token: sys.exit('Add TREG_TOKEN to .dev.vars.')
    req = urllib.request.Request(f'https://treg.to/call/{endpoint}?{urllib.parse.urlencode(query)}',
                                 headers={'x-treg-token': token, 'x-treg-route-max-cost': '0.05', 'user-agent': 'HE-Pulse backfill'})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                SPENT['calls'] += 1
                micro = r.headers.get('x-treg-cost-micro')
                if micro: SPENT['usd'] += int(micro) / 1e6
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            body = e.read().decode()[:300]
            if e.code in (402, 401): sys.exit(f'treg {e.code}: {body}')
            if attempt == 2: raise RuntimeError(f'treg {e.code}: {body}')
        except Exception as e:
            if attempt == 2: raise
        time.sleep(2 * (attempt + 1))

def company_id(slug):
    r = treg('harvestapi.linkedin.company.profile', {'universalName': slug})
    el = r.get('element') or r
    cid = el.get('id')
    if not cid: sys.exit(f'LinkedIn has no company page "{slug}".')
    return str(cid), el.get('name'), el.get('universalName')

def search(cid, location, page):
    return treg('harvestapi.linkedin.search.jobs', {'companyId': cid, 'location': location, 'sortBy': 'date', 'page': str(page)})

def main():
    company, slug = arg('--company'), arg('--slug')
    if not (company and slug): sys.exit(__doc__)
    path = os.path.join(ROOT, '.local', f'{slug}-backfill.json')
    data = json.load(open(path)) if os.path.isfile(path) else {}

    if '--count' in sys.argv or '--pull' in sys.argv:
        if not data.get('company_id'):
            cid, name, uni = company_id(slug)
            data.update(company_id=cid, company_name=name, slug=slug)
            print(f'LinkedIn company: {name} ({uni}), id {cid}')
        cid = data['company_id']
        if '--count' in sys.argv:
            total = 0
            for loc in LOCATIONS:
                r = search(cid, loc, 1)
                n = (r.get('pagination') or {}).get('totalElements') or 0
                mine = [j for j in r.get('elements') or [] if str((j.get('company') or {}).get('universalName') or slug).lower() == slug]
                print(f'  {loc}: {n} jobs listed (page 1: {len(mine)} of {len(r.get("elements") or [])} are {slug}\'s own)')
                total += n
            print(f'About {total} jobs across {len(LOCATIONS)} countries (some may repeat across countries).')
            print(f'Estimated pull: about ${total / 25 * 0.001 + total * 0.001:.2f} (pages + descriptions). Spent on this count: ${SPENT["usd"]:.3f} in {SPENT["calls"]} calls.')
        else:
            listing = {str(j['id']): j for j in data.get('listing', [])}
            for loc in LOCATIONS:
                for page in range(1, PAGES + 1):
                    r = search(cid, loc, page)
                    els = r.get('elements') or []
                    for j in els:
                        uni = str((j.get('company') or {}).get('universalName') or '').lower()
                        if j.get('id') and (not uni or uni == slug): listing.setdefault(str(j['id']), j)
                    pages = (r.get('pagination') or {}).get('totalPages')
                    if not els or (pages and page >= pages): break
                print(f'  {loc}: {len(listing)} jobs so far')
            data['listing'] = list(listing.values())
            details = data.setdefault('details', {})
            todo = [i for i in listing if i not in details]
            print(f'{len(listing)} jobs; fetching {len(todo)} descriptions')
            for k, jid in enumerate(todo, 1):
                try:
                    el = (treg('harvestapi.linkedin.job.get', {'jobId': jid}) or {}).get('element') or {}
                    if el.get('descriptionText') or el.get('descriptionHtml'): details[jid] = el
                except Exception as e:
                    print(f'  {jid}: {e}')
                if k % 25 == 0:
                    json.dump(data, open(path, 'w')); print(f'  {k}/{len(todo)} · spent ${SPENT["usd"]:.3f}')
            data['pulled_at'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
            json.dump(data, open(path, 'w'))
            print(f'Saved {len(details)} descriptions of {len(listing)} jobs to {path}. Spent ${SPENT["usd"]:.3f} in {SPENT["calls"]} calls.')
        if '--count' in sys.argv: json.dump(data, open(path, 'w'))
        return

    db = bf.SQLite(arg('--sqlite')) if '--sqlite' in sys.argv else bf.D1() if '--d1' in sys.argv else sys.exit(__doc__)
    if not data.get('details'): sys.exit(f'Nothing to load: run --pull first ({path}).')
    link = f'https://www.linkedin.com/company/{slug}'
    config = {'kind': 'linkedin', 'company': link, 'slug': slug, 'label': f'LinkedIn jobs · {slug}', 'noClose': True, 'via': 'treg', 'method': 'treg',
              'queries': ['AI trainer', 'expert', 'evaluator'], 'locations': LOCATIONS}
    now = int(time.time() * 1000)
    for s in bf.schema(): db.q(s)
    c = db.q('SELECT id, name FROM competitors WHERE id = ? OR lower(name) = lower(?)', (company, company))
    if not c: sys.exit(f'No company "{company}" in the database. Add it in the app first.')
    cid, cname = c[0]['id'], c[0]['name']
    print('company:', cname, f'({cid})')
    sr = db.q('SELECT id FROM sources WHERE competitor_id = ? AND url = ?', (cid, link))
    sid = sr[0]['id'] if sr else f'src-{cid}-linkedin'
    if not sr:
        db.q('INSERT INTO sources (id, competitor_id, url, label, config, next_check_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)',
             (sid, cid, link, config['label'], json.dumps(config, ensure_ascii=False), now + 7 * 86400000, now))
    print('source:', sid, '(existing)' if sr else '(added)')
    db.q('INSERT OR REPLACE INTO meta (k, v) VALUES (?, ?)', (f'liid:{slug}', data['company_id']))
    added = updated = 0
    for e in data['listing']:
        jid = str(e['id']); el = data['details'].get(jid)
        if not el: continue
        sal = (el.get('salary') or {}).get('text'); loc = (el.get('location') or {}).get('linkedinText') or (e.get('location') or {}).get('linkedinText')
        content = bf.clean('\n\n'.join(x for x in [el.get('descriptionText'), el.get('employmentType') and f"Employment type: {el['employmentType']}",
                                                    el.get('workplaceType') and f"Workplace: {el['workplaceType']}", sal and f'Salary: {sal}', loc and f'Location: {loc}'] if x))
        h = hashlib.sha256(content.encode()).digest()[:12].hex()
        meta = {'Source': 'LinkedIn (treg)', 'Company': (e.get('company') or {}).get('name') or cname, 'Easy Apply': e.get('easyApply'),
                'Employment Type': el.get('employmentType'), 'Workplace': el.get('workplaceType'), 'Applicants': el.get('applicants'), 'Salary': sal}
        posted = bf.iso(e.get('postedDate') or el.get('postedDate'))
        row = f'{sid}:{jid}'
        was = db.q('SELECT content_hash FROM jobs WHERE id = ?', (row,))
        if was:
            db.q("""UPDATE jobs SET title = ?, url = ?, location = ?, meta = ?, posted_at = COALESCE(?, posted_at), src_updated = ?, last_seen_at = ?, closed_at = NULL,
                    status = CASE WHEN content_hash IS NULL OR content_hash <> ? THEN 'pending' ELSE status END, content = ?, content_hash = ? WHERE id = ?""",
                 (e.get('title'), f'https://www.linkedin.com/jobs/view/{jid}', loc, json.dumps(meta), posted, posted, now, h, content, h, row)); updated += 1
        else:
            db.q("""INSERT INTO jobs (id, source_id, competitor_id, ext, title, url, location, meta, posted_at, src_updated, content, content_hash, status, first_seen_at, last_seen_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)""",
                 (row, sid, cid, jid, e.get('title'), f'https://www.linkedin.com/jobs/view/{jid}', loc, json.dumps(meta), posted, posted, content, h, now, now)); added += 1
    db.q('UPDATE sources SET last_checked_at = ?, next_check_at = ?, last_error = NULL, found = ? WHERE id = ?', (now, now + 7 * 86400000, len(data['details']), sid))
    tot = db.q("SELECT COUNT(*) AS n, SUM(status = 'pending') AS p FROM jobs WHERE source_id = ?", (sid,))[0]
    print(f'jobs: {added} added, {updated} updated · now {tot["n"]} for {cname} on LinkedIn ({tot["p"]} waiting to be read)')

if __name__ == '__main__':
    main()

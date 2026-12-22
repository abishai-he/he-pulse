"""Backfills SpaceXSI's AI tutor postings from SpaceX's public Greenhouse boards (free; no treg, no model key).

For every current posting on the tutors page (Program SpaceXSI, Discipline "Human Data - Tutors", boards spacex and
spacexglobal) it stores the full description and fills the breakdown fields. These postings share one template, so the
fields are read with exact rules from the text (language and CEFR levels, country, contract length, schedule, visa,
required and preferred skills), recorded as "rules on SpaceX's posting text". Postings no longer listed are marked so.

Target: --sqlite PATH, or --d1 (Cloudflare D1, with the keys in .dev.vars; see backfill_mercor.py).
Usage: python3 test/backfill_spacex.py --d1
"""
import hashlib, html, json, os, re, sys, time, urllib.request, importlib.util
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location('bf', os.path.join(ROOT, 'test', 'backfill_mercor.py'))
bf = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(bf)

SRC, CID = 'src-spacexsi-tutors', 'spacexsi'
MODEL = 'rules on SpaceX\'s posting text (backfill)'
UA = {'User-Agent': 'HE-Pulse backfill', 'Accept': 'application/json'}

def get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=60) as r: return json.loads(r.read())

def iso(v):
    if not v: return None
    d = datetime.fromisoformat(v.replace('Z', '+00:00')).astimezone(timezone.utc)
    return d.strftime('%Y-%m-%dT%H:%M:%S.') + f'{d.microsecond // 1000:03d}Z'

def to_text(h):  # the Worker's toText(decode(...)), in Python
    s = html.unescape(h)
    s = re.sub(r'<(script|style)[\s\S]*?</\1>', '', s, flags=re.I)
    s = re.sub(r'<li[^>]*>', '\n• ', s, flags=re.I)
    s = re.sub(r'<(br|/p|/div|/h[1-6]|/li|/ul|/ol|/tr)[^>]*>', '\n', s, flags=re.I)
    return html.unescape(re.sub(r'<[^>]+>', '', s))

def fields(title, text, listed):
    lang = re.search(r'AI Tutor,\s*(\w+)', title).group(1)
    lvl = (re.search(rf'Proficiency in {lang} at CEFR (\w\d)', text) or [None, None])[1]
    engs = re.findall(r'English proficiency at CEFR (\w\d)', text)
    eng, eng_pref = (engs[0] if engs else None), (engs[1] if len(engs) > 1 else None)
    country = (re.search(r'LOCATION:\s*Remote \(([^)]+)\)', text) or [None, None])[1] or listed.replace('Remote, ', '').strip()
    length = (re.search(r'LENGTH OF POSITION:\s*([^(\n]+)', text) or [None, ''])[1].strip() or None
    low = text.lower()
    pref = []
    if re.search(rf'native proficiency in {lang.lower()}', low): pref.append(f'Native {lang}')
    if eng_pref: pref.append(f'English at CEFR {eng_pref}+')
    if 'transcription or audio annotation' in low: pref.append('Transcription or audio annotation')
    if 'translation or localization' in low: pref.append(f'Translation or localization (English–{lang})')
    if 'voice recording' in low: pref.append('Voice recording or voice acting')
    if 'linguistics, phonetics' in low: pref.append('Linguistics, phonetics or speech science')
    specifics = [f'CEFR {lvl}+ {lang}' if lvl else f'{lang} proficiency']
    if 'prosodic' in low or 'prosody' in low: specifics.append('Prosody and accent annotation')
    if 'translate and localize' in low: specifics.append(f'English to {lang} UI localization')
    if 'audio clips' in low or 'speech samples' in low: specifics.append('Multilingual audio and speech labelling')
    schedule = 'Full-time or part-time' if 'full-time or part-time' in low else None
    return {
        'role_kind': 'AI tutor or trainer', 'domain': 'Languages & Linguistics', 'subdomain': lang,
        'modality': ['Audio & speech', 'Text'], 'specifics': specifics,
        'skills_required': [x for x in [lvl and f'{lang} at CEFR {lvl}+', eng and f'English at CEFR {eng}+'] if x],
        'skills_preferred': pref, 'tools': ['Proprietary annotation tools'] if 'proprietary tools' in low else [], 'certifications': [],
        'languages': [{'language': lang, 'level': f'CEFR {lvl}+' if lvl else None}] + ([{'language': 'English', 'level': f'CEFR {eng}+'}] if eng else []),
        'experience': {'min_years': None, 'max_years': None, 'area': None, 'text': 'Preferred: transcription or audio annotation, translation or localization, voice recording, or a linguistics background' if pref else None},
        'education': {'level': 'None stated', 'fields': [], 'required': None, 'text': None},
        'locations': [{'country': country, 'city': None, 'remote': True}],
        'employment': {'type': 'Temporary', 'schedule': schedule, 'length': length, 'hours': 'Standard business hours, local time zone (full-time)' if 'standard business hours' in low else None},
        'pay': {'min': None, 'max': None, 'currency': None, 'interval': None, 'text': 'Not stated (given during recruitment)' if 'compensation will be provided' in low else None},
        'visa_sponsorship': False if 'unable to provide visa sponsorship' in low else None,
        'spec_line': f'{lang} voice and language tutor · CEFR {lvl}+ {lang}, {eng}+ English · Remote, {country} · {length} temporary',
    }

def main():
    db = bf.SQLite(sys.argv[sys.argv.index('--sqlite') + 1]) if '--sqlite' in sys.argv else bf.D1() if '--d1' in sys.argv else sys.exit(__doc__)
    now = int(time.time() * 1000)
    if not db.q('SELECT id FROM sources WHERE id = ?', (SRC,)): sys.exit('The SpaceXSI tutors source is not in this database.')
    md = lambda j: {m['name']: (m['value'] if isinstance(m['value'], list) else [m['value']]) for m in j.get('metadata') or []}
    current = {}
    for b in ('spacex', 'spacexglobal'):
        for j in get(f'https://boards-api.greenhouse.io/v1/boards/{b}/jobs')['jobs']:
            m = md(j)
            if 'SpaceXSI' in (m.get('Program') or []) and any(re.search(r'\btutors\b', str(v), re.I) for v in m.get('Discipline') or []):
                current[f'{b}:{j["id"]}'] = (b, j)
    print('tutor postings on Greenhouse now:', len(current))
    filled = added = 0
    for ext, (b, j) in current.items():
        d = get(f'https://boards-api.greenhouse.io/v1/boards/{b}/jobs/{j["id"]}')
        depts = [x['name'] for x in d.get('departments') or [] if x.get('name')]
        content = bf.clean('\n\n'.join(x for x in [to_text(d.get('content') or ''), depts and f'Department: {", ".join(depts)}'] if x))
        h = hashlib.sha256(content.encode()).digest()[:12].hex()
        f = fields(j['title'], content, j['location']['name'])
        meta = {m['name']: m['value'] for m in j.get('metadata') or []}
        row, posted, upd = f'{SRC}:{ext}', iso(j.get('first_published')) or iso(j.get('updated_at')), iso(j.get('updated_at'))
        vals = (j['title'].strip(), j['absolute_url'], j['location']['name'], json.dumps(meta), posted, upd, content, h, json.dumps(f), f['domain'], f['role_kind'], MODEL, now, now)
        if db.q('SELECT id FROM jobs WHERE id = ?', (row,)):
            db.q("""UPDATE jobs SET title = ?, url = ?, location = ?, meta = ?, posted_at = ?, src_updated = ?, content = ?, content_hash = ?, fields = ?, domain = ?,
                    role_kind = ?, model = ?, analysed_at = ?, last_seen_at = ?, status = 'analysed', error = NULL, closed_at = NULL WHERE id = ?""", vals + (row,)); filled += 1
        else:
            db.q("""INSERT INTO jobs (title, url, location, meta, posted_at, src_updated, content, content_hash, fields, domain, role_kind, model, analysed_at, last_seen_at,
                    id, source_id, competitor_id, ext, status, first_seen_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'analysed', ?)""",
                 vals + (row, SRC, CID, ext, now)); added += 1
        print(f'  {ext}: {f["spec_line"]}')
    gone = [r['id'] for r in db.q('SELECT id, ext FROM jobs WHERE source_id = ? AND closed_at IS NULL', (SRC,)) if r['id'].split(':', 1)[1] not in current]
    for r in gone: db.q('UPDATE jobs SET closed_at = ? WHERE id = ?', (now, r))
    db.q('UPDATE sources SET last_checked_at = ?, next_check_at = ?, last_error = NULL, found = ? WHERE id = ?', (now, now + 7 * 86400000, len(current), SRC))
    tot = db.q("SELECT SUM(closed_at IS NULL) AS open, SUM(closed_at IS NOT NULL) AS closed, SUM(status = 'analysed' AND closed_at IS NULL) AS read FROM jobs WHERE source_id = ?", (SRC,))[0]
    print(f'filled {filled}, added {added}, marked no longer listed {len(gone)} · now {tot["open"]} open ({tot["read"]} read), {tot["closed"]} no longer listed')

if __name__ == '__main__':
    main()

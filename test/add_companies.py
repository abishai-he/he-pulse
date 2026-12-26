"""Adds companies and their job sources to HE Pulse's database (Milestone 1: coverage).

Each company gets its public job board (Greenhouse or Ashby: free; the app reads it on the next page load or hourly
check) and, with --linkedin, its LinkedIn company page (read through treg, paid per call). Signal watches and logos
are added by the app itself. Re-running is safe: existing companies and sources are kept.

Target: --sqlite PATH, or --d1 (Cloudflare D1, keys in .dev.vars; see backfill_mercor.py).
Usage: python3 test/add_companies.py --d1 [--linkedin]
"""
import json, os, sys, time, importlib.util

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location('bf', os.path.join(ROOT, 'test', 'backfill_mercor.py'))
bf = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(bf)

# Checked on 26 Dec 2026: boards answer through their public APIs; LinkedIn pages from search (watch same-name companies).
COMPANIES = [
    # id, name, website, board kind, board, LinkedIn slug
    ('scale-ai', 'Scale AI', 'https://scale.com', 'greenhouse', 'scaleai', 'scaleai'),
    ('turing', 'Turing', 'https://www.turing.com', 'greenhouse', 'turing', 'turingcom'),
    ('toloka', 'Toloka', 'https://toloka.ai', 'greenhouse', 'toloka', 'toloka'),
    ('afterquery', 'AfterQuery', 'https://afterquery.com', 'ashby', 'afterquery', 'afterquery'),
    ('handshake', 'Handshake', 'https://joinhandshake.com', 'ashby', 'handshake', 'team-handshake'),
    ('labelbox', 'Labelbox', 'https://labelbox.com', 'greenhouse', 'labelbox', 'labelbox'),
    ('invisible', 'Invisible Technologies', 'https://invisibletech.ai', 'greenhouse', 'invisibletech', 'invisible-technologies-inc-'),
    ('micro1', 'micro1', 'https://micro1.ai', None, None, 'micro1'),
]
BOARD_URL = {'greenhouse': 'https://job-boards.greenhouse.io/{b}', 'ashby': 'https://jobs.ashbyhq.com/{b}'}
BOARD_LABEL = {'greenhouse': 'Greenhouse · {b}', 'ashby': 'Ashby · {b}'}

def linkedin_config(slug):
    return {'kind': 'linkedin', 'company': f'https://www.linkedin.com/company/{slug}', 'slug': slug, 'label': f'LinkedIn jobs · {slug}', 'noClose': True,
            'via': 'auto', 'queries': ['AI trainer', 'expert', 'evaluator'], 'locations': ['United States', 'United Kingdom', 'Canada', 'India']}

def main():
    db = bf.SQLite(sys.argv[sys.argv.index('--sqlite') + 1]) if '--sqlite' in sys.argv else bf.D1() if '--d1' in sys.argv else sys.exit(__doc__)
    with_li = '--linkedin' in sys.argv
    for s in bf.schema(): db.q(s)
    now = int(time.time() * 1000)
    for cid, name, site, kind, board, slug in COMPANIES:
        ex = db.q('SELECT id FROM competitors WHERE id = ? OR lower(name) = lower(?)', (cid, name))
        if ex: cid = ex[0]['id']
        else: db.q('INSERT INTO competitors (id, name, website, created_at) VALUES (?, ?, ?, ?)', (cid, name, site, now))
        added = []
        srcs = []
        if kind: srcs.append((f'src-{cid}-{kind}', BOARD_URL[kind].format(b=board), BOARD_LABEL[kind].format(b=board), {'kind': kind, 'boards': [board], 'filters': {}, 'label': BOARD_LABEL[kind].format(b=board)}))
        if with_li: srcs.append((f'src-{cid}-linkedin', f'https://www.linkedin.com/company/{slug}', f'LinkedIn jobs · {slug}', linkedin_config(slug)))
        for sid, url, label, cfg in srcs:
            if not db.q('SELECT id FROM sources WHERE competitor_id = ? AND url = ?', (cid, url)):
                # next_check_at now and never checked: the app reads it on the next page load or hourly check
                db.q('INSERT INTO sources (id, competitor_id, url, label, config, next_check_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)', (sid, cid, url, label, json.dumps(cfg, ensure_ascii=False), now, now))
                added.append(label)
        print(f'{name}: {"existing" if ex else "added"} · sources added: {", ".join(added) or "none"}')
    print('companies now:', [r['name'] for r in db.q('SELECT name FROM competitors ORDER BY created_at')])

if __name__ == '__main__':
    main()

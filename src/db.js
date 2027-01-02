import { defaultWatches } from './signals.js';

// Storage in Cloudflare D1 (binding DB). Tables are created on first use, so there is no migration step.
//   competitors  one row per competitor
//   sources      job-board links watched for a competitor, checked every `every_days` days (7)
//   jobs         one row per posting: listing fields, the description, and the fields read from it

const SCHEMA = [
  'CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)',
  'CREATE TABLE IF NOT EXISTS competitors (id TEXT PRIMARY KEY, name TEXT NOT NULL, website TEXT, created_at INTEGER NOT NULL)',
  `CREATE TABLE IF NOT EXISTS sources (id TEXT PRIMARY KEY, competitor_id TEXT NOT NULL, url TEXT NOT NULL, label TEXT, config TEXT NOT NULL,
     status TEXT NOT NULL DEFAULT 'watching', every_days INTEGER NOT NULL DEFAULT 7, last_checked_at INTEGER, next_check_at INTEGER,
     last_error TEXT, found INTEGER, created_at INTEGER NOT NULL, UNIQUE (competitor_id, url))`,
  `CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, source_id TEXT NOT NULL, competitor_id TEXT NOT NULL, ext TEXT NOT NULL,
     title TEXT, url TEXT, location TEXT, meta TEXT, posted_at TEXT, src_updated TEXT, content TEXT, content_hash TEXT,
     status TEXT NOT NULL DEFAULT 'pending', fields TEXT, domain TEXT, role_kind TEXT, model TEXT, analysed_at INTEGER, error TEXT,
     first_seen_at INTEGER NOT NULL, last_seen_at INTEGER NOT NULL, closed_at INTEGER)`,
  'CREATE INDEX IF NOT EXISTS jobs_comp ON jobs(competitor_id, posted_at)',
  'CREATE INDEX IF NOT EXISTS jobs_source ON jobs(source_id)',
  'CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status)',
  'CREATE INDEX IF NOT EXISTS jobs_domain ON jobs(domain)',
  'CREATE INDEX IF NOT EXISTS sources_due ON sources(status, next_check_at)',
  // Signals (src/signals.js): what each company watches, and what was found
  `CREATE TABLE IF NOT EXISTS signal_watches (id TEXT PRIMARY KEY, competitor_id TEXT NOT NULL, kind TEXT NOT NULL, target TEXT NOT NULL, label TEXT,
     status TEXT NOT NULL DEFAULT 'watching', last_checked_at INTEGER, next_check_at INTEGER, last_error TEXT, found INTEGER, snapshot TEXT,
     created_at INTEGER NOT NULL, UNIQUE (competitor_id, kind, target))`,
  `CREATE TABLE IF NOT EXISTS signals (id TEXT PRIMARY KEY, competitor_id TEXT NOT NULL, watch_id TEXT, kind TEXT, type TEXT, title TEXT, text TEXT,
     url TEXT, author TEXT, published_at TEXT, found_at INTEGER NOT NULL)`,
  'CREATE INDEX IF NOT EXISTS signals_comp ON signals(competitor_id, published_at)',
  'CREATE INDEX IF NOT EXISTS watches_due ON signal_watches(status, next_check_at)',
  // One row per check of a watch (since 28 Dec 2026): when it ran, what it found, what it cost, and Grok's raw answer.
  `CREATE TABLE IF NOT EXISTS signal_checks (id TEXT PRIMARY KEY, watch_id TEXT NOT NULL, competitor_id TEXT NOT NULL, kind TEXT, checked_at INTEGER NOT NULL,
     found INTEGER, added INTEGER, dropped INTEGER, cost REAL, usage TEXT, error TEXT, raw TEXT)`,
  'CREATE INDEX IF NOT EXISTS checks_comp ON signal_checks(competitor_id, checked_at)',
];

// The first source, added at the user's request on 21 Dec 2026: SpaceXSI's AI tutor roles. Added once; deleting it keeps it deleted.
const SEED = {
  competitor: { id: 'spacexsi', name: 'SpaceXSI', website: 'https://www.spacex.com' },
  source: { id: 'src-spacexsi-tutors', url: 'https://www.spacex.com/careers/jobs?programs=SpaceXSI&disciplines=Tutors' },
};

let ready = null; // once per Worker instance
export function ensure(env, parseSource) {
  return (ready ??= (async () => {
    const db = env.DB;
    await db.batch(SCHEMA.map((q) => db.prepare(q)));
    const seeded = await db.prepare("SELECT v FROM meta WHERE k = 'seeded'").first();
    if (!seeded) {
      const now = Date.now(), c = SEED.competitor, s = SEED.source, p = parseSource(s.url);
      await db.batch([
        db.prepare('INSERT OR IGNORE INTO competitors (id, name, website, created_at) VALUES (?1, ?2, ?3, ?4)').bind(c.id, c.name, c.website, now),
        db.prepare('INSERT OR IGNORE INTO sources (id, competitor_id, url, label, config, next_check_at, created_at) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?6)')
          .bind(s.id, c.id, s.url, p.label, JSON.stringify(p), now),
        db.prepare("INSERT INTO meta (k, v) VALUES ('seeded', ?1)").bind(String(now)),
      ]);
    }
    // Columns added after the first release (ALTER fails harmlessly once the column exists)
    for (const q of ['ALTER TABLE competitors ADD COLUMN logo TEXT', 'ALTER TABLE competitors ADD COLUMN logo_checked_at INTEGER', 'ALTER TABLE signal_watches ADD COLUMN last_cost REAL', 'ALTER TABLE signals ADD COLUMN check_id TEXT', 'ALTER TABLE signals ADD COLUMN last_seen_at INTEGER', 'ALTER TABLE signals ADD COLUMN date_source TEXT', 'ALTER TABLE signals ADD COLUMN event TEXT']) { try { await db.prepare(q).run(); } catch {} }
    await addDefaultWatches(env);
  })().catch((e) => { ready = null; throw e; }));
}

// Each company gets the default signal watches once (news and papers by name, funding by domain). Removing them keeps them removed.
export async function addDefaultWatches(env) {
  const db = env.DB, now = Date.now();
  const todo = (await db.prepare("SELECT * FROM competitors WHERE id NOT IN (SELECT substr(k, 13) FROM meta WHERE k LIKE 'sigdefaults:%')").all()).results;
  for (const c of todo) {
    const stmts = defaultWatches(c).map((w) => db.prepare('INSERT OR IGNORE INTO signal_watches (id, competitor_id, kind, target, label, next_check_at, created_at) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?6)')
      .bind(`w-${crypto.randomUUID().slice(0, 8)}`, c.id, w.kind, w.target, w.label, now));
    stmts.push(db.prepare('INSERT OR REPLACE INTO meta (k, v) VALUES (?1, ?2)').bind(`sigdefaults:${c.id}`, String(now)));
    stmts.push(db.prepare('INSERT OR REPLACE INTO meta (k, v) VALUES (?1, ?2)').bind(`siggrok:${c.id}`, String(now)));
    await db.batch(stmts);
  }
  // Added 28 Dec 2026: the live news watch (Grok) for companies that got their defaults before it existed. Once per company.
  const old = (await db.prepare("SELECT * FROM competitors WHERE id NOT IN (SELECT substr(k, 9) FROM meta WHERE k LIKE 'siggrok:%')").all()).results;
  for (const c of old) await db.batch([
    // paused where the company's other watches are all paused (companies not being read yet), watching otherwise
    db.prepare(`INSERT OR IGNORE INTO signal_watches (id, competitor_id, kind, target, label, status, next_check_at, created_at)
      VALUES (?1, ?2, 'grok_news', ?3, ?3, CASE WHEN EXISTS (SELECT 1 FROM signal_watches WHERE competitor_id = ?2 AND status = 'watching') OR NOT EXISTS (SELECT 1 FROM signal_watches WHERE competitor_id = ?2) THEN 'watching' ELSE 'paused' END, ?4, ?4)`)
      .bind(`w-${crypto.randomUUID().slice(0, 8)}`, c.id, c.name, now),
    db.prepare('INSERT OR REPLACE INTO meta (k, v) VALUES (?1, ?2)').bind(`siggrok:${c.id}`, String(now)),
  ]);
}

const j = (t, d = null) => { try { return t ? JSON.parse(t) : d; } catch { return d; } };

export async function loadState(env) {
  const db = env.DB;
  const [c, s, jb, rn, wt, sg, ck] = await db.batch([
    db.prepare('SELECT * FROM competitors ORDER BY created_at'),
    db.prepare('SELECT * FROM sources ORDER BY created_at'),
    db.prepare(`SELECT id, source_id, competitor_id, title, url, location, meta, posted_at, status, fields, domain, role_kind, model, analysed_at, error,
      first_seen_at, last_seen_at, closed_at FROM jobs ORDER BY posted_at DESC LIMIT 5000`),
    db.prepare("SELECT k, v FROM meta WHERE k LIKE 'run:%'"),
    db.prepare('SELECT id, competitor_id, kind, target, label, status, last_checked_at, next_check_at, last_error, found, last_cost, created_at FROM signal_watches ORDER BY created_at'),
    db.prepare('SELECT * FROM signals ORDER BY COALESCE(published_at, datetime(found_at / 1000, \'unixepoch\')) DESC LIMIT 3000'),
    db.prepare('SELECT id, watch_id, competitor_id, kind, checked_at, found, added, dropped, cost, usage, error, raw IS NOT NULL AS has_raw FROM signal_checks ORDER BY checked_at DESC LIMIT 300'),
  ]);
  const runs = Object.fromEntries(rn.results.map((r) => [r.k.slice(4), j(r.v, {})]));
  return {
    competitors: c.results,
    sources: s.results.map((x) => ({ ...x, config: j(x.config, {}), run: runs[x.id] ? { startedAt: runs[x.id].startedAt } : null })),
    jobs: jb.results.map((x) => ({ ...x, meta: j(x.meta, {}), fields: j(x.fields) })),
    watches: wt.results,
    signals: sg.results,
    checks: ck.results.map((x) => ({ ...x, usage: j(x.usage) })),
  };
}

export const getSource = async (env, id) => {
  const r = await env.DB.prepare('SELECT * FROM sources WHERE id = ?1').bind(id).first();
  return r ? { ...r, config: j(r.config, {}) } : null;
};

export async function hash(text) {
  const d = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(String(text || '')));
  return [...new Uint8Array(d)].slice(0, 12).map((b) => b.toString(16).padStart(2, '0')).join('');
}

// Saves a fresh listing for a source: new postings are added as pending; postings whose board date changed go back to
// pending; postings no longer listed are marked closed (kept, with the date). Returns the counts.
export async function saveListing(env, src, list) {
  const db = env.DB, now = Date.now();
  // A board that suddenly shows nothing (an outage, or a change in how it lists jobs) shouldn't close every posting at once:
  // the first empty result keeps the postings open and is reported; a second empty result in a row closes them.
  if (!list.length && ((src.found ?? 0) > 0 || src.config?.noClose)) {
    await db.prepare('UPDATE sources SET last_checked_at = ?2, next_check_at = ?2 + 86400000, found = 0, last_error = ?3 WHERE id = ?1')
      .bind(src.id, now, 'No postings were found this time. The earlier postings are kept open until the next check confirms it.').run();
    return { found: 0, added: 0, changed: 0, reopened: 0, closed: 0, pending: 0, held: true };
  }
  const old = (await db.prepare('SELECT id, ext, src_updated, closed_at FROM jobs WHERE source_id = ?1').bind(src.id).all()).results;
  const byExt = new Map(old.map((r) => [r.ext, r]));
  const stmts = [];
  let added = 0, changed = 0, reopened = 0;
  for (const x of list) {
    const id = `${src.id}:${x.ext}`, was = byExt.get(x.ext);
    const content = x.content ?? null, h = content ? await hash(content) : null;
    if (!was) {
      added++;
      stmts.push(db.prepare(`INSERT INTO jobs (id, source_id, competitor_id, ext, title, url, location, meta, posted_at, src_updated, content, content_hash, status, first_seen_at, last_seen_at)
        VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, ?12, 'pending', ?13, ?13)`)
        .bind(id, src.id, src.competitor_id, x.ext, x.title, x.url, x.location, JSON.stringify(x.meta || {}), x.posted_at || new Date(now).toISOString(), x.updated, content, h, now));
      continue;
    }
    byExt.delete(x.ext);
    const isChanged = (x.updated || '') !== (was.src_updated || '');
    if (isChanged) changed++;
    if (was.closed_at) reopened++;
    // A changed posting is read again only if its description changed (checked when it is fetched, or here for Ashby/Lever).
    stmts.push(db.prepare(`UPDATE jobs SET title = ?2, url = ?3, location = ?4, meta = ?5, posted_at = COALESCE(?6, posted_at), src_updated = ?7, last_seen_at = ?8, closed_at = NULL,
        status = CASE WHEN ?9 = 1 AND (?10 IS NULL OR content_hash IS NULL OR content_hash <> ?10) THEN 'pending' ELSE status END,
        content = CASE WHEN ?10 IS NOT NULL THEN ?11 ELSE content END
      WHERE id = ?1`)
      .bind(was.id, x.title, x.url, x.location, JSON.stringify(x.meta || {}), x.posted_at, x.updated, now, isChanged ? 1 : 0, h, content));
  }
  let closed = 0;
  if (!src.config?.noClose) for (const r of byExt.values()) if (!r.closed_at) { closed++; stmts.push(db.prepare('UPDATE jobs SET closed_at = ?2 WHERE id = ?1').bind(r.id, now)); }
  stmts.push(db.prepare('UPDATE sources SET last_checked_at = ?2, next_check_at = ?2 + every_days * 86400000, last_error = NULL, found = ?3 WHERE id = ?1').bind(src.id, now, list.length));
  for (let i = 0; i < stmts.length; i += 100) await db.batch(stmts.slice(i, i + 100));
  const pending = (await db.prepare("SELECT COUNT(*) AS n FROM jobs WHERE source_id = ?1 AND status = 'pending' AND closed_at IS NULL").bind(src.id).first())?.n ?? 0;
  return { found: list.length, added, changed, reopened, closed, pending };
}

export const sourceFailed = (env, id, msg) =>
  env.DB.prepare('UPDATE sources SET last_checked_at = ?2, next_check_at = ?2 + 86400000, last_error = ?3 WHERE id = ?1').bind(id, Date.now(), String(msg).slice(0, 300)).run();

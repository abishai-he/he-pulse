// HE Pulse: hiring intelligence on AI training companies. Watches their job boards, reads every posting, and breaks the
// AI tutor and trainer roles down by domain, skills, experience, education, location and specifics.
// Settings (Cloudflare dashboard): APP_PASSWORD (sign-in), OPENROUTER_API_KEY (reading postings), EXA_API_KEY (Mercor via Exa), APIFY_TOKEN (LinkedIn job posts), TREG_TOKEN (signals). D1 binding DB.

import { gate } from './auth.js';
import { parseSource, readMethods, listJobs, fetchJob, BoardError, linkedinStart, linkedinCollect, useTreg } from './boards.js';
import { analyseJob, MODEL, DOMAINS, RULES_V } from './analyse.js';
import { ensure, loadState, getSource, saveListing, sourceFailed, hash, addDefaultWatches } from './db.js';
import { checkWatch, checkWatchNow, KINDS, SignalError } from './signals.js';
import { fetchLogo } from './logo.js';

const PARALLEL = 5, BUDGET_MS = 25000; // postings read at once, and no new one started after 25 s in a request
const BATCH = 10; // postings read per request: each is up to 2 outgoing calls (description + model), inside the free plan's 50
const DUE_PER_RUN = 2; // sources refreshed per scheduled run

const json = (body, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' } });
const err = (e) => json({ error: String(e?.message || e).slice(0, 300) }, e?.status && e.status < 600 ? e.status : 500);
const id = (p) => `${p}-${crypto.randomUUID().slice(0, 8)}`;
const clip = (v, n) => (typeof v === 'string' ? v.trim().slice(0, n) : '');

// Re-reads a source's listing and saves it. LinkedIn sources run on Apify for minutes: the first call starts the run and
// returns { running: true }; later calls (the page checks back, and the hourly schedule) collect it when it has finished.
const RUN_KEY = (id) => `run:${id}`;
async function refreshSource(env, src) {
  try {
    if (src.config.kind === 'linkedin' && !useTreg(src.config, env)) {
      const db = env.DB, row = await db.prepare('SELECT v FROM meta WHERE k = ?1').bind(RUN_KEY(src.id)).first();
      if (!row) {
        const run = await linkedinStart(src.config, env, !src.last_checked_at);
        await db.prepare('INSERT OR REPLACE INTO meta (k, v) VALUES (?1, ?2)').bind(RUN_KEY(src.id), JSON.stringify(run)).run();
        return { running: true, started: true };
      }
      const run = JSON.parse(row.v);
      let got;
      try { got = await linkedinCollect(src.config, env, run); }
      catch (e) { await db.prepare('DELETE FROM meta WHERE k = ?1').bind(RUN_KEY(src.id)).run(); throw e; }
      if (!got.done) return { running: true, status: got.status, minutes: Math.round((Date.now() - run.startedAt) / 6e4) };
      await db.prepare('DELETE FROM meta WHERE k = ?1').bind(RUN_KEY(src.id)).run();
      return { ...(await saveListing(env, src, got.list)), dropped: got.dropped, cost: got.cost };
    }
    const list = await listJobs(src.config, env);
    const saved = await saveListing(env, { ...src, config: useTreg(src.config, env) ? { ...src.config, noClose: false } : src.config }, list);
    return { ...saved, ...(list.cost != null ? { cost: list.cost } : {}), ...(list.total != null ? { total: list.total } : {}) };
  } catch (e) {
    await sourceFailed(env, src.id, e?.message || e);
    throw e;
  }
}

const currentRules = (f) => { try { return JSON.parse(f)?.rules_v === RULES_V; } catch { return false; } };
// What the model is told about a board whose postings are all contributor work (so none is taken for a staff job).
const boardContext = (cfg) => cfg.kind === 'handshake' || cfg.from === 'handshake' ? 'Handshake AI opportunities: every posting is a paid, project-based contributor opportunity on Handshake\'s AI data work (Handshake AI Fellowship).'
  : cfg.kind === 'surge' || cfg.from === 'surge' ? 'Surge AI workforce: every posting is a paid, remote expert contractor role training and evaluating frontier AI models for Surge\'s clients (AI labs).'
  : cfg.kind === 'exa' && cfg.site === 'work.mercor.com' ? 'Mercor expert marketplace: every posting is a paid expert or contractor opportunity doing AI data work for Mercor\'s clients.' : null;

// Reads up to BATCH pending postings (optionally for one source): fetches the description if needed, skips the model
// when the description is unchanged since it was last read, and saves the fields.
async function processPending(env, sourceId = null, limit = BATCH, ids = null) {
  const db = env.DB;
  const ph = ids ? ids.map((_, i) => `?${i + 1}`).join(', ') : '';
  const q = ids ? db.prepare(`SELECT * FROM jobs WHERE status = 'pending' AND id IN (${ph})`).bind(...ids)
    : sourceId
    ? db.prepare("SELECT * FROM jobs WHERE status = 'pending' AND closed_at IS NULL AND source_id = ?1 ORDER BY posted_at DESC LIMIT ?2").bind(sourceId, limit)
    : db.prepare("SELECT * FROM jobs WHERE status = 'pending' AND closed_at IS NULL ORDER BY posted_at DESC LIMIT ?1").bind(limit);
  const rows = (await q.all()).results;
  const srcs = new Map();
  let done = 0, failed = 0, skipped = 0;
  // 5 postings at a time; no new one is started after BUDGET_MS, so a request returns promptly and the rest stay waiting.
  const t0 = Date.now(), queue = [...rows];
  const worker = async () => { while (queue.length && Date.now() - t0 < BUDGET_MS) await readOne(queue.shift()); };
  const readOne = async (r) => {
    try {
      if (!srcs.has(r.source_id)) srcs.set(r.source_id, getSource(env, r.source_id));
      const src = await srcs.get(r.source_id);
      if (!src) { await db.prepare('DELETE FROM jobs WHERE id = ?1').bind(r.id).run(); return; }
      let content = r.content, h = r.content_hash;
      // Greenhouse and LinkedIn-through-treg descriptions are fetched per posting; LinkedIn-through-Apify ones came with the listing
      const fresh = src.config.kind === 'linkedin' && r.content ? null : await fetchJob(src.config, r.ext, env);
      if (fresh !== null) {
        const nh = await hash(fresh);
        if (nh === h && r.fields && currentRules(r.fields)) { // same description, read under the current rules: keep the fields
          await db.prepare("UPDATE jobs SET status = 'analysed', error = NULL WHERE id = ?1").bind(r.id).run();
          skipped++; return;
        }
        content = fresh; h = nh;
      }
      if (!content) throw new Error('The posting has no description.');
      let meta = {}; try { meta = JSON.parse(r.meta || '{}'); } catch {}
      const a = await analyseJob(env, { title: r.title, location: r.location, meta, content, context: boardContext(src.config) });
      await db.prepare("UPDATE jobs SET content = ?2, content_hash = ?3, status = 'analysed', fields = ?4, domain = ?5, role_kind = ?6, model = ?7, analysed_at = ?8, error = NULL WHERE id = ?1")
        .bind(r.id, content, h, JSON.stringify(a.fields), a.fields.domain, a.fields.role_kind, a.model, Date.now()).run();
      done++;
    } catch (e) {
      failed++;
      await db.prepare("UPDATE jobs SET status = 'failed', error = ?2 WHERE id = ?1").bind(r.id, String(e?.message || e).slice(0, 300)).run();
    }
  };
  await Promise.all(Array.from({ length: Math.min(PARALLEL, rows.length) }, worker));
  if (ids) return { done, skipped, failed, pending: queue.length, left: queue.map((r) => r.id) };
  const left = sourceId
    ? await db.prepare("SELECT COUNT(*) AS n FROM jobs WHERE status = 'pending' AND closed_at IS NULL AND source_id = ?1").bind(sourceId).first()
    : await db.prepare("SELECT COUNT(*) AS n FROM jobs WHERE status = 'pending' AND closed_at IS NULL").first();
  return { done, skipped, failed, pending: left?.n ?? 0 };
}

// Without a model key, descriptions are still fetched and saved, so they can be opened; the postings stay waiting to be read.
// Only postings whose description isn't fetched yet are touched (Ashby, Lever and Exa listings come with theirs).
async function fetchPending(env, sourceId = null, limit = BATCH, ids = null) {
  const db = env.DB;
  const where = "status = 'pending' AND closed_at IS NULL AND content IS NULL" + (sourceId ? ' AND source_id = ?1' : '');
  const rows = ids ? (await db.prepare(`SELECT * FROM jobs WHERE id IN (${ids.map((_, i) => `?${i + 1}`).join(', ')})`).bind(...ids).all()).results // chosen postings: fetched again
    : (await (sourceId ? db.prepare(`SELECT * FROM jobs WHERE ${where} ORDER BY posted_at DESC LIMIT ?2`).bind(sourceId, limit) : db.prepare(`SELECT * FROM jobs WHERE ${where} ORDER BY posted_at DESC LIMIT ?1`).bind(limit)).all()).results;
  const srcs = new Map();
  let fetched = 0, failed = 0, none = 0;
  for (const r of rows) {
    try {
      if (!srcs.has(r.source_id)) srcs.set(r.source_id, await getSource(env, r.source_id));
      const src = srcs.get(r.source_id);
      const text = src ? await fetchJob(src.config, r.ext, env) : null;
      if (!text) { none++; if (!r.content) await db.prepare("UPDATE jobs SET content = '' WHERE id = ?1").bind(r.id).run(); continue; } // nothing to fetch (the listing carries it): don't ask again
      await db.prepare('UPDATE jobs SET content = ?2, content_hash = ?3, error = NULL WHERE id = ?1').bind(r.id, text, await hash(text)).run();
      fetched++;
    } catch (e) {
      failed++;
      await db.prepare("UPDATE jobs SET status = 'failed', error = ?2 WHERE id = ?1").bind(r.id, String(e?.message || e).slice(0, 300)).run();
    }
  }
  if (ids) return { fetchOnly: true, done: fetched, skipped: none, failed, pending: 0 };
  const left = await (sourceId ? db.prepare(`SELECT COUNT(*) AS n FROM jobs WHERE ${where}`).bind(sourceId) : db.prepare(`SELECT COUNT(*) AS n FROM jobs WHERE ${where}`)).first();
  return { fetchOnly: true, done: fetched, skipped: none, failed, pending: left?.n ?? 0 };
}

// Fetches a company's logo from its website and stores it (or records that none was found).
async function saveLogo(env, id, website) {
  const got = await fetchLogo(website);
  await env.DB.prepare('UPDATE competitors SET logo = COALESCE(?2, logo), logo_checked_at = ?3 WHERE id = ?1').bind(id, got?.logo ?? null, Date.now()).run();
  return got?.logo ?? null;
}

async function body(request) {
  try { return await request.json(); } catch { throw new BoardError('The body must be JSON.', 400); }
}

async function api(request, env, url) {
  const p = url.pathname, m = request.method;
  if (p === '/api/ping') return json({ ok: true, model: MODEL, ready: !!env.OPENROUTER_API_KEY, exa: !!env.EXA_API_KEY, apify: !!env.APIFY_TOKEN, treg: !!env.TREG_TOKEN, xai: !!env.XAI_API_KEY, db: !!env.DB, domains: DOMAINS });
  const origin = request.headers.get('origin');
  if (origin && origin !== url.origin) return json({ error: 'Not allowed from this site.' }, 403);
  if (!env.DB) return json({ error: 'No database is connected (D1 binding DB).' }, 503);
  await ensure(env, parseSource);
  const db = env.DB;
  let r;

  if (p === '/api/state') return m === 'GET' ? json({ ...(await loadState(env).then((st) => ({ ...st, sources: st.sources.map((x) => ({ ...x, methods: readMethods(x.url) })) }))), ready: !!env.OPENROUTER_API_KEY, exa: !!env.EXA_API_KEY, apify: !!env.APIFY_TOKEN, treg: !!env.TREG_TOKEN, xai: !!env.XAI_API_KEY, kinds: KINDS }) : json({ error: 'Use GET.' }, 405);

  // Competitors
  if (p === '/api/competitors' && m === 'POST') {
    const b = await body(request);
    const name = clip(b?.name, 80);
    if (!name) throw new BoardError('Give the company a name.');
    let website = clip(b?.website, 300) || null;
    if (website && !/^https?:\/\//i.test(website)) website = `https://${website}`;
    const dupe = await db.prepare('SELECT id FROM competitors WHERE lower(name) = lower(?1)').bind(name).first();
    if (dupe) throw new BoardError(`${name} is already on the list.`, 409);
    const c = { id: id('c'), name, website, created_at: Date.now() };
    await db.prepare('INSERT INTO competitors (id, name, website, created_at) VALUES (?1, ?2, ?3, ?4)').bind(c.id, c.name, c.website, c.created_at).run();
    await addDefaultWatches(env);
    if (website) await saveLogo(env, c.id, website).then((l) => { c.logo = l; }).catch(() => {});
    return json({ competitor: c });
  }
  if ((r = p.match(/^\/api\/competitors\/([\w-]{1,60})\/logo$/)) && m === 'POST') {
    const c = await db.prepare('SELECT * FROM competitors WHERE id = ?1').bind(r[1]).first();
    if (!c) return json({ error: 'No such company.' }, 404);
    if (!c.website) return json({ logo: null, error: 'This company has no website to take a logo from.' });
    return json({ logo: await saveLogo(env, c.id, c.website) });
  }
  if ((r = p.match(/^\/api\/competitors\/([\w-]{1,60})$/)) && m === 'DELETE') {
    await db.batch([
      db.prepare('DELETE FROM jobs WHERE competitor_id = ?1').bind(r[1]),
      db.prepare('DELETE FROM sources WHERE competitor_id = ?1').bind(r[1]),
      db.prepare('DELETE FROM competitors WHERE id = ?1').bind(r[1]),
      db.prepare('DELETE FROM signals WHERE competitor_id = ?1').bind(r[1]),
      db.prepare('DELETE FROM signal_watches WHERE competitor_id = ?1').bind(r[1]),
      db.prepare("DELETE FROM meta WHERE k LIKE 'run:%' AND substr(k, 5) NOT IN (SELECT id FROM sources)"),
    ]);
    return json({ deleted: r[1] });
  }

  // Sources
  if (p === '/api/sources' && m === 'POST') {
    const b = await body(request);
    const comp = await db.prepare('SELECT id FROM competitors WHERE id = ?1').bind(clip(b?.competitor_id, 60)).first();
    if (!comp) throw new BoardError('Choose a company for this source.');
    const link = clip(b?.url, 1000);
    const type = ['linkedin', 'board'].includes(b?.type) ? b.type : null, method = ['direct', 'exa'].includes(b?.method) ? b.method : null;
    const cfg = parseSource(link, { type, method });
    const dupe = await db.prepare('SELECT id FROM sources WHERE competitor_id = ?1 AND url = ?2').bind(comp.id, link).first();
    if (dupe) throw new BoardError('That link is already watched for this company.', 409);
    const now = Date.now();
    const s = { id: id('src'), competitor_id: comp.id, url: link, label: clip(b?.label, 120) || cfg.label, config: cfg };
    await db.prepare('INSERT INTO sources (id, competitor_id, url, label, config, next_check_at, created_at) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?6)')
      .bind(s.id, s.competitor_id, s.url, s.label, JSON.stringify(cfg), now).run();
    let listing = null, error = null;
    try { listing = await refreshSource(env, s); } catch (e) { error = String(e?.message || e).slice(0, 300); }
    return json({ source: s, listing, error });
  }
  if ((r = p.match(/^\/api\/sources\/([\w-]{1,60})(\/refresh)?$/))) {
    const src = await getSource(env, r[1]);
    if (!src) return json({ error: 'No such source.' }, 404);
    if (r[2]) {
      if (m !== 'POST') return json({ error: 'Use POST.' }, 405);
      return json(await refreshSource(env, src));
    }
    if (m === 'DELETE') {
      await db.batch([db.prepare('DELETE FROM jobs WHERE source_id = ?1').bind(src.id), db.prepare('DELETE FROM sources WHERE id = ?1').bind(src.id), db.prepare('DELETE FROM meta WHERE k = ?1').bind(RUN_KEY(src.id))]);
      return json({ deleted: src.id });
    }
    if (m === 'PATCH') {
      const b = await body(request);
      if (b?.method !== undefined) {
        // The Sources toggle: read a public board directly or through Exa. Postings keep their ids across the switch.
        if (!['direct', 'exa'].includes(b.method)) throw new BoardError('Method is "direct" or "exa".');
        if (src.config.kind === 'linkedin') throw new BoardError('LinkedIn company pages are read through treg.');
        const cfg = parseSource(src.url, { type: 'board', method: b.method });
        const label = !src.label || src.label === src.config.label ? cfg.label : src.label;
        await db.prepare('UPDATE sources SET config = ?2, label = ?3, last_error = NULL, found = NULL WHERE id = ?1').bind(src.id, JSON.stringify(cfg), label).run();
        return json({ id: src.id, method: b.method, label });
      }
      if (!['watching', 'paused'].includes(b?.status)) throw new BoardError('Status is "watching" or "paused".');
      await db.prepare('UPDATE sources SET status = ?2 WHERE id = ?1').bind(src.id, b.status).run();
      return json({ id: src.id, status: b.status });
    }
    return json({ error: 'Use POST, PATCH or DELETE.' }, 405);
  }

  // Signals: watches per company, and checking them
  if (p === '/api/watches' && m === 'POST') {
    const b = await body(request);
    const comp = await db.prepare('SELECT * FROM competitors WHERE id = ?1').bind(clip(b?.competitor_id, 60)).first();
    if (!comp) throw new SignalError('Choose a company.');
    const { target, label } = checkWatch(String(b?.kind || ''), b?.target, b?.label);
    const dupe = await db.prepare('SELECT id FROM signal_watches WHERE competitor_id = ?1 AND kind = ?2 AND target = ?3').bind(comp.id, b.kind, target).first();
    if (dupe) throw new SignalError('That is already watched for this company.', 409);
    const w = { id: id('w'), competitor_id: comp.id, kind: b.kind, target, label, status: 'watching', created_at: Date.now() };
    await db.prepare('INSERT INTO signal_watches (id, competitor_id, kind, target, label, next_check_at, created_at) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?6)')
      .bind(w.id, w.competitor_id, w.kind, w.target, w.label, w.created_at).run();
    return json({ watch: w });
  }
  if ((r = p.match(/^\/api\/watches\/([\w-]{1,60})$/))) {
    const w = await db.prepare('SELECT id FROM signal_watches WHERE id = ?1').bind(r[1]).first();
    if (!w) return json({ error: 'No such watch.' }, 404);
    if (m === 'DELETE') {
      await db.batch([db.prepare('DELETE FROM signals WHERE watch_id = ?1').bind(r[1]), db.prepare('DELETE FROM signal_watches WHERE id = ?1').bind(r[1])]);
      return json({ deleted: r[1] });
    }
    if (m === 'PATCH') {
      const b = await body(request);
      if (!['watching', 'paused'].includes(b?.status)) throw new SignalError('Status is "watching" or "paused".');
      await db.prepare('UPDATE signal_watches SET status = ?2 WHERE id = ?1').bind(r[1], b.status).run();
      return json({ id: r[1], status: b.status });
    }
    return json({ error: 'Use PATCH or DELETE.' }, 405);
  }
  if (p === '/api/signals/refresh' && m === 'POST') {
    // Checks one watch, or every watching watch of one company, now.
    const b = await body(request);
    const q = b?.watch_id
      ? db.prepare('SELECT * FROM signal_watches WHERE id = ?1').bind(clip(b.watch_id, 60))
      : db.prepare("SELECT * FROM signal_watches WHERE competitor_id = ?1 AND status = 'watching' ORDER BY created_at").bind(clip(b?.competitor_id, 60));
    const ws = (await q.all()).results;
    if (!ws.length) return json({ results: [] });
    const comp = await db.prepare('SELECT * FROM competitors WHERE id = ?1').bind(ws[0].competitor_id).first();
    const results = [];
    for (const w of ws) results.push(await checkWatchNow(env, w, comp));
    return json({ results, added: results.reduce((n, x) => n + (x.added || 0), 0) });
  }

  // Reading postings, a batch at a time (the page calls this until nothing is pending)
  if (p === '/api/analyse' && m === 'POST') {
    const b = await body(request);
    if (b?.retryFailed) {
      const q = b?.source_id ? db.prepare("UPDATE jobs SET status = 'pending' WHERE status = 'failed' AND source_id = ?1").bind(clip(b.source_id, 60)) : db.prepare("UPDATE jobs SET status = 'pending' WHERE status = 'failed'");
      await q.run();
    }
    if (b?.job_ids !== undefined) {
      // Bulk read (the postings' checkboxes): these postings are fetched again and read, up to BATCH a call.
      const ids = Array.isArray(b.job_ids) ? [...new Set(b.job_ids.filter((x) => typeof x === 'string' && x.length <= 200))] : [];
      if (!ids.length || ids.length > BATCH) throw new BoardError(`Send 1 to ${BATCH} posting ids at a time.`);
      await db.prepare(`UPDATE jobs SET status = 'pending', error = NULL WHERE id IN (${ids.map((_, i) => `?${i + 1}`).join(', ')})`).bind(...ids).run();
      return json(env.OPENROUTER_API_KEY ? await processPending(env, null, BATCH, ids) : await fetchPending(env, null, BATCH, ids));
    }
    if (!env.OPENROUTER_API_KEY) return json(await fetchPending(env, clip(b?.source_id, 60) || null)); // no model key: fetch descriptions only
    return json(await processPending(env, clip(b?.source_id, 60) || null));
  }
  if ((r = p.match(/^\/api\/checks\/([\w-]{1,80})$/)) && m === 'GET') { // one check's raw answer (Grok), for auditing
    const row = await db.prepare('SELECT raw FROM signal_checks WHERE id = ?1').bind(r[1]).first();
    return row ? json({ raw: row.raw }) : json({ error: 'No such check.' }, 404);
  }
  if ((r = p.match(/^\/api\/jobs\/([^/]{1,200})$/)) && m === 'GET') {
    const row = await db.prepare('SELECT content FROM jobs WHERE id = ?1').bind(decodeURIComponent(r[1])).first();
    return row ? json({ content: row.content }) : json({ error: 'No such posting.' }, 404);
  }
  return json({ error: 'Not found.' }, 404);
}

export default {
  async fetch(request, env) {
    const blocked = await gate(request, env);
    if (blocked) return blocked;
    const url = new URL(request.url);
    if (url.pathname.startsWith('/api/')) {
      try { return await api(request, env, url); } catch (e) { return err(e); }
    }
    const res = await env.ASSETS.fetch(request);
    const out = new Response(res.body, res);
    out.headers.set('cache-control', url.pathname.startsWith('/fonts/') ? 'public, max-age=31536000, immutable' : 'private, no-store');
    return out;
  },

  // Hourly: refresh sources whose 7 days are up, then read pending postings.
  async scheduled(event, env, ctx) {
    if (!env.DB) return;
    ctx.waitUntil((async () => {
      await ensure(env, parseSource);
      // Sources with a LinkedIn run in progress are checked every hour until it is collected, then the due ones.
      const running = (await env.DB.prepare("SELECT s.* FROM sources s JOIN meta m ON m.k = 'run:' || s.id").all()).results;
      const due = (await env.DB.prepare("SELECT * FROM sources WHERE status = 'watching' AND (next_check_at IS NULL OR next_check_at <= ?1) AND id NOT IN (SELECT substr(k, 5) FROM meta WHERE k LIKE 'run:%') ORDER BY next_check_at LIMIT ?2")
        .bind(Date.now(), DUE_PER_RUN).all()).results;
      due.unshift(...running);
      for (const s of due) { try { await refreshSource(env, { ...s, config: JSON.parse(s.config) }); } catch { /* recorded on the source */ } }
      if (env.OPENROUTER_API_KEY) await processPending(env, null, BATCH); else await fetchPending(env, null, BATCH);
      // Signals: watches whose 7 days are up (a few per run)
      const dueW = (await env.DB.prepare("SELECT w.*, c.name AS c_name, c.website AS c_website FROM signal_watches w JOIN competitors c ON c.id = w.competitor_id WHERE w.status = 'watching' AND (w.next_check_at IS NULL OR w.next_check_at <= ?1) ORDER BY w.next_check_at LIMIT 8").bind(Date.now()).all()).results;
      for (const w of dueW) await checkWatchNow(env, w, { id: w.competitor_id, name: w.c_name, website: w.c_website });
    })());
  },
};

export { refreshSource, processPending };

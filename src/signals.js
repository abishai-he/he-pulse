// Signals: what AI training companies do besides hiring. Separate from job postings.
// Each company has watches; each watch is checked every 7 days and adds signals (one row per item, with its source).
//
//   kind        target                         read through (treg.to, key TREG_TOKEN, header X-Treg-Token)
//   news        a search query (company name)   treg.web.search.news   → funding, launches, lab partnerships, events…
//   papers      a search query (company name)   crawl4ai.research.search.papers (arXiv)
//   funding     the company's domain           aviato.companies.funding_rounds
//   li_company  LinkedIn company page          treg.linkedin.company.posts
//   li_person   a key person's LinkedIn        treg.linkedin.user.posts
//   x_person    a key person's X handle        treg.x.user.posts
//   website     a page on the company's site   fetched directly (public pages only), compared with the last copy
//
// The model (analyse.js chatJSON) only sorts items: is it about this company, and which signal type. It writes no
// commentary; each signal shows the item's own text and a link to it.

import { chatJSON } from './analyse.js';
import { toText, clean, decode } from './boards.js';

export const TYPES = ['Website & launches', 'Funding', 'Papers & benchmarks', 'Events', 'Lab partnerships', 'Key people posts', 'Other'];
export const KINDS = {
  news: { label: 'News', what: 'Funding, launches, lab partnerships and events in the news', endpoint: 'treg.web.search.news' },
  papers: { label: 'Papers & benchmarks', what: 'arXiv papers and benchmarks that name the company', endpoint: 'crawl4ai.research.search.papers' },
  funding: { label: 'Funding rounds', what: 'Funding rounds, amounts and valuations', endpoint: 'aviato.companies.funding_rounds' },
  li_company: { label: 'Company LinkedIn posts', what: 'Posts from the company\'s LinkedIn page', endpoint: 'treg.linkedin.company.posts' },
  li_person: { label: 'Key person · LinkedIn', what: 'A founder\'s or leader\'s LinkedIn posts', endpoint: 'treg.linkedin.user.posts' },
  x_person: { label: 'Key person · X', what: 'A founder\'s or leader\'s posts on X', endpoint: 'treg.x.user.posts' },
  website: { label: 'Website page', what: 'Changes to a page on the company\'s site', endpoint: null },
};

export class SignalError extends Error { constructor(msg, status = 400) { super(msg); this.status = status; } }
const s = (v, n = 300) => (typeof v === 'string' && v.trim() ? v.trim().slice(0, n) : null);

// Checks and tidies a new watch's target. Returns { target, label }.
export function checkWatch(kind, rawTarget, rawLabel) {
  if (!KINDS[kind]) throw new SignalError('Unknown kind of signal.');
  let t = String(rawTarget || '').trim();
  const label = s(rawLabel, 80);
  if (!t) throw new SignalError('Fill in what to watch.');
  if (kind === 'news' || kind === 'papers') return { target: t.slice(0, 120), label: label || t.slice(0, 80) };
  if (kind === 'funding') {
    t = t.replace(/^https?:\/\//i, '').replace(/^www\./i, '').split('/')[0].toLowerCase();
    if (!/^[a-z0-9.-]+\.[a-z]{2,}$/.test(t)) throw new SignalError('Give the company\'s domain, like mercor.com');
    return { target: t, label: label || t };
  }
  if (kind === 'x_person') {
    t = t.replace(/^https?:\/\/(www\.)?(x|twitter)\.com\//i, '').replace(/^@/, '').split(/[/?#]/)[0];
    if (!/^\w{1,15}$/.test(t)) throw new SignalError('Give the person\'s X handle, like @handle or https://x.com/handle');
    return { target: t, label: label || `@${t}` };
  }
  let u;
  try { u = new URL(t); } catch { throw new SignalError('Give a full link, starting with https://'); }
  const seg = u.pathname.split('/').filter(Boolean);
  if (kind === 'li_company') {
    if (!u.hostname.endsWith('linkedin.com') || seg[0] !== 'company' || !seg[1]) throw new SignalError('Give a LinkedIn company page, like https://www.linkedin.com/company/mercor-ai');
    return { target: `https://www.linkedin.com/company/${seg[1].toLowerCase()}`, label: label || seg[1] };
  }
  if (kind === 'li_person') {
    if (!u.hostname.endsWith('linkedin.com') || seg[0] !== 'in' || !seg[1]) throw new SignalError('Give the person\'s LinkedIn profile, like https://www.linkedin.com/in/handle');
    return { target: `https://www.linkedin.com/in/${seg[1]}`, label: label || seg[1] };
  }
  if (kind === 'website') {
    if (!/^https?:$/.test(u.protocol)) throw new SignalError('Give a full link, starting with https://');
    if (u.hostname.endsWith('linkedin.com')) throw new SignalError('LinkedIn pages can\'t be watched as website pages; use the LinkedIn options.');
    return { target: u.href, label: label || (u.hostname.replace(/^www\./, '') + u.pathname).replace(/\/$/, '') };
  }
  throw new SignalError('Unknown kind of signal.');
}

// The watches a new company starts with: news and papers by its name, funding by its domain.
export function defaultWatches(company) {
  const out = [{ kind: 'news', target: company.name, label: company.name }, { kind: 'papers', target: company.name, label: company.name }];
  if (company.website) { try { out.push({ kind: 'funding', ...checkWatch('funding', company.website) }); } catch {} }
  return out;
}

// ---- treg.to
const TREG = 'https://treg.to/call/';
async function treg(env, endpoint, { body = null, query = null } = {}) {
  if (!env.TREG_TOKEN) throw new SignalError('TREG_TOKEN is not set on the Worker, so signals can\'t be read.', 503);
  const qs = query ? `?${new URLSearchParams(query)}` : '';
  const res = await fetch(`${TREG}${endpoint}${qs}`, {
    method: body ? 'POST' : 'GET',
    headers: { 'x-treg-token': env.TREG_TOKEN, 'content-type': 'application/json', 'x-treg-route-max-cost': '0.05' },
    body: body ? JSON.stringify(body) : undefined,
  });
  const text = await res.text();
  let j = null; try { j = JSON.parse(text); } catch {}
  if (!res.ok) throw new SignalError(`treg ${res.status}: ${j?.error?.message || j?.error || j?.detail || j?.message || text.slice(0, 160) || res.statusText}`.slice(0, 300), 502);
  return { body: j ?? text, cost: Number(res.headers.get('x-treg-cost') || res.headers.get('x-treg-charge')) || null };
}

// Providers answer in their own shapes. Find the list of items (the largest array of objects) and read each item's
// text, link, date, title and author from the field names providers commonly use.
export function itemsOf(body) {
  let best = [];
  const walk = (v, depth) => {
    if (depth > 6 || !v || typeof v !== 'object') return;
    if (Array.isArray(v)) {
      if (v.length > best.length && v.some((x) => x && typeof x === 'object' && !Array.isArray(x))) best = v;
      for (const x of v.slice(0, 3)) walk(x, depth + 1);
      return;
    }
    for (const k of Object.keys(v)) walk(v[k], depth + 1);
  };
  walk(body, 0);
  return best.filter((x) => x && typeof x === 'object');
}
const pick = (o, keys) => { for (const k of keys) { const v = k.split('.').reduce((a, p) => (a == null ? a : a[p]), o); if (v != null && v !== '') return v; } return null; };
const dateOf = (v) => {
  if (v == null) return null;
  const n = typeof v === 'number' ? (v < 1e12 ? v * 1000 : v) : Date.parse(v);
  return Number.isFinite(n) && n > 0 ? new Date(n).toISOString() : null;
};
export function normItem(o) {
  const text = pick(o, ['text', 'full_text', 'fullText', 'content', 'commentary', 'postText', 'post_text', 'body', 'abstract', 'description', 'snippet', 'summary']);
  const title = pick(o, ['title', 'headline', 'name']);
  const url = pick(o, ['url', 'link', 'postUrl', 'post_url', 'permalink', 'share_url', 'linkedinUrl', 'tweet_url', 'tweetUrl', 'pdf', 'source_url']);
  const date = dateOf(pick(o, ['published_at', 'publishedAt', 'publishedDate', 'published', 'date', 'created_at', 'createdAt', 'postedAt', 'posted_at', 'postedDate', 'time', 'timestamp', 'page_age', 'age', 'updated']));
  const pid = pick(o, ['id_str', 'rest_id', 'tweet_id', 'tweetId', 'id']);
  const author = pick(o, ['author.name', 'author.fullName', 'author', 'authors', 'user.name', 'source.name', 'source', 'publisher']);
  const t = typeof text === 'string' ? clean(decode(toText(text))).slice(0, 1200) : null;
  return {
    title: typeof title === 'string' ? clean(decode(title)).slice(0, 300) : null,
    text: t, url: typeof url === 'string' && /^https?:\/\//.test(url) ? url : null, date,
    author: typeof author === 'string' ? author.slice(0, 160) : Array.isArray(author) ? author.slice(0, 6).join(', ').slice(0, 160) : null,
    id: pid != null && /^[\w:-]{1,80}$/.test(String(pid)) ? String(pid) : null,
  };
}

// ---- one watch → candidate items (before sorting)
async function fetchWatch(env, w, company) {
  const k = w.kind;
  if (k === 'website') return fetchWebsite(w);
  if (k === 'funding') {
    const r = await treg(env, KINDS.funding.endpoint, { query: { website: w.target, perPage: '25', page: '0' } });
    const rounds = Array.isArray(r.body?.fundingRounds) ? r.body.fundingRounds : itemsOf(r.body);
    const money = (n) => (typeof n === 'number' && n > 0 ? (n >= 1e9 ? `$${+(n / 1e9).toFixed(2)}B` : n >= 1e6 ? `$${+(n / 1e6).toFixed(1)}M` : `$${n.toLocaleString('en-US')}`) : null);
    return {
      cost: r.cost,
      items: rounds.map((f) => {
        const raised = money(f.moneyRaised), val = money(f.valuation?.exact ?? f.valuation?.min);
        const leads = (f.leadPersonInvestorList || []).concat(f.leadCompanyInvestorList || []).map((x) => x.fullName || x.name).filter(Boolean).slice(0, 4);
        return {
          key: `round:${f.id ?? f.name ?? f.announcedOn}`, type: 'Funding', date: dateOf(f.announcedOn),
          title: [f.stage || f.name || 'Funding round', raised && `${raised} raised`, val && `valuation ${val}`].filter(Boolean).join(' · '),
          text: leads.length ? `Led by ${leads.join(', ')}` : null, url: f.sourceUrl || f.url || null, author: null,
        };
      }),
      sorted: true,
    };
  }
  let r;
  if (k === 'news') r = await treg(env, KINDS.news.endpoint, { body: { q: `"${w.target}"` } });
  else if (k === 'papers') r = await treg(env, KINDS.papers.endpoint, { body: { query: w.target } });
  else if (k === 'li_company') r = await treg(env, KINDS.li_company.endpoint, { body: { linkedin_url: w.target } });
  else if (k === 'li_person') r = await treg(env, KINDS.li_person.endpoint, { body: { linkedin_handle: w.target.split('/in/')[1] } });
  else if (k === 'x_person') r = await treg(env, KINDS.x_person.endpoint, { body: { username: w.target } });
  const items = itemsOf(r.body).map(normItem).filter((x) => x.text || x.title).slice(0, 40);
  // A post without its own link: link the post by its id where known; otherwise the profile, keyed by its text (not the shared link).
  for (const x of items) if (!x.url) {
    if (k === 'x_person' && x.id && /^\d+$/.test(x.id)) x.url = `https://x.com/${w.target}/status/${x.id}`;
    else { x.key = `${k}:${x.id || ''}:${(x.text || x.title || '').slice(0, 200)}`; if (k === 'x_person') x.url = `https://x.com/${w.target}`; }
  }
  if (k === 'li_person' || k === 'x_person') for (const x of items) { x.type = 'Key people posts'; x.author = x.author || w.label; }
  if (k === 'papers') for (const x of items) x.type = 'Papers & benchmarks'; // the model still checks each paper is about the company
  return { cost: r.cost, items, sorted: k === 'li_person' || k === 'x_person' };
}

// A public page, fetched directly and compared with the last copy. The first check only saves the copy.
async function fetchWebsite(w) {
  const res = await fetch(w.target, { headers: { 'user-agent': 'HE-Pulse website monitor', accept: 'text/html,*/*' }, redirect: 'follow' });
  if (res.status === 403 || res.status === 429) throw new SignalError('The site refuses automated requests, so this page can\'t be watched.', 502);
  if (!res.ok) throw new SignalError(`The page answered ${res.status}.`, 502);
  const html = await res.text();
  const text = clean(toText(html.replace(/<(nav|footer|header|noscript)[\s\S]*?<\/\1>/gi, ''))).slice(0, 60000);
  const lines = (t) => new Set(String(t || '').split('\n').map((x) => x.trim()).filter((x) => x.length > 25));
  const before = lines(w.snapshot), after = lines(text);
  const added = [...after].filter((x) => !before.has(x));
  if (!w.snapshot) return { items: [], snapshot: text, first: true };
  if (!added.length) return { items: [], snapshot: text };
  return {
    snapshot: text,
    items: [{ key: `page:${w.id}:${Date.now()}`, type: 'Website & launches', title: null, text: added.slice(0, 12).join('\n').slice(0, 1200), url: w.target, date: new Date().toISOString(), author: null, needsTitle: true }],
  };
}

// ---- sorting with the model: about this company? which type? (and a plain title for website changes)
const SORT = `You sort items for a tool that tracks what AI training and AI data companies do.
For each item decide:
- "about": true only if the item is really about the named company (watch for other companies or people with similar names).
- "type": one of ${TYPES.join('; ')}. "Lab partnerships" means a deal or client relationship with an AI lab (OpenAI, Anthropic, Google DeepMind, Meta, xAI…). "Website & launches" covers new products, catalogues and changes to how they describe what they sell. "Events" covers talks, conferences and presentations. Job postings and hiring are "Other".
- "title": a short headline using only facts in the item (no opinions), or null if the item already has a clear title.
Return ONLY {"items":[{"i":0,"about":true,"type":"…","title":null}, …]} with one entry per item, same order.`;
async function sortItems(env, company, items) {
  if (!items.length || !env.OPENROUTER_API_KEY) return items.map((x) => ({ ...x, about: true, type: x.type || 'Other' }));
  const out = [];
  for (let i = 0; i < items.length; i += 15) {
    const batch = items.slice(i, i + 15);
    const user = `Company: ${company.name}${company.website ? ` (${company.website})` : ''}\n\n` + batch.map((x, n) => `#${n}\nTitle: ${x.title || '-'}\nDate: ${x.date || '-'}\nSource: ${x.url || '-'}\nText: ${(x.text || '').slice(0, 700)}`).join('\n\n');
    let res = null;
    try { res = await chatJSON(env, SORT, user, 2000); } catch { res = null; }
    const arr = Array.isArray(res?.items) ? res.items : Array.isArray(res) ? res : [];
    batch.forEach((x, n) => {
      const a = arr.find((y) => Number(y?.i) === n) || arr[n] || {};
      const type = x.type || (TYPES.includes(a.type) ? a.type : 'Other');
      out.push({ ...x, about: a.about !== false, type, title: x.title || s(a.title, 200) });
    });
  }
  return out;
}

const hash = async (t) => [...new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(t)))].slice(0, 10).map((b) => b.toString(16).padStart(2, '0')).join('');

// Checks one watch and saves its new signals. Returns counts.
export async function checkWatchNow(env, w, company) {
  const db = env.DB, now = Date.now();
  try {
    const got = await fetchWatch(env, w, company);
    let items = got.items;
    if (!got.sorted || items.some((x) => x.needsTitle)) items = await sortItems(env, company, items);
    else items = items.map((x) => ({ ...x, about: true }));
    let added = 0, skipped = 0;
    const stmts = [];
    for (const x of items) {
      if (!x.about) { skipped++; continue; }
      const key = x.key || x.url || (await hash(`${x.title}|${x.text}`));
      const id = `${w.competitor_id}:${await hash(key)}`;
      stmts.push(db.prepare(`INSERT OR IGNORE INTO signals (id, competitor_id, watch_id, kind, type, title, text, url, author, published_at, found_at)
        VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11)`)
        .bind(id, w.competitor_id, w.id, w.kind, x.type || 'Other', x.title, x.text, x.url, x.author, x.date, now));
    }
    if (stmts.length) {
      const before = (await db.prepare('SELECT COUNT(*) AS n FROM signals WHERE watch_id = ?1').bind(w.id).first())?.n ?? 0;
      for (let i = 0; i < stmts.length; i += 100) await db.batch(stmts.slice(i, i + 100));
      const after = (await db.prepare('SELECT COUNT(*) AS n FROM signals WHERE watch_id = ?1').bind(w.id).first())?.n ?? 0;
      added = after - before;
    }
    await db.prepare('UPDATE signal_watches SET last_checked_at = ?2, next_check_at = ?2 + 7 * 86400000, last_error = NULL, found = ?3, snapshot = COALESCE(?4, snapshot) WHERE id = ?1')
      .bind(w.id, now, items.length - skipped, got.snapshot ?? null).run();
    return { watch: w.id, found: items.length, added, skipped, first: !!got.first, cost: got.cost ?? null };
  } catch (e) {
    await db.prepare('UPDATE signal_watches SET last_checked_at = ?2, next_check_at = ?2 + 86400000, last_error = ?3 WHERE id = ?1').bind(w.id, now, String(e?.message || e).slice(0, 300)).run();
    return { watch: w.id, error: String(e?.message || e).slice(0, 300) };
  }
}

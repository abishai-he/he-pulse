import { treg } from './treg.js';
// Job boards HE Pulse can read directly, through public, documented job-board APIs, or public listing pages:
//   Greenhouse  https://boards-api.greenhouse.io/v1/boards/<board>/jobs
//   Ashby       https://api.ashbyhq.com/posting-api/job-board/<org>
//   Lever       https://api.lever.co/v0/postings/<org>?mode=json
// Mercor's expert marketplace (work.mercor.com) has no public job-board API and blocks automated visitors, so it is read
// from Exa's search index (EXA_API_KEY): Exa returns the listing pages it has already stored; Mercor's site isn't contacted.
// LinkedIn job posts (for companies such as Mercor that advertise expert roles there) come from Apify's HarvestAPI actor
// "Advanced LinkedIn Job Scraper (No Cookies)" (harvestapi~linkedin-job-search, APIFY_TOKEN): no LinkedIn login or cookies.
// With TREG_TOKEN set, LinkedIn company pages are read through treg.to instead (HarvestAPI's job search and job details):
// the company's whole job list, paged, so postings that disappear are marked "No longer listed". ?via=apify forces Apify.
// Handshake AI (joinhandshake.com/ai/opportunities) lists every opportunity in its public page's HTML (robots.txt allows it).
// Surge AI (surgehq.ai/workforce) lists its expert openings, each with its full description, in its public page's HTML.
// Any public board can instead be read through Exa's search index (the Sources toggle "Exa search"), without contacting it.
// SpaceX's careers page (spacex.com/careers/jobs) lists jobs from its two Greenhouse boards, "spacex" and "spacexglobal";
// its filters (programs=, disciplines=) map onto the Greenhouse "Program" and "Discipline" fields.

const GH = 'https://boards-api.greenhouse.io/v1/boards';
const UA = { 'user-agent': 'HE-Pulse job-board monitor', accept: 'application/json' };

export class BoardError extends Error { constructor(msg, status = 400) { super(msg); this.status = status; } }

const vals = (s) => String(s || '').split(',').map((x) => x.trim()).filter(Boolean).slice(0, 10);

// A link → how its board is read directly. Throws BoardError for links we can't read.
export function parseLink(raw) {
  let u;
  try { u = new URL(String(raw || '').trim()); } catch { throw new BoardError('Give a full link, starting with https://'); }
  if (!/^https?:$/.test(u.protocol)) throw new BoardError('Give a full link, starting with https://');
  const host = u.hostname.replace(/^www\./, '').toLowerCase();
  const seg = u.pathname.split('/').filter(Boolean);
  if (host === 'spacex.com' && seg[0] === 'careers') {
    const filters = {};
    const programs = vals(u.searchParams.get('programs')), disciplines = vals(u.searchParams.get('disciplines'));
    const locations = vals(u.searchParams.get('location') || u.searchParams.get('locations'));
    if (programs.length) filters.Program = programs;
    if (disciplines.length) filters.Discipline = disciplines;
    if (locations.length) filters.location = locations;
    const label = ['SpaceX careers', programs.join(', '), disciplines.join(', ')].filter(Boolean).join(' · ');
    return { kind: 'greenhouse', boards: ['spacex', 'spacexglobal'], filters, label };
  }
  if (host === 'work.mercor.com') {
    return { kind: 'exa', site: 'work.mercor.com', label: 'Mercor expert listings (via Exa)', noClose: true, method: 'exa' };
  }
  if (host === 'joinhandshake.com' && seg[0] === 'ai' && seg[1] === 'opportunities') {
    return { kind: 'handshake', label: 'Handshake AI · opportunities' };
  }
  if ((host === 'surgehq.ai' || host === 'surge.ai') && seg[0] === 'workforce') {
    return { kind: 'surge', label: 'Surge AI · workforce openings' };
  }
  if (/(^|\.)greenhouse\.io$/.test(host)) {
    // boards.greenhouse.io/<b>, job-boards.greenhouse.io/<b>, boards-api.greenhouse.io/v1/boards/<b>/jobs, boards.greenhouse.io/embed/job_board?for=<b>
    let b = u.searchParams.get('for') || (seg[0] === 'v1' && seg[1] === 'boards' ? seg[2] : seg[0] === 'embed' ? null : seg[0]);
    if (!b || !/^[\w-]{1,80}$/.test(b)) throw new BoardError('That Greenhouse link has no board name in it, like job-boards.greenhouse.io/<company>.');
    return { kind: 'greenhouse', boards: [b.toLowerCase()], filters: {}, label: `Greenhouse · ${b}` };
  }
  if (host === 'jobs.ashbyhq.com' || host === 'api.ashbyhq.com') {
    const org = host === 'api.ashbyhq.com' ? seg[2] : seg[0];
    if (!org || !/^[\w.-]{1,80}$/.test(org)) throw new BoardError('That Ashby link has no company name in it, like jobs.ashbyhq.com/<company>.');
    return { kind: 'ashby', boards: [org], filters: {}, label: `Ashby · ${org}` };
  }
  if (host === 'jobs.lever.co' || host === 'api.lever.co') {
    const org = host === 'api.lever.co' ? seg[2] : seg[0];
    if (!org || !/^[\w.-]{1,80}$/.test(org)) throw new BoardError('That Lever link has no company name in it, like jobs.lever.co/<company>.');
    return { kind: 'lever', boards: [org], filters: {}, label: `Lever · ${org}` };
  }
  if (host.endsWith('linkedin.com')) {
    // A company page (linkedin.com/company/<slug>, or its /jobs tab) → that company's LinkedIn job posts, through Apify.
    if (seg[0] === 'company' && seg[1] && /^[\w%.-]{1,100}$/.test(seg[1])) {
      const slug = decodeURIComponent(seg[1]).toLowerCase();
      return {
        kind: 'linkedin', company: `https://www.linkedin.com/company/${slug}`, slug, label: `LinkedIn jobs · ${slug}`, noClose: true,
        via: u.searchParams.get('via') === 'apify' ? 'apify' : 'auto',
        queries: vals(u.searchParams.get('q')).length ? vals(u.searchParams.get('q')) : LI_QUERIES,
        locations: vals(u.searchParams.get('locations')).length ? vals(u.searchParams.get('locations')) : LI_LOCATIONS,
      };
    }
    throw new BoardError('For LinkedIn, give a company page, like https://www.linkedin.com/company/mercor-ai');
  }
  throw new BoardError('This job board can\'t be read directly. Supported: SpaceX careers, Handshake AI, the Surge AI workforce page, Greenhouse, Ashby and Lever boards. Choose "Exa search" to read any other public board.');
}

// How a source is read (the toggle on the Sources page):
//   type 'linkedin'  a LinkedIn company page, read through treg (HarvestAPI's LinkedIn endpoints)
//   type 'board'     a public job board, read either 'direct' (its own public page or API) or 'exa' (Exa's search index:
//                    the listing pages Exa has stored; the board's site isn't contacted, so it works where a site blocks automated visitors)
// Without a method, a board is read directly when HE Pulse can (Mercor: through Exa).
export function parseSource(raw, { type = null, method = null } = {}) {
  let u;
  try { u = new URL(String(raw || '').trim()); } catch { throw new BoardError('Give a full link, starting with https://'); }
  const isLI = u.hostname.toLowerCase().endsWith('linkedin.com');
  if (type === 'linkedin' && !isLI) throw new BoardError('For a LinkedIn company, give its page, like https://www.linkedin.com/company/mercor-ai');
  if (type === 'board' && isLI) throw new BoardError('That\'s a LinkedIn link: choose "LinkedIn company" instead.');
  if (isLI) { const c = parseLink(raw); return { ...c, via: c.via === 'apify' ? 'apify' : 'treg', method: 'treg' }; }
  let direct = null, why = '';
  try { direct = parseLink(raw); } catch (e) { if (!(e instanceof BoardError)) throw e; why = e.message; }
  const mercor = direct?.kind === 'exa';
  if (mercor) { why = 'Mercor blocks automated visitors and has no public job-board API'; direct = null; }
  // No method given (older callers): direct when possible; only Mercor falls back to Exa, so an unknown link isn't
  // silently turned into a paid search.
  const m = method === 'direct' || method === 'exa' ? method : direct || !mercor ? 'direct' : 'exa';
  if (m === 'direct') {
    if (!direct) throw new BoardError(why.startsWith('Mercor') ? `${why}. Choose "Exa search" instead.` : why || 'This board can\'t be read directly. Choose "Exa search".');
    return { ...direct, method: 'direct' };
  }
  if (direct && Object.keys(direct.filters || {}).length) throw new BoardError('This link has filters (like SpaceX\'s program and discipline), which Exa search can\'t apply. Read it directly instead.');
  return exaConfig(u, direct);
}

// Which ways a source's link can be read, for the toggle: ['treg'] for LinkedIn, else 'direct' and/or 'exa'.
export function readMethods(url) {
  try { if (new URL(url).hostname.toLowerCase().endsWith('linkedin.com')) return ['treg']; } catch { return []; }
  const out = [];
  for (const method of ['direct', 'exa']) { try { parseSource(url, { type: 'board', method }); out.push(method); } catch {} }
  return out;
}

function exaConfig(u, direct) {
  const host = u.hostname.replace(/^www\./, '').toLowerCase();
  if (host === 'work.mercor.com') return { kind: 'exa', site: 'work.mercor.com', label: 'Mercor expert listings (via Exa)', noClose: true, method: 'exa' };
  const b = direct?.boards?.[0] || null;
  let sites = [host], prefix = u.pathname.replace(/\/+$/, '') + '/', subject = host;
  if (direct?.kind === 'greenhouse') { sites = ['job-boards.greenhouse.io', 'boards.greenhouse.io']; prefix = `/${b}/jobs/`; subject = b; }
  else if (direct?.kind === 'ashby') { sites = ['jobs.ashbyhq.com']; prefix = `/${b}/`; subject = b; }
  else if (direct?.kind === 'lever') { sites = ['jobs.lever.co']; prefix = `/${b}/`; subject = b; }
  else if (direct?.kind === 'handshake') { sites = ['joinhandshake.com']; prefix = '/ai/opportunities/'; subject = 'Handshake AI'; }
  else if (direct?.kind === 'surge') { sites = ['surgehq.ai']; prefix = '/workforce/'; subject = 'Surge AI'; }
  return { kind: 'exa', sites, prefix, from: direct?.kind || null, board: b, subject, label: `${direct?.label || host + u.pathname.replace(/\/+$/, '')} (via Exa)`, noClose: true, method: 'exa' };
}

// An Exa result's link → the posting's id, the same id the direct reader gives it, so switching a source between Direct
// and Exa updates its postings instead of adding copies. null when the link isn't one of the board's postings.
export function exaExt(cfg, link) {
  let u; try { u = new URL(link); } catch { return null; }
  const host = u.hostname.replace(/^www\./, '').toLowerCase();
  if (!cfg.sites.includes(host) || !u.pathname.startsWith(cfg.prefix)) return null;
  const first = u.pathname.slice(cfg.prefix.length).split('/').filter(Boolean)[0];
  if (!first) return null;
  if (cfg.from === 'greenhouse') return /^\d+$/.test(first) ? `${cfg.board}:${first}` : null;
  if (cfg.from === 'ashby' || cfg.from === 'lever') return /^[\w-]{8,}$/.test(first) ? `${cfg.board}:${first}` : null;
  if (cfg.from === 'handshake' || cfg.from === 'surge') return /^[a-z0-9-]+$/.test(first) ? first : null;
  return `${host}${u.pathname.replace(/\/+$/, '')}`;
}

async function getText(url, accept = null) {
  const get = () => fetch(url, { headers: accept ? { ...UA, accept } : UA });
  let res = await get();
  if ([502, 503, 504].includes(res.status)) { await new Promise((r) => setTimeout(r, 1500)); res = await get(); } // one retry on a passing server error
  if (res.status === 404) throw new BoardError(`The board wasn't found (${url.replace(/\?.*$/, '')}).`, 404);
  if (!res.ok) throw new BoardError(`The job board answered ${res.status}.`, 502);
  return res.text();
}
async function getJSON(url) {
  const t = await getText(url);
  try { return JSON.parse(t); } catch { throw new BoardError('The job board did not return JSON.', 502); }
}

// ---- Greenhouse metadata filters ("Program" = SpaceXSI, "Discipline" = Tutors).
// A filter value matches a metadata value when it equals it or is one of its words: "Tutors" matches "Human Data - Tutors".
const words = (s) => String(s).toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
function matchValue(want, have) {
  const w = String(want).toLowerCase(), h = String(have).toLowerCase();
  if (w === h) return true;
  const ws = words(want), hs = words(have);
  return ws.length > 0 && ws.every((x) => hs.includes(x));
}
export function ghMatches(job, filters) {
  for (const [field, wanted] of Object.entries(filters || {})) {
    if (field === 'location') {
      const loc = job?.location?.name || '';
      if (!wanted.some((w) => loc.toLowerCase().includes(String(w).toLowerCase()))) return false;
      continue;
    }
    const m = (job?.metadata || []).find((x) => x?.name === field);
    const have = m ? (Array.isArray(m.value) ? m.value : [m.value]).filter((v) => v != null) : [];
    if (!wanted.some((w) => have.some((h) => matchValue(w, h)))) return false;
  }
  return true;
}

// Large boards (SpaceX: 3,500+ jobs, 3.4 MB) are scanned as text and only the jobs that could match are parsed,
// which keeps CPU time low on Workers. Without filters the whole list is parsed.
export function ghScan(text, filters) {
  const needles = (filters?.Discipline || filters?.Program || []).flatMap((v) => words(v)).filter((w) => w.length > 2);
  if (!needles.length) {
    let d; try { d = JSON.parse(text); } catch { throw new BoardError('The job board did not return JSON.', 502); }
    return (d?.jobs || []).filter((j) => ghMatches(j, filters));
  }
  const lower = text.toLowerCase();
  const count = (w) => { let n = 0, i = -1; while ((i = lower.indexOf(w, i + 1)) !== -1) n++; return n; };
  const rare = needles.reduce((a, b) => (count(a) <= count(b) ? a : b));
  const out = [], seen = new Set();
  let i = lower.indexOf(rare);
  while (i !== -1) {
    // The job object around this match: back to the '{' before its "absolute_url" key, then forward to its matching '}'.
    const k = text.lastIndexOf('"absolute_url"', i), s = k === -1 ? -1 : text.lastIndexOf('{', k);
    if (s !== -1 && !seen.has(s)) {
      seen.add(s);
      const e = objectEnd(text, s);
      if (e !== -1) {
        try { const j = JSON.parse(text.slice(s, e + 1)); if (ghMatches(j, filters)) out.push(j); } catch { /* not a whole job object: skip */ }
      }
    }
    i = lower.indexOf(rare, i + rare.length);
  }
  return out;
}

// Index of the '}' that closes the object starting at s, skipping braces inside strings; -1 if it never closes.
function objectEnd(t, s) {
  let depth = 0, str = false;
  for (let i = s; i < t.length; i++) {
    const c = t.charCodeAt(i);
    if (str) { if (c === 92) i++; else if (c === 34) str = false; continue; }
    if (c === 34) str = true;
    else if (c === 123) depth++;
    else if (c === 125 && --depth === 0) return i;
  }
  return -1;
}

const iso = (v) => { const t = Date.parse(v); return Number.isFinite(t) ? new Date(t).toISOString() : null; };

// The listing: one entry per posting, without the description (fetched later, one by one, for new or changed postings).
export async function listJobs(src, env = {}) {
  const out = [];
  if (src.kind === 'exa') return listExa(src, env);
  if (src.kind === 'handshake') return listHandshake();
  if (src.kind === 'surge') return listSurge();
  if (src.kind === 'linkedin') {
    if (useTreg(src, env)) return listLinkedInTreg(src, env);
    throw new BoardError('LinkedIn sources on Apify are read through runs (linkedinStart / linkedinCollect).', 500);
  }
  if (src.kind === 'greenhouse') {
    for (const b of src.boards) {
      let text;
      try { text = await getText(`${GH}/${encodeURIComponent(b)}/jobs`); }
      catch (e) { if (e.status === 404 && src.boards.length > 1) continue; throw e; }
      for (const j of ghScan(text, src.filters)) {
        out.push({
          ext: `${b}:${j.id}`, title: String(j.title || '').trim(), url: j.absolute_url || null,
          location: j?.location?.name || null, posted_at: iso(j.first_published) || iso(j.updated_at), updated: iso(j.updated_at),
          meta: Object.fromEntries((j.metadata || []).map((m) => [m.name, m.value])),
        });
      }
    }
  } else if (src.kind === 'ashby') {
    const d = await getJSON(`https://api.ashbyhq.com/posting-api/job-board/${encodeURIComponent(src.boards[0])}?includeCompensation=true`);
    for (const j of d?.jobs || []) {
      if (j.isListed === false) continue;
      const comp = j?.compensation?.compensationTierSummary || j?.compensation?.scrapeableCompensationSalarySummary || '';
      out.push({
        ext: `${src.boards[0]}:${j.id}`, title: String(j.title || '').trim(), url: j.jobUrl || null,
        location: [j.location, ...(j.secondaryLocations || []).map((x) => x?.location)].filter(Boolean).join('; ') || null,
        posted_at: iso(j.publishedAt), updated: iso(j.publishedAt),
        meta: { Department: j.department, Team: j.team, 'Employment Type': j.employmentType, Workplace: j.workplaceType },
        content: clean([j.descriptionPlain || toText(j.descriptionHtml || ''), comp && `Compensation: ${comp}`].filter(Boolean).join('\n\n')),
      });
    }
  } else if (src.kind === 'lever') {
    const d = await getJSON(`https://api.lever.co/v0/postings/${encodeURIComponent(src.boards[0])}?mode=json`);
    for (const j of Array.isArray(d) ? d : []) {
      const lists = (j.lists || []).map((l) => `${l.text}\n${toText(l.content || '')}`).join('\n\n');
      out.push({
        ext: `${src.boards[0]}:${j.id}`, title: String(j.text || '').trim(), url: j.hostedUrl || null,
        location: [j?.categories?.location, ...(j?.categories?.allLocations || [])].filter((v, i, a) => v && a.indexOf(v) === i).join('; ') || null,
        posted_at: iso(j.createdAt), updated: iso(j.updatedAt || j.createdAt),
        meta: { Team: j?.categories?.team, Department: j?.categories?.department, Commitment: j?.categories?.commitment, Workplace: j.workplaceType },
        content: clean([j.descriptionPlain || toText(j.description || ''), lists, j.additionalPlain || toText(j.additional || '')].filter(Boolean).join('\n\n')),
      });
    }
  } else throw new BoardError('Unknown board kind.');
  return out;
}

// ---- Mercor via Exa. Several searches, one per field, to cover as many listings as Exa has stored. Only Exa's stored copy
// is used (livecrawl "never"), so Mercor's site is never contacted. A listing missing from one week's searches may simply
// not have come up, so these sources never mark postings "No longer listed" (noClose); the page shows when each was last seen.
export const MERCOR_QUERIES = ['software engineering', 'mathematics', 'physics', 'chemistry', 'biology', 'medicine and healthcare', 'law and legal',
  'finance and investment banking', 'accounting', 'consulting and business', 'languages and translation', 'writing and editing',
  'data science', 'hardware and electrical engineering', 'mechanical and civil engineering', 'generalist'];
const MERCOR_JOB = /^https:\/\/work\.mercor\.com\/jobs\/(list_[A-Za-z0-9_-]+)(?:\/|$)/;
export async function listExa(src, env) {
  if (!env.EXA_API_KEY) throw new BoardError(`EXA_API_KEY is not set on the Worker, so ${src.site ? 'Mercor' : 'this board'} can't be read through Exa.`, 503);
  if (!src.site) return listExaBoard(src, env);
  const byId = new Map();
  let cost = 0;
  for (const q of MERCOR_QUERIES) {
    const res = await fetch('https://api.exa.ai/search', {
      method: 'POST',
      headers: { 'x-api-key': env.EXA_API_KEY, 'content-type': 'application/json' },
      body: JSON.stringify({ query: `Mercor ${q} expert job listing`, type: 'auto', numResults: 25, includeDomains: [src.site], contents: { text: { maxCharacters: 12000 }, livecrawl: 'never' } }),
    });
    let j = null; try { j = await res.json(); } catch {}
    if (!res.ok) throw new BoardError(`Exa ${res.status}: ${j?.error || j?.message || res.statusText || 'request failed'}`.slice(0, 300), 502);
    if (typeof j?.costDollars?.total === 'number') cost += j.costDollars.total;
    for (const r of j?.results || []) {
      const m = String(r.url || '').match(MERCOR_JOB);
      if (!m || byId.has(m[1]) || !r.text) continue;
      const text = clean(r.text);
      byId.set(m[1], {
        ext: m[1], title: String(r.title || '').replace(/\s*[-|–]\s*Mercor Jobs\s*$/i, '').trim() || m[1],
        url: `https://work.mercor.com/explore?listingId=${m[1]}&page=1`,
        location: null, posted_at: iso(r.publishedDate), updated: `h:${await sha(text)}`,
        meta: { Source: 'Exa search index', 'Indexed page': r.url, Date: r.publishedDate ? 'Published date from Exa' : 'First seen by HE Pulse' },
        content: text,
      });
    }
  }
  const out = [...byId.values()];
  out.cost = cost;
  return out;
}
// Any other public board through Exa: the same searches by field, limited to the board's site and to its postings' links.
async function listExaBoard(src, env) {
  const byId = new Map();
  let cost = 0;
  for (const q of MERCOR_QUERIES) {
    const res = await fetch('https://api.exa.ai/search', {
      method: 'POST',
      headers: { 'x-api-key': env.EXA_API_KEY, 'content-type': 'application/json' },
      body: JSON.stringify({ query: `${src.subject} ${q} job opening`, type: 'auto', numResults: 25, includeDomains: src.sites, contents: { text: { maxCharacters: 12000 }, livecrawl: 'never' } }),
    });
    let j = null; try { j = await res.json(); } catch {}
    if (!res.ok) throw new BoardError(`Exa ${res.status}: ${j?.error || j?.message || res.statusText || 'request failed'}`.slice(0, 300), 502);
    if (typeof j?.costDollars?.total === 'number') cost += j.costDollars.total;
    for (const r of j?.results || []) {
      const ext = exaExt(src, String(r.url || ''));
      if (!ext || byId.has(ext) || !r.text) continue;
      const text = src.from === 'handshake' ? handshakeTidy(r.text) : clean(r.text);
      byId.set(ext, {
        ext, title: String(r.title || '').replace(/\s+[|–—]\s+[^|–—]{1,40}$/, '').trim() || ext, url: r.url,
        location: null, posted_at: iso(r.publishedDate), updated: `h:${await sha(text)}`,
        meta: { Source: 'Exa search index', Date: r.publishedDate ? 'Published date from Exa' : 'First seen by HE Pulse' },
        content: text,
      });
    }
  }
  const out = [...byId.values()];
  out.cost = cost;
  return out;
}

// ---- Handshake AI (joinhandshake.com/ai/opportunities): a public page that lists every opportunity in its HTML, each with
// title, pay, degrees, domain and a created date; each opportunity's description is on its own public page.
const HS = 'https://joinhandshake.com/ai/opportunities/';
const strip = (h) => decode(String(h).replace(/<[^>]+>/g, '')).trim();
export function parseHandshake(html) {
  const byId = new Map();
  for (const p of String(html).split('aria-label="cmsitem"').slice(1)) {
    const slug = p.match(/href="\.\/opportunities\/([a-z0-9-]+)\/?"/)?.[1];
    const title = strip(p.match(/id="job-title"[^>]*>([\s\S]*?)<\/div>/)?.[1] || '');
    if (!slug || !title || byId.has(slug)) continue;
    const all = (label) => [...p.matchAll(new RegExp(`aria-label="opportunity-${label}"[\\s\\S]*?<span[^>]*>([^<]*)<\\/span>`, 'g'))].map((m) => decode(m[1]).trim()).filter(Boolean);
    const created = p.match(/aria-label="opportunity-created"[\s\S]*?datetime="([^"]+)"/)?.[1] || null;
    const pay = p.match(/Up to \$[\d,.]+\/hr/)?.[0] || null;
    const degrees = all('degree'), domains = all('domain');
    byId.set(slug, {
      ext: slug, title, url: `${HS}${slug}/`, location: null, posted_at: iso(created), updated: [created, pay].join('|'),
      meta: { Source: 'Handshake AI opportunities page', Pay: pay, Degrees: degrees.join(', ') || null, Domain: domains.join(', ') || null,
        'Handshake job id': p.match(/hai_job_id=(\d+)/)?.[1] || null, Trending: all('trending')[0] || null },
    });
  }
  return [...byId.values()];
}
async function listHandshake() {
  const list = parseHandshake(await getText(HS, 'text/html'));
  if (!list.length) throw new BoardError('Handshake\'s opportunities page listed nothing HE Pulse could read: its layout may have changed.', 502);
  return list;
}
// One opportunity's page → its description: from the title (the line before the first "Apply now") to "The application process",
// then without the site's own menu, sign-in, apply and footer lines wherever they appear (handshakeTidy).
export function handshakeText(html) {
  const t = clean(toText(String(html).replace(/<head[\s\S]*?<\/head>/i, '').replace(/<(nav|footer)[\s\S]*?<\/\1>/gi, '')));
  const a = t.indexOf('\nApply now\n');
  return handshakeTidy(a > 0 ? t.slice(t.lastIndexOf('\n', a - 1) + 1) : t);
}
// Handshake's site text that isn't part of an opportunity: menus, sign-in and sign-up, apply buttons, the sign-up steps, the footer.
const HS_SITE = new Set(['employers', 'job seekers', 'career centers', 'ai skills', 'handshake ai', 'enterprise ai', 'research', 'log in', 'login', 'sign in', 'sign up',
  'sign up for free', 'apply', 'apply now', 'students', "who's hiring", 'career tips', 'fellowship program', 'opportunities', 'legal', 'help center', 'pricing',
  'request a demo', 'request demo', 'marketing toolkit', 'security', 'company', 'about', 'join us', 'press', 'blog', 'support', 'careers help center', 'contact',
  'legal hub', 'your privacy choices', 'privacy policy', 'accessibility', 'terms of service', 'menu', 'skip to content', 'the career network', 'for the ai economy',
  'build with others just like you', 'start working and earning', 'sign up and create an account', 'verify your identity',
  'join and onboard into relevant projects', 'back to opportunities', 'share']);
export function handshakeTidy(text) {
  let t = String(text);
  const z = t.search(/\n(The application process|The career network)\b/);
  if (z > 0) t = t.slice(0, z);
  t = t.split('\n').filter((l) => { const k = l.trim().toLowerCase().replace(/[’`]/g, "'"); return !HS_SITE.has(k) && !/^©/.test(k) && !/^(log in|sign in|sign up)\b.{0,20}$/.test(k); }).join('\n');
  return clean(t.replace(/\n+,\n+/g, ', ').replace(/(See our Help Center article)\s*\n+\s*(for more information)/, '$1 $2'));
}

// ---- Surge AI (surgehq.ai/workforce): a public Webflow page whose "Current openings" list carries each opening's title,
// subtitle, contract type and full description (data-job fields). Each opening's own page adds its pay line. No dates are
// shown, so openings are dated when first seen.
const SURGE = 'https://surgehq.ai/workforce';
const field = (html, name) => { const m = html.match(new RegExp(`data-job="${name}"[^>]*>([\\s\\S]*?)</div>`)); return m ? m[1] : ''; };
export function parseSurge(html) {
  const out = [], seen = new Set();
  for (const it of String(html).split(/(?=<div data-slug="[a-z0-9-]+" role="listitem")/).slice(1)) {
    const slug = it.match(/^<div data-slug="([a-z0-9-]+)"/)?.[1];
    const title = strip(field(it, 'title'));
    if (!slug || !title || seen.has(slug)) continue;
    seen.add(slug);
    const sub = strip(field(it, 'subtitle')), type = strip(field(it, 'pay-rate')) || null;
    const remote = /\bRemote\b/.test(toText(it.slice(0, 3000)));
    const part = (name, head) => { const t = clean(toText(field(it, name))); return t ? `${head}\n${t}` : ''; };
    out.push({
      ext: slug, title: sub ? `${title} (${sub})` : title, url: `${SURGE}/${slug}`, location: remote ? 'Remote' : null, posted_at: null, updated: null,
      meta: { Source: 'Surge AI workforce page', 'Employment Type': type, Workplace: remote ? 'Remote' : null, Date: 'First seen by HE Pulse' },
      content: clean([part('the-role', 'The role'), part('looking-for', "What we're looking for"), part('might-do', 'Work you might do'), type && `Type: ${type}`, remote && 'Location: Remote'].filter(Boolean).join('\n\n')),
    });
  }
  return out;
}
async function listSurge() {
  const list = parseSurge(await getText(SURGE, 'text/html'));
  if (!list.length) throw new BoardError('Surge\'s workforce page listed no openings HE Pulse could read: its layout may have changed.', 502);
  for (const x of list) x.updated = `h:${await sha(x.content)}`;
  return list;
}
// An opening's own page: its pay line (e.g. "$200–400 / hour, contractor") and the description, up to "How to Apply".
export function surgeText(html) {
  const t = clean(toText(String(html).replace(/<head[\s\S]*?<\/head>/i, '').replace(/<(nav|footer)[\s\S]*?<\/\1>/gi, '')));
  const pay = t.match(/\$[\d,.]+\s*[–-]\s*\$?[\d,.]+\s*\/\s*(hour|hr|day|week|month|year|task)[^\n]*/i)?.[0] || null;
  const a = t.indexOf('\nThe Role\n'), z = t.indexOf('How to Apply');
  const body = a > -1 ? t.slice(a + 1, z > a ? z : undefined) : '';
  return body ? clean([pay && `Pay: ${pay}`, body].filter(Boolean).join('\n\n')) : null;
}

const sha = async (t) => [...new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(t)))].slice(0, 10).map((b) => b.toString(16).padStart(2, '0')).join('');

// ---- LinkedIn job posts through Apify. The actor needs a search query and a location for every search, so a company's
// posts are found with a few broad queries in a few countries, filtered to that company's page. The first run takes
// everything currently listed (up to LI_MAX per query and country); weekly runs take only the past week's posts.
// Runs take minutes, so they are started here and collected later (the page checks back; the hourly schedule too).
export const LI_ACTOR = 'harvestapi~linkedin-job-search';
export const LI_QUERIES = ['AI trainer', 'expert', 'evaluator'];
export const LI_LOCATIONS = ['United States', 'United Kingdom', 'Canada', 'India'];
const LI_MAX = 100; // jobs per query and country
const APIFY = 'https://api.apify.com/v2';
async function apify(env, path, init = {}) {
  if (!env.APIFY_TOKEN) throw new BoardError('APIFY_TOKEN is not set on the Worker, so LinkedIn job posts can\'t be read.', 503);
  const res = await fetch(`${APIFY}${path}`, { ...init, headers: { authorization: `Bearer ${env.APIFY_TOKEN}`, 'content-type': 'application/json', ...(init.headers || {}) } });
  let j = null; try { j = await res.json(); } catch {}
  if (!res.ok) throw new BoardError(`Apify ${res.status}: ${j?.error?.message || res.statusText || 'request failed'}`.slice(0, 300), 502);
  return j;
}
export async function linkedinStart(src, env, firstRun) {
  const input = { searchQueries: src.queries, locations: src.locations, company: [src.company], maxItems: LI_MAX };
  if (!firstRun) input.postedLimit = 'Past week';
  const cap = Math.ceil((src.queries.length * src.locations.length * LI_MAX * 0.001 + 0.5) * 100) / 100; // most this run may charge, USD
  const r = await apify(env, `/acts/${LI_ACTOR}/runs?maxTotalChargeUsd=${cap}`, { method: 'POST', body: JSON.stringify(input) });
  return { id: r?.data?.id, dataset: r?.data?.defaultDatasetId, startedAt: Date.now(), cap };
}
// → { done: false } while running; { done: true, list, dropped } when finished; throws if the run failed.
export async function linkedinCollect(src, env, run) {
  const r = await apify(env, `/actor-runs/${encodeURIComponent(run.id)}`);
  const st = r?.data?.status;
  if (['READY', 'RUNNING'].includes(st)) return { done: false, status: st };
  if (st !== 'SUCCEEDED') throw new BoardError(`The LinkedIn search ended as ${st || 'unknown'}${r?.data?.statusMessage ? `: ${r.data.statusMessage}` : ''}.`.slice(0, 300), 502);
  const items = await apify(env, `/datasets/${encodeURIComponent(r.data.defaultDatasetId || run.dataset)}/items?clean=true&format=json&limit=5000`);
  return { done: true, ...mapLinkedIn(src, Array.isArray(items) ? items : []), cost: r?.data?.usageTotalUsd ?? null, message: r?.data?.statusMessage || null };
}
// Apify items → postings. Only that company's own posts are kept: LinkedIn's search also returns related jobs.
export function mapLinkedIn(src, items) {
  const byId = new Map();
  let dropped = 0;
  for (const j of items) {
    const c = j?.company || {};
    const mine = String(c.universalName || '').toLowerCase() === src.slug || String(c.linkedinUrl || '').toLowerCase().replace(/\/+$/, '').endsWith(`/company/${src.slug}`);
    if (!mine || !j?.id || !j?.title) { dropped++; continue; }
    const id = String(j.id);
    if (byId.has(id)) continue;
    const loc = j.location?.linkedinText || j.location?.parsed?.text || null;
    const sal = j.salary?.text || (j.salary?.min ? `${j.salary.currency || ''} ${j.salary.min}${j.salary.max ? `–${j.salary.max}` : ''}${j.salary.payPeriod ? ` / ${j.salary.payPeriod}` : ''}`.trim() : '');
    byId.set(id, {
      ext: id, title: String(j.title).trim(), url: j.linkedinUrl || `https://www.linkedin.com/jobs/view/${id}`,
      location: loc, posted_at: iso(j.postedDate), updated: iso(j.postedDate),
      meta: { Source: 'LinkedIn (Apify)', Company: c.name || null, 'Employment Type': j.employmentType || null, Workplace: j.workplaceType || null, Applicants: j.applicants ?? null, Salary: sal || null },
      content: clean([j.descriptionText || toText(j.descriptionHtml || ''), sal && `Salary: ${sal}`, loc && `Location: ${loc}`].filter(Boolean).join('\n\n')),
    });
  }
  return { list: [...byId.values()], dropped };
}

// ---- LinkedIn jobs through treg (HarvestAPI): company id once, then the company's whole list, 25 a page, newest first.
export const useTreg = (src, env) => src.kind === 'linkedin' && (src.via === 'treg' || (src.via !== 'apify' && !!env.TREG_TOKEN));
const LI_PAGES = 20; // up to 500 jobs per country a check
async function linkedinCompanyId(src, env) {
  const db = env.DB, key = `liid:${src.slug}`;
  const got = db ? await db.prepare('SELECT v FROM meta WHERE k = ?1').bind(key).first() : null;
  if (got?.v) return got.v;
  const r = await treg(env, 'harvestapi.linkedin.company.profile', { query: { universalName: src.slug } }); // about $0.004, once
  const id = r.body?.element?.id ?? r.body?.id;
  if (!id) throw new BoardError(`LinkedIn has no company page "${src.slug}".`, 404);
  if (db) await db.prepare('INSERT OR REPLACE INTO meta (k, v) VALUES (?1, ?2)').bind(key, String(id)).run();
  return String(id);
}
export async function listLinkedInTreg(src, env) {
  const companyId = await linkedinCompanyId(src, env);
  const byId = new Map();
  let cost = 0, total = null;
  // LinkedIn's job search needs a location (a company filter alone returns nothing), so each country is searched in turn.
  const locs = src.locations?.length ? src.locations : LI_LOCATIONS;
  for (const location of locs) for (let page = 1; page <= LI_PAGES; page++) {
    const r = await treg(env, 'harvestapi.linkedin.search.jobs', { query: { companyId, location, sortBy: 'date', page: String(page) } });
    cost += r.cost || 0;
    const els = Array.isArray(r.body?.elements) ? r.body.elements : [];
    total = (total || 0) + (page === 1 ? r.body?.pagination?.totalElements || 0 : 0);
    for (const j of els) {
      const uni = String(j?.company?.universalName || '').toLowerCase();
      if (!j?.id || (uni && uni !== src.slug)) continue;
      const id = String(j.id);
      if (!byId.has(id)) byId.set(id, {
        ext: id, title: String(j.title || '').trim(), url: `https://www.linkedin.com/jobs/view/${id}`,
        location: j.location?.linkedinText || null, posted_at: iso(j.postedDate), updated: iso(j.postedDate),
        meta: { Source: 'LinkedIn (treg)', Company: j.company?.name || null, 'Easy Apply': j.easyApply ?? null },
      });
    }
    const pages = r.body?.pagination?.totalPages;
    if (!els.length || (pages && page >= pages)) break;
  }
  const out = [...byId.values()];
  out.cost = cost; out.total = total;
  return out;
}
async function linkedinJobTreg(env, id) {
  const r = await treg(env, 'harvestapi.linkedin.job.get', { query: { jobId: id } });
  const j = r.body?.element || {};
  if (!j.descriptionText && !j.descriptionHtml) throw new BoardError('LinkedIn returned no description for this job.', 502);
  const sal = j.salary?.text || null, loc = j.location?.linkedinText || null;
  return clean([j.descriptionText || toText(j.descriptionHtml), j.employmentType && `Employment type: ${j.employmentType}`, j.workplaceType && `Workplace: ${j.workplaceType}`,
    sal && `Salary: ${sal}`, loc && `Location: ${loc}`].filter(Boolean).join('\n\n'));
}

// One posting's description (Greenhouse only; Ashby and Lever include it in the listing).
export async function fetchJob(src, ext, env = {}) {
  if (useTreg(src, env)) return linkedinJobTreg(env, ext);
  if (src.kind === 'surge') { // the opening's page adds its pay; if it can't be read, the listing's description is used
    if (!/^[a-z0-9-]+$/.test(ext)) throw new BoardError('Not a Surge opening.');
    try { return surgeText(await getText(`${SURGE}/${ext}`, 'text/html')); } catch { return null; }
  }
  if (src.kind === 'handshake') {
    if (!/^[a-z0-9-]+$/.test(ext)) throw new BoardError('Not a Handshake opportunity.');
    const text = handshakeText(await getText(`${HS}${ext}/`, 'text/html'));
    if (text.length < 80) throw new BoardError('The opportunity\'s page had no description HE Pulse could read.', 502);
    return text;
  }
  if (src.kind !== 'greenhouse') return null;
  const [b, id] = String(ext).split(':');
  const j = await getJSON(`${GH}/${encodeURIComponent(b)}/jobs/${encodeURIComponent(id)}`);
  const depts = (j.departments || []).map((d) => d?.name).filter(Boolean);
  return clean([toText(decode(j.content || '')), depts.length ? `Department: ${depts.join(', ')}` : ''].filter(Boolean).join('\n\n'));
}

// ---- HTML to plain text (no DOM on Workers).
const ENT = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' ', ndash: '–', mdash: '—', rsquo: '’', lsquo: '‘', rdquo: '”', ldquo: '“', hellip: '…', bull: '•', middot: '·', eacute: 'é', copy: '©', reg: '®', trade: '™' };
export function decode(s) {
  return String(s).replace(/&(#x[0-9a-f]+|#\d+|[a-z]+);/gi, (m, e) => {
    if (e[0] === '#') { const n = e[1] === 'x' || e[1] === 'X' ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10); return Number.isFinite(n) && n > 0 && n < 0x110000 ? String.fromCodePoint(n) : ''; }
    return ENT[e.toLowerCase()] ?? m;
  });
}
export function toText(html) {
  return decode(String(html)
    .replace(/<(script|style)[\s\S]*?<\/\1>/gi, '')
    .replace(/<li[^>]*>/gi, '\n• ')
    .replace(/<(br|\/p|\/div|\/h[1-6]|\/li|\/ul|\/ol|\/tr)[^>]*>/gi, '\n')
    .replace(/<[^>]+>/g, ''));
}
export const clean = (s) => String(s).replace(/ /g, ' ').replace(/[ \t]+/g, ' ').replace(/ *\n */g, '\n').replace(/\n{3,}/g, '\n\n').trim().slice(0, 20000);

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
//   grok_news   the company name (+ @handles)  xAI Grok (XAI_API_KEY), live web search and X search over the last 7 days:
//               dated items, each with the source link Grok visited (items citing a page it didn't visit are dropped)
//
// The model (analyse.js chatJSON) only sorts items: is it about this company, and which signal type. It writes no
// commentary; each signal shows the item's own text and a link to it.

import { chatJSON } from './analyse.js';
import { toText, clean, decode } from './boards.js';
import { treg as tregCall } from './treg.js';

export const TYPES = ['Website & launches', 'Papers & benchmarks', 'Lab partnerships', 'Partnerships & customers', 'Events', 'Expansion & restructuring', 'Leadership & hiring', 'Funding', 'Key people posts', 'Other'];
// What counts as a signal (since 2 Jan 2027): something the company itself did or published, not media talk about it or its people.
const ACTIONS = `Keep only an action the company itself took or published:
- a product, programme or platform launch, or a change to what it sells ("Website & launches");
- a benchmark, dataset, paper or research result it published or co-authored ("Papers & benchmarks");
- a deal, collaboration or client relationship with an AI lab such as OpenAI, Anthropic, Google DeepMind, Meta, xAI ("Lab partnerships"), or with any other company, including customer wins and losses ("Partnerships & customers");
- an event it hosted, sponsored or presented at ("Events");
- expansion or restructuring: a new business unit, market, office or region, a pivot, layoffs ("Expansion & restructuring");
- senior leadership or domain-expert hires, appointments and departures at the company, including people announcing on X or LinkedIn that they joined or left it ("Leadership & hiring");
- funding, investments it made or received, acquisitions ("Funding");
- a post by the company's own official account or its current leaders announcing one of these ("Key people posts"); a partner's or customer's post announcing work with the company counts as a partnership.
Do NOT keep: media coverage of what founders or executives said (interviews, remarks at events, opinions, predictions, apologies), profiles and wealth stories, speculation, rumours, gossip or controversy coverage, op-eds, rankings and lists, pieces that only mention the company, regulatory or political commentary about it, or news about former founders or employees in their new roles elsewhere.`;
export const KINDS = {
  news: { label: 'News', what: 'Funding, launches, lab partnerships and events in the news', endpoint: 'treg.web.search.news' },
  papers: { label: 'Papers & benchmarks', what: 'arXiv papers and benchmarks that name the company', endpoint: 'crawl4ai.research.search.papers' },
  funding: { label: 'Funding rounds', what: 'Funding rounds, amounts and valuations', endpoint: 'aviato.companies.funding_rounds' },
  li_company: { label: 'Company LinkedIn posts', what: 'Posts from the company\'s LinkedIn page', endpoint: 'treg.linkedin.company.posts' },
  li_person: { label: 'Key person · LinkedIn', what: 'A founder\'s or leader\'s LinkedIn posts', endpoint: 'treg.linkedin.user.posts' },
  x_person: { label: 'Key person · X', what: 'A founder\'s or leader\'s posts on X', endpoint: 'treg.x.user.posts' },
  website: { label: 'Website page', what: 'Changes to a page on the company\'s site', endpoint: null },
  grok_news: { label: 'Recent news (Grok, live)', what: 'Live web and X search for the last 7 days, summarised with a source link per item', endpoint: 'xai.responses' },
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
  if (kind === 'grok_news') {
    const handles = [...t.matchAll(/@(\w{1,15})/g)].map((m) => m[1]).slice(0, 20), name = t.replace(/@\w{1,15}/g, '').replace(/\s+/g, ' ').trim();
    if (!name) throw new SignalError('Give the company name, optionally followed by X handles, like: Mercor @mercor_ai');
    return { target: [name.slice(0, 80), ...handles.map((h) => `@${h}`)].join(' '), label: label || name.slice(0, 80) };
  }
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
  const out = [{ kind: 'news', target: company.name, label: company.name }, { kind: 'papers', target: company.name, label: company.name }, { kind: 'grok_news', target: company.name, label: company.name }];
  if (company.website) { try { out.push({ kind: 'funding', ...checkWatch('funding', company.website) }); } catch {} }
  return out;
}

// ---- treg.to (shared helper in treg.js); its errors become SignalErrors for the watch's status line
async function treg(env, endpoint, opts) {
  try { return await tregCall(env, endpoint, opts); }
  catch (e) { throw new SignalError(e.status === 503 ? 'TREG_TOKEN is not set on the Worker, so signals can\'t be read.' : e.message, e.status || 502); }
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
  const date = dateOf(pick(o, ['published_at', 'publishedAt', 'publishedDate', 'datePublished', 'date_published', 'published', 'date', 'created_at', 'createdAt', 'postedAt', 'posted_at', 'postedDate', 'time', 'timestamp', 'page_age', 'age', 'updated']));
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
  if (k === 'grok_news') return fetchGrok(env, w, company);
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

// ---- Recent news through xAI Grok: one Responses API request with live web search and X search (last 7 days).
// Grok returns JSON items; each must cite a page Grok actually visited (its citations), or it's dropped. The cost is worked
// out from the usage counts Grok reports (tokens, web searches, X posts and profiles fetched) at xAI's listed prices.
export const GROK = { url: 'https://api.grok.com/v1/responses', model: 'grok-4.3', inUsd: 1.25, cachedUsd: 0.20, outUsd: 2.5, webCall: 0.005, xPost: 0.005, xUser: 0.01, maxTurns: 3 };
const ymd = (t) => new Date(t).toISOString().slice(0, 10);
// The system prompt: what HE Pulse needs from Grok. Grok is the live source of truth for what a competitor did, from anyone who
// pushed it first (the competitor, its leaders, people joining or leaving, partners, customers, labs, news), not only its own accounts.
export const GROK_SYSTEM = `You are the live source of truth for HE Pulse, Human Edge's competitor-intelligence tool. Human Edge is an AI data company (expert human data and RL tasks, never-published codebases, enterprise data, gaming and video, language and speech data). The companies you are asked about are its competitors: AI training-data vendors and expert marketplaces.
Your job is to find every major thing that happened at the competitor in the period, wherever it was first pushed: its own website and accounts, posts by its founders and leaders, posts by people announcing they joined or left it, posts by partners, customers or AI labs announcing work with it, and reputable news reports of dated actions. The team needs to see what the competitor is doing: what it launched or published (products, benchmarks, research), who it works with, won or lost (AI labs, customers, partners), where it is expanding or cutting (business units, markets, offices, restructuring), who joined or left it (senior leaders and domain experts), and money raised, invested or spent on acquisitions.
Search the live web and all of X. Never limit X to the competitor's own accounts. Report only facts stated in sources, each cited to the exact page or post you opened and dated from that source. Leave out media talk (interviews, remarks, opinions, predictions, profiles, gossip), speculation and anything that is not an action by the competitor. Answer only with the JSON you are asked for.`;
export function grokRequest(w, company, now = Date.now(), model = GROK.model) {
  const handles = [...w.target.matchAll(/@(\w{1,15})/g)].map((m) => m[1]);
  const name = w.target.replace(/@\w{1,15}/g, '').trim() || company.name;
  const from = ymd(now - 7 * 86400000), to = ymd(now + 86400000);
  // X search is never limited to the company's own accounts: Grok is the source of truth for anything major about the company on X,
  // whoever posts it (the company, its leaders, people joining or leaving, partners). Handles given on the watch are hints only.
  const x = { type: 'x_search', from_date: from, to_date: to };
  const site = company.website ? String(company.website).replace(/^https?:\/\/(www\.)?/, '').replace(/\/.*$/, '') : null;
  const prompt = `Report the actions ${name}${site ? ` (${site})` : ''}, an AI training-data / AI data company, itself took or published between ${from} and ${ymd(now)}.
${ACTIONS}
How to search: use X search across all of X, not only ${name}'s own accounts. Read posts from this period by ${name}'s official account${handles.length ? ` (known: ${handles.map((h) => '@' + h).join(', ')})` : ''} and its current founders and leaders, and search X for posts by anyone announcing something major about ${name}: people saying they joined or left it (senior or domain-expert roles), and partners, customers or labs announcing work with it. Then search the web for ${site ? `${site} (its blog, newsroom, press pages) and ` : ''}news reports of specific actions.
Allowed sources, in this order: (1) ${name}'s own website, blog, newsroom or docs; (2) posts on X by ${name}'s official account, its current founders and leaders, a person announcing they joined or left ${name}, or a partner, customer or lab announcing work with ${name}; (3) established news outlets (e.g. Reuters, Bloomberg, TechCrunch, The Information, Business Insider, Forbes, Axios, the FT, the WSJ) reporting a specific, dated action by ${name}.
Never use as a source: guides, comparisons, "best/top" lists, directories, reviews, how-tos or explainers, aggregators, SEO, affiliate or marketing blogs, job boards, or any page that covers several companies or only mentions ${name} in passing. If a fact appears only on such a page, find ${name}'s own page or post for it and cite that, or leave it out.
Be careful with other companies or people of the same name. Only facts stated in the source; no opinions or predictions. One item per action (if several outlets report the same one, cite the company's own page or the best report once), with the date the action happened or was announced, from ${from} on. At most 10 items, newest first. If nothing happened, return an empty list.
Return ONLY this JSON: {"items":[{"date":"YYYY-MM-DD","title":"short factual headline about the action","summary":"1-2 factual sentences","type":"one of: ${TYPES.join(' | ')}","event":"short key for the action","url":"the exact link of the source page or post","source_kind":"company site | company X | leader X | person X (joined or left) | partner X | news outlet"}]}`;
  return { model, input: [{ role: 'system', content: GROK_SYSTEM }, { role: 'user', content: prompt }], tools: [{ type: 'web_search' }, x], max_turns: GROK.maxTurns };
}
export function grokCost(usage) {
  const u = usage || {}, t = u.server_side_tool_usage_details || {};
  const inTok = u.input_tokens ?? u.prompt_tokens ?? 0, cached = u.input_tokens_details?.cached_tokens ?? u.cached_prompt_text_tokens ?? 0;
  const outTok = (u.output_tokens ?? u.completion_tokens ?? 0) + (u.output_tokens_details ? 0 : (u.reasoning_tokens ?? 0));
  const usd = ((inTok - cached) * GROK.inUsd + cached * GROK.cachedUsd + outTok * GROK.outUsd) / 1e6
    + (t.web_search_calls || 0) * GROK.webCall + (t.x_posts_fetched || 0) * GROK.xPost + (t.x_users_fetched || 0) * GROK.xUser;
  return { usd: Math.round(usd * 10000) / 10000, web: t.web_search_calls || 0, xPosts: t.x_posts_fetched || 0, xUsers: t.x_users_fetched || 0, inTok, outTok };
}
// The answer text and every link Grok visited or cited.
export function grokParse(body) {
  const texts = [], cited = new Set(Array.isArray(body?.citations) ? body.citations.map(String) : []);
  for (const o of body?.output || []) if (o?.type === 'message') for (const c of o.content || []) if (c?.type === 'output_text') {
    texts.push(String(c.text || ''));
    for (const a of c.annotations || []) if (a?.url) cited.add(String(a.url));
  }
  const text = texts.join('\n') || String(body?.output_text || '');
  const m = text.replace(/\[\[\d+\]\]\([^)]*\)/g, '').match(/\{[\s\S]*\}/);
  let items = [];
  try { items = JSON.parse(m ? m[0] : text)?.items || []; } catch { items = []; }
  return { items: Array.isArray(items) ? items : [], cited, raw: text };
}
const sameLink = (a, b) => { const n = (u) => String(u).replace(/^https?:\/\/(www\.|mobile\.)?/, '').replace(/twitter\.com/, 'x.com').replace(/[?#].*$/, '').replace(/\/+$/, '').toLowerCase(); return n(a) === n(b); };
// ---- The date an item was published, from the source itself (not from Grok, which can be wrong):
//   X posts: from the post's id (its first bits are the time it was posted).
//   Web pages: the article's datePublished in its structured data (Article, BlogPosting, NewsArticle… but never the page's
//   own WebPage timestamp, which is when the page was served), then article:published_time / og / date meta tags, then <time>.
const ARTICLE = /^(Article|NewsArticle|BlogPosting|TechArticle|ScholarlyArticle|Report|PressRelease|AnalysisNewsArticle|ReportageNewsArticle|SocialMediaPosting|Blog)$/;
export function xPostDate(url) {
  const id = String(url).match(/\/status\/(\d{15,20})/)?.[1];
  if (!id) return null;
  const ms = Number(BigInt(id) >> 22n) + 1288834974657;
  return ms > 1.2e12 && ms < Date.now() + 86400000 ? new Date(ms).toISOString() : null;
}
export function pageDate(html) {
  const h = String(html);
  const found = [];
  for (const m of h.matchAll(/<script[^>]+application\/ld\+json[^>]*>([\s\S]*?)<\/script>/gi)) {
    let j; try { j = JSON.parse(m[1].trim()); } catch { continue; }
    const walk = (o) => {
      if (!o || typeof o !== 'object') return;
      if (Array.isArray(o)) return o.forEach(walk);
      const types = [].concat(o['@type'] || []).map(String);
      if (types.some((t) => ARTICLE.test(t)) && o.datePublished) found.push(o.datePublished);
      for (const k of ['@graph', 'mainEntity', 'mainEntityOfPage', 'hasPart', 'itemListElement']) if (o[k] && typeof o[k] === 'object') walk(o[k]);
    };
    walk(j);
  }
  const meta = (re) => h.match(re)?.[1];
  const candidates = [found[0],
    meta(/<meta[^>]+(?:property|name)=["'](?:article:published_time|og:published_time|og:article:published_time)["'][^>]*content=["']([^"']+)/i),
    meta(/<meta[^>]+content=["']([^"']+)["'][^>]*(?:property|name)=["']article:published_time["']/i),
    meta(/<meta[^>]+(?:name|itemprop)=["'](?:datePublished|date|pubdate|publishdate|DC\.date\.issued|parsely-pub-date|sailthru\.date)["'][^>]*content=["']([^"']+)/i),
    meta(/<time[^>]+datetime=["']([^"']+)["'][^>]*>/i)];
  for (const c of candidates) { const d = dateOf(c); if (d) return d; }
  return null;
}
async function sourceDate(url) {
  const x = xPostDate(url);
  if (x) return { date: x, from: 'x' };
  try {
    const res = await fetch(url, { headers: { 'user-agent': 'HE-Pulse date check', accept: 'text/html,*/*' }, redirect: 'follow', signal: AbortSignal.timeout(10000) });
    if (!res.ok) return null;
    const d = pageDate((await res.text()).slice(0, 600000));
    return d ? { date: d, from: 'page' } : null;
  } catch { return null; }
}

// What kind of source an item comes from, or null when it isn't an account-level source: the company's own site, an X post,
// or a news outlet. Pages that look like guides, comparisons, lists, reviews or directories are refused unless they're on the
// company's own site, whatever Grok says they are.
const GENERIC = /(^|[\/\-_.])(guides?|compared|comparisons?|vs|versus|best|top-?\d+|reviews?|alternatives?|directory|listicles?|how-to|what-is|explained|ultimate|roundup|ranking|rankings)([\/\-_.]|$)/i;
const GENERIC_TITLE = /\b(guide|compared|comparison|vs\.?|versus|best|top \d+|review|alternatives|directory|explained|roundup)\b/i;
export function sourceKind(x, url, company) {
  let u; try { u = new URL(url); } catch { return null; }
  const host = u.hostname.replace(/^(www|mobile)\./, '').toLowerCase();
  const own = company?.website ? String(company.website).replace(/^https?:\/\/(www\.)?/, '').replace(/\/.*$/, '').toLowerCase() : null;
  if (own && (host === own || host.endsWith('.' + own))) return 'Company site';
  if (host === 'x.com' || host === 'twitter.com') {
    if (!/\/status\/\d+/.test(u.pathname)) return null; // a profile, not a post
    const k = String(x?.source_kind || '');
    return /leader/i.test(k) ? 'Leader on X' : /person|joined|left/i.test(k) ? 'Person on X' : /partner|customer|lab/i.test(k) ? 'Partner on X' : 'Company on X';
  }
  if (GENERIC.test(u.pathname) || GENERIC_TITLE.test(String(x?.title || '') + ' ' + u.pathname.replace(/[-_/]/g, ' '))) return null;
  return /news/i.test(x?.source_kind || '') ? 'News' : null; // anything else must be called a news outlet by Grok
}

async function fetchGrok(env, w, company) {
  if (!env.XAI_API_KEY) throw new SignalError('XAI_API_KEY is not set on the Worker, so live news can\'t be read yet.', 503);
  let res;
  try {
    res = await fetch(GROK.url, {
      method: 'POST', headers: { authorization: `Bearer ${env.XAI_API_KEY}`, 'content-type': 'application/json' },
      body: JSON.stringify(grokRequest(w, company, Date.now(), env.GROK_MODEL || GROK.model)), signal: AbortSignal.timeout(120000),
    });
  } catch (e) { throw new SignalError(e?.name === 'TimeoutError' ? 'Grok didn\'t answer within 2 minutes. Try again.' : `Grok: ${e?.message || e}`, 502); }
  let body = null; try { body = await res.json(); } catch {}
  if (!res.ok) throw new SignalError(`Grok ${res.status}: ${body?.error?.message || body?.error || body?.message || res.statusText || 'request failed'}`.slice(0, 300), 502);
  const { items, cited } = grokParse(body);
  const cost = grokCost(body?.usage);
  const since = Date.now() - 8 * 86400000;
  const reasons = { uncited: 0, old: 0, not_primary: 0 };
  const out = [];
  for (const x of items.slice(0, 12)) {
    const url = typeof x?.url === 'string' && /^https?:\/\//.test(x.url) ? x.url : null;
    // Only items whose link Grok actually visited or cited (when Grok reports its citations)
    if (!url || (cited.size && ![...cited].some((c) => sameLink(c, url)))) { reasons.uncited++; continue; }
    const date = dateOf(x.date);
    if (!date || Date.parse(date) < since) { reasons.old++; continue; }
    const kind = sourceKind(x, url, company);
    if (!kind) { reasons.not_primary++; continue; } // a guide, comparison, list or other third-party page: not an account-level event
    out.push({ key: url, type: TYPES.includes(x.type) ? x.type : 'Other', title: s(x.title, 200), text: s(x.summary, 600), url, date, author: kind, event: s(x.event, 120) });
  }
  // The date is taken from the source itself where it can be read; an item the source shows as older than the window is dropped.
  const dates = await Promise.all(out.map((x) => sourceDate(x.url)));
  const kept = [];
  out.forEach((x, n) => {
    const d = dates[n];
    if (d) { x.date = d.date; x.dateSource = d.from; if (Date.parse(d.date) < since) { reasons.old++; return; } }
    else x.dateSource = 'grok';
    kept.push(x);
  });
  out.length = 0; out.push(...kept);
  const dropped = reasons.uncited + reasons.old + reasons.not_primary;
  return { cost: cost.usd, costDetail: { ...cost, dropped: reasons }, dropped, items: out, sorted: true, raw: grokParse(body).raw.slice(0, 20000) };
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

// ---- sorting with the model: an action by this company? which type? which event (to keep one item per event)?
const SORT = `You sort items for a tool that tracks what AI training and AI data companies do.
${ACTIONS}
For each item decide:
- "keep": true only if the item is really about the named company (watch for other companies or people with similar names) AND reports an action as above.
- "type": one of ${TYPES.join('; ')} (as above; "Other" only for a kept action that fits none).
- "event": a short key for the underlying event, the same for every article about it (e.g. "scale layoffs frontier data team dec 2026"), so repeats can be dropped.
- "title": a short factual headline about the action (no opinions), or null if the item already has a clear one.
Return ONLY {"items":[{"i":0,"keep":true,"type":"…","event":"…","title":null}, …]} with one entry per item, same order.`;
async function sortItems(env, company, items) {
  if (!items.length || !env.OPENROUTER_API_KEY) return items.map((x) => ({ ...x, about: true, type: x.type || 'Other', event: null }));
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
      const keep = x.needsTitle ? true : a.keep !== undefined ? a.keep !== false : a.about !== false; // website changes are always kept
      out.push({ ...x, about: keep, type, event: s(a.event, 120), title: x.title || s(a.title, 200) });
    });
  }
  return out;
}

const hash = async (t) => [...new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(t)))].slice(0, 10).map((b) => b.toString(16).padStart(2, '0')).join('');

// Checks one watch and saves its new signals. Returns counts.
const logCheck = (db, w, now, r) => db.prepare(`INSERT INTO signal_checks (id, watch_id, competitor_id, kind, checked_at, found, added, dropped, cost, usage, error, raw)
  VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, ?12)`).bind(r.id, w.id, w.competitor_id, w.kind, now, r.found ?? null, r.added ?? null, r.dropped ?? null,
  typeof r.cost === 'number' ? r.cost : null, r.usage ? JSON.stringify(r.usage) : null, r.error ?? null, r.raw ?? null).run();

export async function checkWatchNow(env, w, company) {
  const db = env.DB, now = Date.now(), checkId = `chk-${now.toString(36)}-${crypto.randomUUID().slice(0, 6)}`;
  try {
    const got = await fetchWatch(env, w, company);
    let items = got.items;
    if (!got.sorted || items.some((x) => x.needsTitle)) items = await sortItems(env, company, items);
    else items = items.map((x) => ({ ...x, about: true }));
    let added = 0, skipped = 0;
    const stmts = [];
    // one item per event: repeats in this check, or of an event already stored for this company in the last 30 days, are skipped
    const norm = (e) => String(e || '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
    const seen = new Set((await db.prepare('SELECT event FROM signals WHERE competitor_id = ?1 AND event IS NOT NULL AND found_at > ?2').bind(w.competitor_id, now - 30 * 86400000).all()).results.map((r) => norm(r.event)));
    for (const x of items) {
      if (!x.about) { skipped++; continue; }
      const ev = norm(x.event);
      if (ev) { if (seen.has(ev) && !(await db.prepare('SELECT 1 FROM signals WHERE id = ?1').bind(`${w.competitor_id}:${await hash(x.key || x.url || `${x.title}|${x.text}`)}`).first())) { skipped++; continue; } seen.add(ev); }
      const key = x.key || x.url || (await hash(`${x.title}|${x.text}`));
      const id = `${w.competitor_id}:${await hash(key)}`;
      stmts.push(db.prepare(`INSERT OR IGNORE INTO signals (id, competitor_id, watch_id, kind, type, title, text, url, author, published_at, found_at, check_id, last_seen_at, date_source, event)
        VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, ?12, ?11, ?13, ?14)`)
        .bind(id, w.competitor_id, w.id, w.kind, x.type || 'Other', x.title, x.text, x.url, x.author, x.date, now, checkId, x.dateSource || null, x.event || null));
      // found again: when it was last seen, and its date if this time it came from the source itself
      stmts.push(db.prepare(`UPDATE signals SET last_seen_at = ?2, published_at = CASE WHEN ?3 IN ('page', 'x') THEN ?4 ELSE published_at END,
        date_source = CASE WHEN ?3 IN ('page', 'x') THEN ?3 ELSE date_source END WHERE id = ?1`).bind(id, now, x.dateSource || null, x.date));
    }
    if (stmts.length) {
      const before = (await db.prepare('SELECT COUNT(*) AS n FROM signals WHERE watch_id = ?1').bind(w.id).first())?.n ?? 0;
      for (let i = 0; i < stmts.length; i += 100) await db.batch(stmts.slice(i, i + 100));
      const after = (await db.prepare('SELECT COUNT(*) AS n FROM signals WHERE watch_id = ?1').bind(w.id).first())?.n ?? 0;
      added = after - before;
    }
    await db.prepare('UPDATE signal_watches SET last_checked_at = ?2, next_check_at = ?2 + 7 * 86400000, last_error = NULL, found = ?3, snapshot = COALESCE(?4, snapshot), last_cost = ?5 WHERE id = ?1')
      .bind(w.id, now, items.length - skipped, got.snapshot ?? null, typeof got.cost === 'number' ? got.cost : null).run();
    const r = { watch: w.id, check: checkId, found: items.length, added, skipped, first: !!got.first, cost: got.cost ?? null, ...(got.costDetail ? { usage: got.costDetail, dropped: got.dropped } : {}) };
    await logCheck(db, w, now, { id: checkId, ...r, found: items.length - skipped, dropped: (got.dropped || 0) + skipped, raw: got.raw });
    return r;
  } catch (e) {
    const msg = String(e?.message || e).slice(0, 300);
    await db.prepare('UPDATE signal_watches SET last_checked_at = ?2, next_check_at = ?2 + 86400000, last_error = ?3 WHERE id = ?1').bind(w.id, now, msg).run();
    try { await logCheck(db, w, now, { id: checkId, error: msg }); } catch {}
    return { watch: w.id, check: checkId, error: msg };
  }
}

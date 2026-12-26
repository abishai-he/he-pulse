// Reads one job description into fixed fields with an open-weight chat model on OpenRouter (key: OPENROUTER_API_KEY).
// Only facts stated in the posting are kept; anything not stated stays empty. Routed only to providers that keep no data.

export const MODEL = 'openai/gpt-oss-120b';
// Bumped when the reading rules change: a breakdown made under older rules is redone when its posting is read again.
export const RULES_V = 2; // 2 (26 Dec 2026): role kinds defined, "Data collection or research contributor" added, board context
const URL_ = 'https://openrouter.ai/api/v1/chat/completions';

export const DOMAINS = [
  'Languages & Linguistics', 'Mathematics', 'Physics', 'Chemistry', 'Biology & Life Sciences', 'Medicine & Healthcare',
  'Finance & Accounting', 'Law', 'Business & Economics', 'Software & Coding', 'Hardware & GPUs', 'Engineering',
  'Data Science & ML', 'Humanities & Social Sciences', 'Writing & Creative', 'Audio, Music & Voice', 'Images, Design & Video',
  'Safety & Red-teaming', 'Generalist', 'Other',
];
export const ROLE_KINDS = ['AI tutor or trainer', 'Annotator or labeler', 'Expert reviewer or rater', 'Data collection or research contributor', 'Human data operations or engineering', 'Not a data role'];
export const MODALITIES = ['Text', 'Audio & speech', 'Images', 'Video', 'Code', 'Multimodal'];
export const EDU = ['None stated', 'High school', 'Associate', 'Bachelor', 'Master', 'PhD', 'Professional degree (MD, JD, CPA…)'];
const EMP = ['Temporary', 'Contract', 'Freelance', 'Permanent', 'Internship'];
const SCHED = ['Full-time', 'Part-time', 'Full-time or part-time'];

const SYSTEM = `You read job postings published by AI data and AI lab companies and extract facts into JSON for a competitor-intelligence tool.
Rules:
- Extract only what the posting states. Never guess. Use null or [] when something isn't stated.
- Keep each list item short (1-6 words), in the posting's own terms, without duplicates.
- "domain" is the field of expertise the hire brings, picked from: ${DOMAINS.join('; ')}. A language tutor is "Languages & Linguistics" even when the data is audio. GPU, CUDA, chip or kernel work is "Hardware & GPUs".
- "subdomain" names the specialism inside the domain, as specific as the posting allows (e.g. "Maltese", "GPU kernel engineering", "Derivatives pricing", "Organic chemistry").
- "role_kind" is one of these (most postings on these boards are paid expert or contributor work for AI data, whatever the job title):
  · "AI tutor or trainer": writes prompts, answers, solutions or explanations to train AI models, or teaches them a skill (RLHF, SFT data).
  · "Annotator or labeler": labels, tags, transcribes, segments or classifies data.
  · "Expert reviewer or rater": evaluates, grades, ranks, fact-checks or red-teams AI outputs.
  · "Data collection or research contributor": records, creates or collects data (audio, video, photos, writing, surveys, tasks), or does research, analysis or project work for the company's clients (often AI labs), as a paid contributor.
  · "Human data operations or engineering": the company's own staff who run data work (project or programme managers, contributor QA leads, recruiters for experts, data-pipeline engineers).
  · "Not a data role": ONLY the company's own corporate jobs with no part in producing or running AI data work (e.g. sales, marketing, finance, legal, HR, office roles, engineers building its own product).
  A paid expert, fellow, contractor or project opportunity (hourly or per task, "help train AI", "for leading AI labs" or "for our clients") is never "Not a data role", even when its title reads like an ordinary job (e.g. "Luxury Travel Advisor - Expert", "Insurance Service Manager", "Corporate Finance Analyst"): pick the kind that fits its tasks. When unsure, choose a data kind, not "Not a data role".
- "modality" lists the kinds of data worked on, from: ${MODALITIES.join('; ')}.
- "specifics" are the most specific, distinctive requirements (e.g. "CUDA kernel optimisation", "CEFR C1 Maltese", "Prosody annotation", "12+ years GPU kernels").
- "experience.min_years" is the smallest number of years asked for (a number), or null. Put the area of that experience in "experience.area".
- "education.level" is the minimum level asked for, one of: ${EDU.join('; ')}. "education.required" is true if it is a basic requirement, false if only preferred.
- "locations" lists every place the hire may work from: country (full English name), city or null, and remote true/false.
- "languages" lists languages asked for, with the level as written (e.g. "CEFR C1", "Native", "Fluent").
- "employment.type" is one of: ${EMP.join('; ')}; "employment.schedule" is one of: ${SCHED.join('; ')}; "employment.length" as written (e.g. "6 months").
- "pay" only if numbers are stated. "visa_sponsorship" is true, false or null.
- "spec_line" is one plain line built only from the extracted facts, most specific first, e.g. "Maltese voice and language tutor · CEFR C1+ Maltese, B2+ English · Remote, United Kingdom · 6-month temporary".
Return ONLY this JSON object:
{"role_kind":"","domain":"","subdomain":"","modality":[],"specifics":[],"skills_required":[],"skills_preferred":[],"tools":[],"certifications":[],
"languages":[{"language":"","level":""}],"experience":{"min_years":null,"max_years":null,"area":null,"text":null},
"education":{"level":"","fields":[],"required":null,"text":null},"locations":[{"country":"","city":null,"remote":true}],
"employment":{"type":null,"schedule":null,"length":null,"hours":null},"pay":{"min":null,"max":null,"currency":null,"interval":null,"text":null},
"visa_sponsorship":null,"spec_line":""}`;

const s = (v, n = 160) => (typeof v === 'string' && v.trim() ? v.trim().slice(0, n) : null);
const arr = (v, n = 20, m = 80) => [...new Set((Array.isArray(v) ? v : typeof v === 'string' ? v.split(/[;,]/) : []).map((x) => s(typeof x === 'string' ? x : x?.name || '', m)).filter(Boolean))].slice(0, n);
const num = (v) => { const x = typeof v === 'string' ? parseFloat(v.replace(/[^\d.]/g, '')) : v; return typeof x === 'number' && Number.isFinite(x) && x >= 0 && x < 1e7 ? x : null; };
const pick = (v, list, dflt = null) => { const t = s(v, 80); if (!t) return dflt; const l = t.toLowerCase(); return list.find((x) => x.toLowerCase() === l) || list.find((x) => x.toLowerCase().startsWith(l) || l.startsWith(x.toLowerCase().split(' ')[0])) || dflt; };
const bool = (v) => (v === true || v === 'true' ? true : v === false || v === 'false' ? false : null);

// The model's JSON → the stored fields, with every value checked against its list or type.
export function normalise(o) {
  if (Array.isArray(o)) o = o[0];
  if (o && typeof o === 'object' && !o.domain && typeof o.response === 'object') o = o.response;
  if (!o || typeof o !== 'object') throw new Error('The model did not return an object.');
  const exp = o.experience || {}, edu = o.education || {}, emp = o.employment || {}, pay = o.pay || {};
  return {
    role_kind: pick(o.role_kind, ROLE_KINDS, 'AI tutor or trainer'),
    domain: pick(o.domain, DOMAINS, 'Other'),
    subdomain: s(o.subdomain, 80),
    modality: arr(o.modality, 6).map((m) => pick(m, MODALITIES)).filter(Boolean),
    specifics: arr(o.specifics, 12, 100),
    skills_required: arr(o.skills_required, 25),
    skills_preferred: arr(o.skills_preferred, 25),
    tools: arr(o.tools, 15),
    certifications: arr(o.certifications, 10),
    languages: (Array.isArray(o.languages) ? o.languages : []).map((l) => (typeof l === 'string' ? { language: s(l, 40), level: null } : { language: s(l?.language, 40), level: s(l?.level, 40) })).filter((l) => l.language).slice(0, 10),
    experience: { min_years: num(exp.min_years), max_years: num(exp.max_years), area: s(exp.area, 120), text: s(exp.text, 300) },
    education: { level: pick(edu.level, EDU, 'None stated'), fields: arr(edu.fields, 8), required: bool(edu.required), text: s(edu.text, 300) },
    locations: (Array.isArray(o.locations) ? o.locations : []).map((l) => (typeof l === 'string' ? { country: s(l, 60), city: null, remote: null } : { country: s(l?.country, 60), city: s(l?.city, 60), remote: bool(l?.remote) })).filter((l) => l.country || l.city).slice(0, 30),
    employment: { type: pick(emp.type, EMP), schedule: pick(emp.schedule, SCHED), length: s(emp.length, 60), hours: s(emp.hours, 60) },
    pay: { min: num(pay.min), max: num(pay.max), currency: s(pay.currency, 8), interval: s(pay.interval, 20), text: s(pay.text, 120) },
    visa_sponsorship: bool(o.visa_sponsorship),
    spec_line: s(o.spec_line, 300),
  };
}

const parseJSON = (t) => {
  const x = String(t || '').trim().replace(/^```(?:json)?\s*/i, '').replace(/```$/, '').trim();
  return JSON.parse(x);
};

// gpt-oss is a reasoning model: low effort is plenty for filling in fields and much faster. Each call gets CHAT_MS, so one
// stuck reply fails that posting (it can be retried) instead of holding up the rest.
const CHAT_MS = 75000;
async function chat(env, messages, temperature, maxTokens = 3000) {
  let res;
  try {
    res = await fetch(URL_, {
      method: 'POST',
      headers: { authorization: `Bearer ${env.OPENROUTER_API_KEY}`, 'content-type': 'application/json', 'x-title': 'HE Pulse' },
      body: JSON.stringify({ model: env.MODEL || MODEL, messages, temperature, max_tokens: maxTokens, reasoning: { effort: 'low' }, response_format: { type: 'json_object' }, provider: { data_collection: 'deny' } }),
      signal: AbortSignal.timeout(CHAT_MS),
    });
  } catch (e) {
    if (e?.name === 'TimeoutError' || e?.name === 'AbortError') throw new Error(`The model didn't answer within ${CHAT_MS / 1000} seconds. Try again.`);
    throw e;
  }
  let j = null;
  try { j = await res.json(); } catch {}
  if (!res.ok || j?.error) throw new Error(`OpenRouter ${res.status}: ${j?.error?.message || res.statusText || 'request failed'}`.slice(0, 300));
  return { text: j?.choices?.[0]?.message?.content ?? '', model: j?.model || env.MODEL || MODEL, usage: j?.usage || null };
}

// Any JSON task on the same model (used by Signals): returns the parsed object, with one corrective retry.
export async function chatJSON(env, system, user, maxTokens = 3000) {
  if (!env.OPENROUTER_API_KEY) throw new Error('OPENROUTER_API_KEY is not set on the Worker.');
  const messages = [{ role: 'system', content: system }, { role: 'user', content: user }];
  let r = await chat(env, messages, 0, maxTokens);
  try { return parseJSON(r.text); } catch (e) {
    r = await chat(env, [...messages, { role: 'assistant', content: String(r.text).slice(0, 4000) }, { role: 'user', content: `That was not valid JSON (${String(e.message).slice(0, 120)}). Return ONLY the JSON.` }], 0.3, maxTokens);
    return parseJSON(r.text);
  }
}

// One posting → fields. One corrective retry when the reply isn't valid JSON.
export async function analyseJob(env, job) {
  if (!env.OPENROUTER_API_KEY) throw new Error('OPENROUTER_API_KEY is not set on the Worker.');
  const user = [
    job.context && `Board: ${job.context}`,
    `Title: ${job.title}`,
    job.location && `Listed location: ${job.location}`,
    job.meta && Object.keys(job.meta).length && `Board fields: ${Object.entries(job.meta).filter(([, v]) => v != null && v !== '').map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(', ') : v}`).join('; ')}`,
    '', 'Posting:', String(job.content || '').slice(0, 14000),
  ].filter((x) => x !== null && x !== undefined && x !== false).join('\n');
  const messages = [{ role: 'system', content: SYSTEM }, { role: 'user', content: user }];
  let r = await chat(env, messages, 0);
  try {
    return { fields: { ...normalise(parseJSON(r.text)), rules_v: RULES_V }, model: r.model, usage: r.usage };
  } catch (e) {
    r = await chat(env, [...messages, { role: 'assistant', content: String(r.text).slice(0, 4000) }, { role: 'user', content: `That was not valid: ${String(e.message).slice(0, 200)}. Return ONLY the JSON object in the required shape.` }], 0.3);
    return { fields: { ...normalise(parseJSON(r.text)), rules_v: RULES_V }, model: r.model, usage: r.usage };
  }
}

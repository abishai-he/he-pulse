// treg.to: one key (TREG_TOKEN, sent as X-Treg-Token) for many providers' APIs, paid per call.
// POST https://treg.to/call/<endpoint-id> with a JSON body, or GET with query parameters.
export class TregError extends Error { constructor(msg, status = 502) { super(msg); this.status = status; } }

export async function treg(env, endpoint, { body = null, query = null, maxCost = '0.05' } = {}) {
  if (!env.TREG_TOKEN) throw new TregError('TREG_TOKEN is not set on the Worker.', 503);
  const qs = query ? `?${new URLSearchParams(query)}` : '';
  const res = await fetch(`https://treg.to/call/${endpoint}${qs}`, {
    method: body ? 'POST' : 'GET',
    headers: { 'x-treg-token': env.TREG_TOKEN, 'x-treg-route-max-cost': maxCost, ...(body ? { 'content-type': 'application/json' } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  const text = await res.text();
  let j = null; try { j = JSON.parse(text); } catch {}
  const msg = j?.error?.message || (typeof j?.error === 'string' ? j.error : null) || j?.detail || j?.message;
  if (!res.ok) throw new TregError(`treg ${res.status}: ${msg || text.slice(0, 160) || res.statusText}`.slice(0, 300), res.status === 401 || res.status === 402 ? res.status : 502);
  // Provider-native answers can carry their own failure inside a 200.
  if (j && typeof j.status === 'number' && j.status >= 400) throw new TregError(`treg (provider ${j.status}): ${msg || 'request failed'}`.slice(0, 300));
  // The real charge: x-treg-cost-micro is in millionths of a dollar (a catalog price can differ, e.g. $0.004 not $0.001).
  const micro = Number(res.headers.get('x-treg-cost-micro'));
  const cost = Number.isFinite(micro) && res.headers.has('x-treg-cost-micro') ? micro / 1e6 : (typeof j?.cost === 'number' ? j.cost : null);
  return { body: j ?? text, cost };
}

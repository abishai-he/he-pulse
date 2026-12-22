"""Runs HE Pulse locally at http://localhost:8787 (no Node or Wrangler needed).

The real Worker code runs in headless Chromium; this script passes browser requests to it.
- Storage: a SQLite file standing in for D1, at .local/he-pulse.db (kept between runs).
- Job boards: fetched live from their public APIs.
- Model: uses OPENROUTER_API_KEY from .dev.vars (a line OPENROUTER_API_KEY=...) or the environment.
  Without a key, postings are read by a local stand-in (labelled "local stand-in" in the app), not a real model.
- Sign-in is skipped locally: every request is treated as signed in.
- The hourly schedule runs every hour while this is running.

Usage: python3 test/local.py   then open http://localhost:8787
"""
import base64, json, os, sqlite3, sys, time, urllib.request
from http.server import HTTPServer, BaseHTTPRequestHandler
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'test'))
import harness as H  # reuses the stand-in reader

PORT = 8787
ORIGIN = 'https://hep.test'
os.makedirs(os.path.join(ROOT, '.local'), exist_ok=True)
DB = sqlite3.connect(os.path.join(ROOT, '.local', 'he-pulse.db'), check_same_thread=False)
DB.row_factory = sqlite3.Row
H.CALLS['bad_json_once'] = False

def setting(name):
    v = os.environ.get(name, '')
    dv = os.path.join(ROOT, '.dev.vars')
    if not v and os.path.isfile(dv):
        for line in open(dv):
            if line.strip().startswith(name + '='):
                v = line.split('=', 1)[1].strip().strip('"\'')
    return v
KEY, EXA, APIFY, TREG = setting('OPENROUTER_API_KEY'), setting('EXA_API_KEY'), setting('APIFY_TOKEN'), setting('TREG_TOKEN')

def sql(q, params, mode):
    params = [None if p is None else (int(p) if isinstance(p, bool) else p) for p in (params or [])]
    cur = DB.execute(q, params)
    rows = [dict(r) for r in cur.fetchall()] if cur.description else []
    DB.commit()
    return {'results': rows, 'meta': {'changes': cur.rowcount}}

def route_out(route):
    url = route.request.url
    if url.startswith('https://openrouter.ai/'):
        if KEY:  # pass through to the real model
            req = urllib.request.Request(url, data=route.request.post_data_buffer, method='POST',
                                         headers={'Authorization': f'Bearer {KEY}', 'Content-Type': 'application/json', 'X-Title': 'HE Pulse (local)'})
            try:
                with urllib.request.urlopen(req, timeout=120) as r: return route.fulfill(status=r.status, content_type='application/json', body=r.read())
            except urllib.error.HTTPError as e: return route.fulfill(status=e.code, content_type='application/json', body=e.read())
        out = H.fake_model(json.loads(route.request.post_data))
        out['model'] = 'local stand-in (no OpenRouter key)'
        return route.fulfill(status=200, content_type='application/json', body=json.dumps(out))
    if url.startswith('https://treg.to/'):  # treg.to: passed through with the key from .dev.vars
        h = {k: v for k, v in route.request.headers.items() if k.lower() in ('content-type', 'x-treg-route-max-cost')}
        h['X-Treg-Token'] = TREG
        req = urllib.request.Request(url, data=route.request.post_data_buffer if route.request.method != 'GET' else None, method=route.request.method, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return route.fulfill(status=r.status, headers={**{k: v for k, v in r.headers.items() if k.lower().startswith('x-treg') or k.lower() == 'content-type'}, 'access-control-allow-origin': '*', 'access-control-expose-headers': '*'}, body=r.read())
        except urllib.error.HTTPError as e: return route.fulfill(status=e.code, content_type='application/json', body=e.read())
    if url.startswith('https://api.apify.com/'):  # Apify: passed through with the token from .dev.vars
        req = urllib.request.Request(url, data=route.request.post_data_buffer if route.request.method != 'GET' else None, method=route.request.method,
                                     headers={'Authorization': f'Bearer {APIFY}', 'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=120) as r: return route.fulfill(status=r.status, content_type='application/json', body=r.read())
        except urllib.error.HTTPError as e: return route.fulfill(status=e.code, content_type='application/json', body=e.read())
    if url.startswith('https://api.exa.ai/'):  # Exa: passed through with the key from .dev.vars (the Worker sends a placeholder)
        req = urllib.request.Request(url, data=route.request.post_data_buffer, method='POST', headers={'x-api-key': EXA, 'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=120) as r: return route.fulfill(status=r.status, content_type='application/json', body=r.read())
        except urllib.error.HTTPError as e: return route.fulfill(status=e.code, content_type='application/json', body=e.read())
    if any(h in url for h in ('boards-api.greenhouse.io', 'api.ashbyhq.com', 'api.lever.co')):
        req = urllib.request.Request(url, headers={'User-Agent': 'HE-Pulse local', 'Accept': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=60) as r: return route.fulfill(status=r.status, content_type='application/json', body=r.read())
        except urllib.error.HTTPError as e: return route.fulfill(status=e.code, content_type='application/json', body=e.read())
    if url.startswith(ORIGIN + '/public/'):
        fp = os.path.join(ROOT, url[len(ORIGIN) + 1:].split('?')[0])
        if os.path.isfile(fp):
            ct = 'text/html; charset=utf-8' if fp.endswith('.html') else 'font/woff2' if fp.endswith('.woff2') else 'application/octet-stream'
            return route.fulfill(status=200, content_type=ct, body=open(fp, 'rb').read())
        return route.fulfill(status=404, body='')
    if url.startswith(ORIGIN + '/src/'):
        return route.fulfill(status=200, content_type='text/javascript', body=open(os.path.join(ROOT, url[len(ORIGIN) + 1:]), 'rb').read())
    if route.request.method == 'GET' and url.startswith(('http://', 'https://')) and not url.startswith(ORIGIN) and route.request.resource_type in ('fetch', 'xhr', 'other'):
        # Website-page signals: the Worker fetches public pages directly
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'HE-Pulse website monitor'}), timeout=60) as r:
                return route.fulfill(status=r.status, content_type=r.headers.get('content-type', 'text/html'), body=r.read())
        except urllib.error.HTTPError as e: return route.fulfill(status=e.code, body=e.read())
        except Exception as e: return route.fulfill(status=502, body=str(e))
    if url == ORIGIN + '/':
        return route.fulfill(status=200, content_type='text/html', body='<!DOCTYPE html><title>worker host</title>')
    return route.fulfill(status=204, body='')

BOOT = """async ({ key, exa, apify, treg }) => {
  const realFetch = window.fetch.bind(window);
  const mod = await import('/src/worker.js');
  const shim = (q) => ({ q, p: [], bind(...a) { return { ...this, p: a }; },
    async all() { return await window.__sql(this.q, this.p, 'all'); },
    async first() { return (await window.__sql(this.q, this.p, 'all')).results[0] ?? null; },
    async run() { return await window.__sql(this.q, this.p, 'run'); } });
  const env = { APP_PASSWORD: 'local', OPENROUTER_API_KEY: key || 'local-stand-in', ...(exa ? { EXA_API_KEY: 'from-dev-vars' } : {}), ...(apify ? { APIFY_TOKEN: 'from-dev-vars' } : {}), ...(treg ? { TREG_TOKEN: 'from-dev-vars' } : {}),
    DB: { prepare: shim, async batch(list) { const out = []; for (const s of list) out.push(await s.all()); return out; } },
    ASSETS: { fetch: async (req) => { const u = new URL(req.url); const p = u.pathname === '/' ? '/index.html' : u.pathname; return realFetch('/public' + p); } } };
  const enc = new TextEncoder(), exp = Date.now() + 3650 * 864e5;
  const k = await crypto.subtle.importKey('raw', enc.encode('local'), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  const mac = btoa(String.fromCharCode(...new Uint8Array(await crypto.subtle.sign('HMAC', k, enc.encode(String(exp)))))).replace(/\\+/g, '-').replace(/\\//g, '_').replace(/=+$/, '');
  window.__cookie = `hep_s=${exp}.${mac}`;
  window.__env = env; window.__mod = mod;
  return true;
}"""

HANDLE = """async ({ method, path, headers, body }) => {
  const url = location.origin + path;
  const init = { method, headers: {} };
  if (body && !['GET', 'HEAD'].includes(method)) init.body = Uint8Array.from(atob(body), (c) => c.charCodeAt(0));
  const r = new Request(url, init), h = new Headers();
  for (const [k, v] of Object.entries(headers)) { try { h.set(k, v); } catch {} }
  h.set('cookie', window.__cookie);
  if (h.has('origin')) h.set('origin', location.origin);
  const req = { url: r.url, method: r.method, headers: h, json: () => r.json(), formData: () => r.formData(), text: () => r.text() };
  const res = await window.__mod.default.fetch(req, window.__env);
  const buf = new Uint8Array(await res.arrayBuffer());
  let s = ''; for (let i = 0; i < buf.length; i += 0x8000) s += String.fromCharCode(...buf.subarray(i, i + 0x8000));
  const out = {}; res.headers.forEach((v, k) => (out[k] = v));
  return { status: res.status, headers: out, body: btoa(s), location: res.headers.get('location') };
}"""

def main():
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context()
        ctx.route('**/*', route_out)
        pg = ctx.new_page()
        pg.expose_function('__sql', sql)
        pg.goto(ORIGIN + '/')
        pg.evaluate(BOOT, {'key': KEY, 'exa': bool(EXA), 'apify': bool(APIFY), 'treg': bool(TREG)})

        class Handler(BaseHTTPRequestHandler):
            def _go(self):
                n = int(self.headers.get('content-length') or 0)
                body = base64.b64encode(self.rfile.read(n)).decode() if n else ''
                hdrs = {k.lower(): v for k, v in self.headers.items() if k.lower() not in ('host', 'cookie', 'content-length', 'connection')}
                try:
                    r = pg.evaluate(HANDLE, {'method': self.command, 'path': self.path, 'headers': hdrs, 'body': body})
                except Exception as e:
                    r = {'status': 500, 'headers': {'content-type': 'text/plain'}, 'body': base64.b64encode(str(e).encode()).decode()}
                data = base64.b64decode(r['body'])
                self.send_response(r['status'])
                for k, v in r['headers'].items():
                    if k.lower() not in ('content-length', 'set-cookie', 'content-encoding', 'transfer-encoding'):
                        self.send_header(k, v.replace(ORIGIN, f'http://localhost:{PORT}'))
                self.send_header('content-length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            do_GET = do_POST = do_PATCH = do_DELETE = _go
            def log_message(self, fmt, *a):
                sys.stdout.write('%s %s\n' % (time.strftime('%H:%M:%S'), fmt % a)); sys.stdout.flush()

        srv = HTTPServer(('127.0.0.1', PORT), Handler)
        srv.timeout = 30
        print(f'HE Pulse running at http://localhost:{PORT}  (model: {"OpenRouter, your key" if KEY else "local stand-in, no OpenRouter key"}; Exa: {"your key" if EXA else "no key"}; Apify: {"your token" if APIFY else "no token"}; treg: {"your key" if TREG else "no key"})', flush=True)
        last_cron = time.time()
        while True:
            srv.handle_request()
            if time.time() - last_cron > 3600:
                last_cron = time.time()
                pg.evaluate("async () => { const p = []; await window.__mod.default.scheduled({}, window.__env, { waitUntil: (x) => p.push(x) }); await Promise.all(p); }")
                print(time.strftime('%H:%M:%S'), 'scheduled run done', flush=True)

if __name__ == '__main__':
    main()

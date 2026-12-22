// One shared password for the whole app. The password is the Worker secret APP_PASSWORD.
// A correct password sets a signed cookie: "<expiry ms>.<HMAC-SHA256 of expiry, keyed by the password>".
// Changing the password signs everyone out. With no APP_PASSWORD set, nothing is served (fail closed).

const COOKIE = 'hep_s';
const DAYS = 30;
const enc = new TextEncoder();

const key = (pw) => crypto.subtle.importKey('raw', enc.encode(pw), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign', 'verify']);
const b64 = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
const unb64 = (s) => Uint8Array.from(atob(s.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0));

async function sign(pw, exp) {
  return `${exp}.${b64(await crypto.subtle.sign('HMAC', await key(pw), enc.encode(String(exp))))}`;
}

export async function signedIn(request, pw) {
  const m = (request.headers.get('cookie') || '').match(new RegExp(`(?:^|;\\s*)${COOKIE}=([^;]+)`));
  if (!m) return false;
  const [exp, mac] = m[1].split('.');
  if (!/^\d+$/.test(exp || '') || Number(exp) < Date.now() || !mac) return false;
  try {
    return await crypto.subtle.verify('HMAC', await key(pw), unb64(mac), enc.encode(exp));
  } catch {
    return false;
  }
}

// Compare passwords without leaking how much matched: compare their HMACs under a random key.
async function same(a, b) {
  const k = await crypto.subtle.generateKey({ name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  const [x, y] = await Promise.all([a, b].map((s) => crypto.subtle.sign('HMAC', k, enc.encode(s))));
  const p = new Uint8Array(x), q = new Uint8Array(y);
  let d = 0;
  for (let i = 0; i < p.length; i++) d |= p[i] ^ q[i];
  return d === 0;
}

const page = (body, status = 200, headers = {}) =>
  new Response(`<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Sign in · HE Pulse</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<link rel="preload" href="/fonts/geist-serif.woff2" as="font" type="font/woff2" crossorigin>
<style>
@font-face{font-family:"Geist Serif";src:url(/fonts/geist-serif.woff2) format("woff2");font-weight:400;font-display:swap}
@font-face{font-family:Geist;src:url(/fonts/geist.woff2) format("woff2");font-weight:100 900;font-display:swap}
:root{color-scheme:light;--ink:#0d1626;--mut:#536079;--line:#dce6f3;--blue:#1766d2;--sky:#6bb3ff;--hot:#b3221a;--serif:"Geist Serif",Georgia,serif;--sh:0 1px 2px #0d16260d,0 10px 26px -16px #1766d24d}
*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:grid;place-items:center;padding:24px;color:var(--ink);font:15px/1.5 Geist,system-ui,sans-serif;
background:radial-gradient(ellipse 70% 620px at 100% 100%,#6bb3ff2e,transparent 70%),radial-gradient(ellipse 60% 420px at 0 0,#e7f1ff,transparent 70%),#fff}
main{width:min(380px,100%)}
.mark{font:400 34px/1 var(--serif);letter-spacing:-.015em;margin:0 0 22px;text-align:center}
.card{background:#fff;border:1px solid var(--line);border-radius:15px;box-shadow:var(--sh);padding:28px 28px 26px;display:grid;gap:18px}
h1{font:400 25px/1.2 var(--serif);letter-spacing:-.01em;margin:0}
.sub{margin:4px 0 0;color:var(--mut);font-size:14px}
label{display:grid;gap:6px;font-size:13px;color:var(--mut)}
input{font:inherit;font-size:15px;color:var(--ink);min-height:44px;border:1px solid #c3d3e8;border-radius:9px;padding:8px 12px;background:#fff;transition:border-color .15s,box-shadow .15s}
input:focus{outline:none;border-color:var(--blue);box-shadow:0 0 0 3px #1766d22e}
button{font:inherit;font-weight:500;min-height:44px;border:1px solid var(--blue);border-radius:9px;background:var(--blue);color:#fff;cursor:pointer;transition:background .15s}
button:hover{background:#1259bb}
button:focus-visible{outline:none;box-shadow:0 0 0 3px #1766d24d}
.err{margin:0;color:var(--hot);font-size:14px}
</style></head><body><main><p class="mark">HE Pulse</p>${body}</main></body></html>`,
    { status, headers: { 'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store', 'x-frame-options': 'DENY', ...headers } });

const loginForm = (err) => page(`<form class="card" method="post" action="/login"><div><h1>Sign in</h1><p class="sub">Enter the team password to continue.</p></div>
<label>Password<input type="password" name="password" autocomplete="current-password" required autofocus${err ? ' aria-invalid="true" aria-describedby="err"' : ''}></label>
${err ? `<p class="err" id="err" role="alert">${err}</p>` : ''}<button>Sign in</button></form>`, err ? 401 : 200);

const cookie = (v, maxAge) => `${COOKIE}=${v}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=${maxAge}`;

// Returns a Response if the request is handled here (login, logout, or refused); null if the request may go on.
export async function gate(request, env) {
  const url = new URL(request.url);
  const pw = env.APP_PASSWORD;
  const api = url.pathname.startsWith('/api/');
  if (!pw) {
    return api
      ? Response.json({ error: 'Sign-in is not set up yet.' }, { status: 503 })
      : page('<div class="card"><h1>Not set up yet</h1><p class="sub">Add APP_PASSWORD to this Worker in Cloudflare.</p></div>', 503);
  }
  // The sign-in page's fonts load before sign-in. Nothing else under /fonts/.
  if (request.method === 'GET' && /^\/fonts\/[a-z-]+\.woff2$/.test(url.pathname)) return null;
  if (url.pathname === '/logout') {
    return new Response(null, { status: 303, headers: { location: '/login', 'set-cookie': cookie('', 0), 'cache-control': 'no-store' } });
  }
  if (url.pathname === '/login') {
    if (request.method === 'GET') return (await signedIn(request, pw)) ? Response.redirect(url.origin + '/', 303) : loginForm();
    if (request.method !== 'POST') return new Response('Use GET or POST.', { status: 405 });
    const origin = request.headers.get('origin');
    if (origin && origin !== url.origin) return new Response('Not allowed from this site.', { status: 403 });
    let given = '';
    try { given = String((await request.formData()).get('password') || ''); } catch {}
    if (!given || !(await same(given, pw))) {
      await new Promise((r) => setTimeout(r, 600)); // slows down guessing
      return loginForm('That password is not right.');
    }
    const exp = Date.now() + DAYS * 864e5;
    return new Response(null, { status: 303, headers: { location: '/', 'set-cookie': cookie(await sign(pw, exp), DAYS * 86400), 'cache-control': 'no-store' } });
  }
  if (await signedIn(request, pw)) return null;
  if (api) return Response.json({ error: 'Sign in first.' }, { status: 401 });
  return Response.redirect(url.origin + '/login', 303);
}

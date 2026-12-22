// A company's logo, from its own website: the icons its home page declares (apple-touch-icon, icon links), then
// /apple-touch-icon.png and /favicon.ico; plus Google's public favicon service, which also has icons for sites that
// refuse automated requests (e.g. mercor.com). The largest image wins (ties go to the site's own), and it is stored as
// a small data URL with the company, so pages show it without fetching anything.

const UA = { 'user-agent': 'HE-Pulse logo fetcher', accept: 'text/html,image/*,*/*;q=0.8' };
const MAX_BYTES = 150_000;

// Width of a PNG, ICO (largest entry), GIF or SVG; JPEG and WebP get a middling guess. 0 if it isn't an image.
export function imageSize(bytes, type = '') {
  const b = bytes;
  if (b.length > 24 && b[0] === 0x89 && b[1] === 0x50 && b[2] === 0x4e && b[3] === 0x47) return (b[16] << 24 | b[17] << 16 | b[18] << 8 | b[19]) >>> 0;
  if (b.length > 6 && b[0] === 0 && b[1] === 0 && b[2] === 1 && b[3] === 0) {
    const n = b[4] | b[5] << 8; let w = 0;
    for (let i = 0; i < n && 6 + i * 16 < b.length; i++) w = Math.max(w, b[6 + i * 16] || 256);
    return w;
  }
  if (b.length > 10 && b[0] === 0x47 && b[1] === 0x49 && b[2] === 0x46) return b[6] | b[7] << 8;
  const head = new TextDecoder().decode(b.slice(0, 400)).toLowerCase();
  if (type.includes('svg') || head.includes('<svg')) return 512;
  if (type.startsWith('image/') && b.length > 500) return 96;
  return 0;
}

const b64 = (bytes) => { let s = ''; for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode(...bytes.subarray(i, i + 0x8000)); return btoa(s); };

async function getImage(url) {
  try {
    const res = await fetch(url, { headers: UA, redirect: 'follow' });
    if (!res.ok) return null;
    const type = (res.headers.get('content-type') || '').split(';')[0].trim().toLowerCase();
    if (type.startsWith('text/html') || type.includes('json')) return null;
    const bytes = new Uint8Array(await res.arrayBuffer());
    if (bytes.length < 80 || bytes.length > MAX_BYTES) return null;
    const size = imageSize(bytes, type);
    if (!size) return null;
    const mime = type.startsWith('image/') ? type : bytes[0] === 0x89 ? 'image/png' : bytes[0] === 0 ? 'image/x-icon' : 'image/svg+xml';
    return { url, size, data: `data:${mime};base64,${b64(bytes)}` };
  } catch { return null; }
}

// Icons the home page declares, biggest first ("sizes" when given; apple-touch-icons count as 180).
export function iconLinks(html, base) {
  const out = [];
  for (const m of String(html).matchAll(/<link\b[^>]*>/gi)) {
    const tag = m[0];
    const rel = (tag.match(/\brel\s*=\s*["']?([^"'>]+)/i) || [])[1]?.toLowerCase() || '';
    if (!/(^|\s)(icon|apple-touch-icon|apple-touch-icon-precomposed|shortcut icon|mask-icon)(\s|$)/.test(rel) && !rel.includes('icon')) continue;
    if (rel.includes('mask-icon')) continue; // single-colour SVG masks look wrong on their own
    const href = (tag.match(/\bhref\s*=\s*["']([^"']+)["']/i) || tag.match(/\bhref\s*=\s*([^\s>]+)/i) || [])[1];
    if (!href || href.startsWith('data:')) continue;
    let url; try { url = new URL(href.replace(/&amp;/g, '&'), base).href; } catch { continue; }
    const sizes = (tag.match(/\bsizes\s*=\s*["']?(\d+)x\d+/i) || [])[1];
    out.push({ url, hint: sizes ? +sizes : rel.includes('apple') ? 180 : 32 });
  }
  return out.sort((a, b) => b.hint - a.hint);
}

export async function fetchLogo(website) {
  let site;
  try { site = new URL(/^https?:\/\//i.test(website) ? website : `https://${website}`); } catch { return null; }
  const domain = site.hostname.replace(/^www\./, '');
  const tries = [];
  try {
    const res = await fetch(site.href, { headers: UA, redirect: 'follow' });
    if (res.ok && (res.headers.get('content-type') || '').includes('html')) {
      const html = (await res.text()).slice(0, 300_000);
      tries.push(...iconLinks(html, res.url || site.href).slice(0, 4).map((x) => x.url));
    }
  } catch { /* the site refuses or is down: the fallbacks below still run */ }
  tries.push(new URL('/apple-touch-icon.png', site).href, new URL('/favicon.ico', site).href);
  const own = [];
  for (const u of [...new Set(tries)]) {
    const img = await getImage(u);
    if (img) { own.push(img); if (img.size >= 128) break; }
  }
  const google = await getImage(`https://www.google.com/s2/favicons?domain=${encodeURIComponent(domain)}&sz=128`);
  const best = [...own].sort((a, b) => b.size - a.size)[0];
  // Google's service answers a 16 px globe for unknown sites, so it only wins when it is genuinely bigger.
  const pick = best && (!google || best.size >= google.size) ? best : google && google.size > 16 ? google : best;
  return pick ? { logo: pick.data, from: pick.url, size: pick.size } : null;
}

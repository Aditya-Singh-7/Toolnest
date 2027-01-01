#!/usr/bin/env node
// Verifies the SEO-critical parts of the exported site (static HTML in ./out by default).
//   npm run build && npm run verify:seo            (or: node scripts/verify-seo.mjs path/to/out)
// Set NEXT_PUBLIC_SITE_URL to the same value used for the build so canonicals can be compared.
// No dependencies. Exits with code 1 if any ERROR is found. WARN items need a human decision.
import fs from 'node:fs';
import path from 'node:path';

const dir = path.resolve(process.argv[2] || 'out');
const SITE = (process.env.NEXT_PUBLIC_SITE_URL || '').trim().replace(/\/+$/, '');
const errors = [], warns = [];
const err = (m) => errors.push(m), warn = (m) => warns.push(m);
if (!fs.existsSync(dir)) { console.error(`Folder not found: ${dir}. Run the build first.`); process.exit(1); }

const pages = {}; // route -> html
(function walk(d) {
  for (const f of fs.readdirSync(d, { withFileTypes: true })) {
    const p = path.join(d, f.name);
    if (f.isDirectory()) { if (f.name === '_next') continue; walk(p); }
    else if (f.name === 'index.html') { const rel = path.relative(dir, d).split(path.sep).join('/'); pages['/' + (rel ? rel + '/' : '')] = fs.readFileSync(p, 'utf8'); }
  }
})(dir);
const routes = Object.keys(pages).sort();
if (!routes.length) { console.error('No index.html files found.'); process.exit(1); }

const strip = (h) => h.replace(/<script[\s\S]*?<\/script>/g, ' ').replace(/<style[\s\S]*?<\/style>/g, ' ').replace(/<[^>]+>/g, ' ').replace(/&amp;/g, '&').replace(/&nbsp;/g, ' ').replace(/\s+/g, ' ').trim();
const attr = (tag, a) => (tag.match(new RegExp(a + '="([^"]*)"')) || [])[1];
const dec = (s) => (s || '').replace(/&amp;/g, '&').replace(/&quot;/g, '"').replace(/&lt;/g, '<').replace(/&gt;/g, '>');
const titles = new Map(), descs = new Map(), inbound = new Map(routes.map((r) => [r, new Set()]));
const isTool = (r) => r !== '/404/' && !['/', '/tools/', '/about/', '/contact/', '/privacy/', '/terms/', '/disclaimer/'].includes(r) && !/-tools\/$/.test(r);
const isCat = (r) => /-tools\/$/.test(r) || r === '/tools/';
const isInfo = (r) => ['/about/', '/contact/', '/privacy/', '/terms/', '/disclaimer/'].includes(r);

for (const r of routes) {
  if (r === '/404/') continue;
  const h = pages[r];
  const main = (h.match(/<main[^>]*id="app"[^>]*>([\s\S]*?)<\/main>/) || h.match(/<main[^>]*>([\s\S]*?)<\/main>/) || [, ''])[1];
  const title = dec((h.match(/<title>([\s\S]*?)<\/title>/) || [])[1]);
  const desc = dec((h.match(/<meta name="description" content="([^"]*)"/) || [])[1]);
  const canon = dec((h.match(/<link rel="canonical" href="([^"]*)"/) || [])[1]);
  const robots = (h.match(/<meta name="robots" content="([^"]*)"/) || [])[1] || '';
  if ((h.match(/<title>/g) || []).length !== 1) err(`${r}: expected exactly one <title>`);
  if (!title) err(`${r}: missing title`); else { titles.set(title, [...(titles.get(title) || []), r]); if (title.length > 66) warn(`${r}: title is ${title.length} chars (may be truncated)`); }
  if (!desc) err(`${r}: missing meta description`); else { descs.set(desc, [...(descs.get(desc) || []), r]); if (desc.length < 70 || desc.length > 175) warn(`${r}: description is ${desc.length} chars`); }
  if (/noindex/i.test(robots)) err(`${r}: has noindex`);
  if (SITE) { const want = SITE + r; if (canon !== want) err(`${r}: canonical "${canon}" should be "${want}"`); }
  else if (!canon) warn(`${r}: no canonical (NEXT_PUBLIC_SITE_URL not set)`);
  if (/example\.|localhost|127\.0\.0\.1|vercel\.app|\.local\b/.test(canon + (h.match(/property="og:url" content="([^"]*)"/) || [])[0])) err(`${r}: placeholder/dev domain in canonical or og:url`);
  const h1s = (main.match(/<h1[\s>]/g) || []).length; if (h1s !== 1) err(`${r}: expected 1 <h1> in main content, found ${h1s}`);
  const words = strip(main).split(' ').filter(Boolean).length;
  const min = isTool(r) ? 400 : r === '/' ? 250 : isCat(r) ? 50 : 35;
  if (words < min) err(`${r}: only ${words} words of content in the initial HTML (expected ≥ ${min})`);
  if (isTool(r)) {
    const order = ['How it works', 'Similar Tools', 'Good to know'].map((t) => main.indexOf('<h2>' + t + '</h2>'));
    if (order.some((x) => x < 0) || !(order[0] < order[1] && order[1] < order[2])) err(`${r}: section order must be How it works → Similar Tools → Good to know`);
    for (const t of ['Key features', 'Common uses', 'Privacy and processing', 'Frequently asked questions']) if (!main.includes('<h2>' + t + '</h2>')) err(`${r}: missing section "${t}"`);
    // Exactly one label says where files are processed, and nothing else on the page contradicts it.
    const modes = [...main.matchAll(/class="proc" data-mode="(browser|cloud)"/g)].map((m) => m[1]);
    if (modes.length !== 1) err(`${r}: expected 1 processing label, found ${modes.length}`);
    if (modes[0] === 'browser' && /uploaded to our server/i.test(main)) err(`${r}: labelled as browser processing but mentions an upload to our server`);
    if (modes[0] === 'cloud' && /stays? on your device|not uploaded by this site|does not upload your files/i.test(main)) err(`${r}: labelled as cloud processing but says that files stay on the device`);
    if ((main.match(/class="car"/g) || []).length !== 1) err(`${r}: Similar Tools must be exactly one carousel`);
    if (/verified votes|RATING_DEMO/.test(h)) err(`${r}: fake rating text present`);
  }
  // JSON-LD
  const ld = [...h.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g)];
  for (const m of ld) {
    let j; try { j = JSON.parse(m[1]); } catch (e) { err(`${r}: invalid JSON-LD (${e.message})`); continue; }
    for (const o of [].concat(j)) {
      const t = o['@type'];
      if (!['WebSite', 'BreadcrumbList', 'WebApplication'].includes(t)) warn(`${r}: unexpected JSON-LD type ${t}`);
      if (/"(aggregateRating|review|ratingValue|reviewCount|ratingCount)"|FAQPage/.test(JSON.stringify(o))) err(`${r}: JSON-LD contains rating/review/FAQ data`);
      if (/example\.|localhost/.test(JSON.stringify(o))) err(`${r}: placeholder domain in JSON-LD`);
      if (SITE && t === 'BreadcrumbList' && !o.itemListElement.every((x) => String(x.item).startsWith(SITE))) err(`${r}: breadcrumb URLs do not use ${SITE}`);
    }
  }
  if (SITE && !ld.length && !isInfo(r)) err(`${r}: no JSON-LD although the domain is configured`);
  // links
  for (const m of h.matchAll(/<a [^>]*href="([^"#?]*)"[^>]*>/g)) {
    const href = m[1]; if (!href.startsWith('/') || href.startsWith('//')) continue;
    if (href.startsWith('/_next') || /\.(js|css|xml|txt)$/.test(href)) continue;
    if (!pages[href]) err(`${r}: broken internal link ${href}`); else if (href !== r) inbound.get(href).add(r);
  }
  // heading levels inside main must not skip (h1 → h2 → h3)
  let last = 1; for (const m of main.matchAll(/<h([1-6])[\s>]/g)) { const l = +m[1]; if (l > last + 1) { err(`${r}: heading level jumps from h${last} to h${l}`); break; } last = l; }
}
for (const [t, rs] of titles) if (rs.length > 1) err(`duplicate title "${t}" on ${rs.join(', ')}`);
for (const [d, rs] of descs) if (rs.length > 1) err(`duplicate description on ${rs.join(', ')}`);
for (const r of routes) if (r !== '/' && r !== '/404/' && inbound.get(r).size === 0) err(`${r}: orphan page (no internal links point to it)`);
for (const r of routes.filter(isTool)) if (inbound.get(r).size < 3) warn(`${r}: only ${inbound.get(r).size} internal links point here`);

// sitemap + robots
const smPath = path.join(dir, 'sitemap.xml');
if (!fs.existsSync(smPath)) err('sitemap.xml missing');
else {
  const urls = [...fs.readFileSync(smPath, 'utf8').matchAll(/<loc>([^<]+)<\/loc>/g)].map((m) => m[1]);
  if (!urls.length) warn('sitemap.xml is empty (NEXT_PUBLIC_SITE_URL not set)');
  if (new Set(urls).size !== urls.length) err('sitemap.xml has duplicate URLs');
  for (const u of urls) { if (/example\.|localhost/.test(u)) err(`sitemap placeholder domain: ${u}`); if (SITE && !u.startsWith(SITE + '/')) err(`sitemap URL not on ${SITE}: ${u}`); if (!u.endsWith('/')) err(`sitemap URL without trailing slash: ${u}`); }
  if (urls.length) {
    const paths = urls.map((u) => new URL(u).pathname);
    for (const r of routes) if (r !== '/404/' && !paths.includes(r)) err(`${r}: missing from sitemap.xml`);
    for (const p of paths) if (!pages[p]) err(`sitemap lists a page that does not exist: ${p}`);
  }
}
const rb = path.join(dir, 'robots.txt');
if (!fs.existsSync(rb)) err('robots.txt missing');
else { const t = fs.readFileSync(rb, 'utf8'); if (/Disallow:\s*\/\s*$/m.test(t)) err('robots.txt blocks the whole site'); if (SITE && !t.includes(`Sitemap: ${SITE}/sitemap.xml`)) err('robots.txt has no Sitemap line for the configured domain'); }

console.log(`Checked ${routes.length} pages in ${dir}${SITE ? ` against ${SITE}` : ' (no NEXT_PUBLIC_SITE_URL set)'}`);
warns.forEach((w) => console.log('WARN  ' + w));
errors.forEach((e) => console.log('ERROR ' + e));
console.log(`\n${errors.length} error(s), ${warns.length} warning(s)`);
process.exit(errors.length ? 1 : 0);

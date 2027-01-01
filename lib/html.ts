// Static HTML for the content region of every page (<main id="app">).
// It is generated at build time so crawlers get the full page content without running JavaScript.
// public/toolnest.js then only enhances it (tool interface, carousels, search, icons).
// This is plain string templating on purpose: the region is injected with dangerouslySetInnerHTML so React does not
// hydrate (and later fight with) nodes that toolnest.js is allowed to change.
import { TOOLS, CATS, CAT_OF, catOf, TOOL_IDS } from './site';
import { CONTENT, CATEGORY, ALL_TOOLS_PAGE, PRIV, TIPS, TIPC, CLOUD_TIPS, similarTools, TASK, HELP } from './content';
import { byMode, cloudPrivacy, isCloud, label, uploadFaq, CLOUD_NAMES } from './processing';

export const SHORT: Record<string, string> = { 'pdf-tools': 'pdf', 'image-tools': 'image', 'text-tools': 'text', 'developer-tools': 'dev', 'productivity-tools': 'prod', 'calculator-tools': 'calc' };

export const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const toolOf = (id: string) => TOOLS.find((t) => t.id === id)!;
export const nameOf = (id: string) => toolOf(id).title.split(' – ')[0];
const NAMES = TOOLS.map((t) => nameOf(t.id)).sort((a, b) => b.length - a.length);

/** Escapes text and turns the first mention of each other tool's name into a link to that tool. */
export function linkify(text: string, selfId?: string): string {
  const used = new Set<string>();
  const re = new RegExp('(' + NAMES.map((n) => n.replace(/[.*+?^${}()|[\]\\\/]/g, '\\$&')).join('|') + ')', 'g');
  return text.split(re).map((part, i) => {
    if (i % 2 === 0) return esc(part);
    const t = TOOLS.find((x) => nameOf(x.id) === part);
    if (!t || t.id === selfId || used.has(t.id)) return esc(part);
    used.add(t.id);
    return `<a href="/${t.id}/">${esc(part)}</a>`;
  }).join('');
}

const CHK = '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><path d="m8 12 3 3 5-6"/></svg>';
const ARW = (d: string) => `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${d}"/></svg>`;

/* The icon <svg> is added by toolnest.js (data-ic), so the icon set exists in one place only. */
export const card = (id: string) => `<a class="card" data-c="${SHORT[catOf(id)!]}" href="/${id}/"><div class="ic" data-ic="${id}"></div><small class="cl">${esc(CATS[catOf(id)!].title)}</small><h3>${esc(nameOf(id))}</h3><p>${esc(toolOf(id).desc)}</p><span class="go">Open tool →</span></a>`;
export const carousel = (ids: string[], label: string) => `<div class="car" role="region" aria-label="${esc(label)}"><button type="button" class="cb prev" aria-label="Previous tools" disabled>${ARW('m15 18-6-6 6-6')}</button><div class="ct">${ids.map(card).join('')}</div><button type="button" class="cb next" aria-label="Next tools">${ARW('m9 18 6-6-6-6')}</button></div>`;
const crumb = (parts: [string, string?][]) => `<nav class="crumb" aria-label="Breadcrumb"><a href="/">Home</a>${parts.map(([n, h], i) => ' / ' + (h && i < parts.length - 1 ? `<a href="${h}">${esc(n)}</a>` : `<span aria-current="page">${esc(n)}</span>`)).join('')}</nav>`;
const list = (items: string[], selfId?: string) => `<ul>${items.map((x) => `<li>${linkify(x, selfId)}</li>`).join('')}</ul>`;

/* Says where this tool processes files (lib/processing.ts). */
const PROC = { browser: '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>', cloud: '<path d="M17.5 19H7a5 5 0 1 1 .9-9.9A6 6 0 0 1 19.4 11a4 4 0 0 1-1.9 8zM12 17v-5m-2.5 2 2.5-2.5 2.5 2.5"/>' };
const procLabel = (slug: string) => {
  const mode = isCloud(slug) ? 'cloud' : 'browser', [title, text] = label(slug, catOf(slug)!);
  return `<p class="proc" data-mode="${mode}"><svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${PROC[mode]}</svg><span><b>${esc(title)}.</b> ${esc(text)}</span></p>`;
};

/* ---------- tool page ---------- */
export function toolHtml(slug: string): string {
  const c = CONTENT[slug], cat = catOf(slug)!, name = nameOf(slug);
  const fileTool = cat === 'pdf-tools' || cat === 'image-tools', cloud = isCloud(slug);
  const tips = TIPS[slug] || (cloud ? CLOUD_TIPS : TIPC[cat]);
  const limits = cloud ? [...c.limits, 'Files over 25 MB are not uploaded, but can be processed in your browser instead.'] : c.limits;
  const faqs = fileTool && !c.faqs.some(([q]) => /upload/i.test(q)) ? [...c.faqs, uploadFaq(slug)] : c.faqs;
  return `<div class="pgw" data-c="${SHORT[cat]}">${crumb([[CATS[cat].title, `/${cat}/`], [name]])}
<div class="thead"><div><h1>${esc(c.h1)}</h1><p>${linkify(c.intro, slug)}</p>${procLabel(slug)}</div><div class="tart"><div class="tin"></div></div></div>
<div id="tool" data-tool="${slug}"><p class="note" id="tl">Loading tool…</p><noscript><p class="er">This tool needs JavaScript to run in your browser. Please turn JavaScript on and reload the page.</p></noscript></div>
<div class="rate" id="rate"><span>Found a problem, or have an idea for this tool? <a href="/contact/">Tell us</a>.</span></div>
<h2>How it works</h2><ol class="steps">${c.steps.map(([a, b], i) => `<li><i>${i + 1}</i><b>${esc(a)}</b><p>${linkify(b, slug)}</p></li>`).join('')}</ol>
<h2>Similar Tools</h2>${carousel(similarTools(slug, catOf, TOOL_IDS), 'Similar tools')}
<h2>Good to know</h2><div class="tips">${tips.map((x) => `<div>${CHK}<p>${esc(x)}</p></div>`).join('')}</div>
<section class="seo" aria-label="About ${esc(name)}">
<h2>Key features</h2>${list(c.features, slug)}
<h2>${fileTool ? 'Supported formats and limitations' : 'Limitations to know'}</h2>${list(limits, slug)}
<h2>Common uses</h2>${list(c.uses, slug)}
<h2>Privacy and processing</h2><p>${esc(cloud ? cloudPrivacy(slug) : c.privacy || PRIV[cat])}</p>
<h2>Frequently asked questions</h2>${faqs.map(([q, a]) => `<h3>${esc(q)}</h3><p>${linkify(a, slug)}</p>`).join('')}
</section></div>`;
}

/* ---------- category page ---------- */
const DECO: Record<string, string> = { 'pdf-tools': 'merge-pdf', 'image-tools': 'image-converter', 'text-tools': 'word-counter', 'developer-tools': 'json-formatter', 'productivity-tools': 'password-generator', 'calculator-tools': 'percentage-calculator' };
export function categoryHtml(slug: string): string {
  const k = CATEGORY[slug], help = HELP[slug] || [];
  return `<div class="pgw" data-c="${SHORT[slug]}">
<section class="cband"><div class="deco" data-ic="${DECO[slug]}" aria-hidden="true"></div>
<div class="cb-l">${crumb([[CATS[slug].title]])}<h1 class="cat-h1">${esc(k.h1)}</h1><p class="cat-p">${esc(k.intro)}</p></div>
<div class="help"><h2>${help.length > 1 ? 'Not sure which one?' : 'Quick start'}</h2>${help.map(([q, t, l]) => `<a href="/${t}/"><span>${esc(q)}</span><i>${esc(l)}</i></a>`).join('')}</div></section>
<h2 class="cat-h2">All ${CAT_OF[slug].length} ${esc(CATS[slug].title)}</h2>
<div class="grid catgrid">${CAT_OF[slug].map(card).join('')}</div>
<section class="seo" aria-label="About ${esc(CATS[slug].title)}"><h2>What you can do with ${esc(CATS[slug].title)}</h2>${list(k.tasks)}${k.closing ? `<p>${esc(k.closing)}</p>` : ''}</section></div>`;
}

/* ---------- all tools page ---------- */
export function toolsHtml(): string {
  const tc = (id: string) => `<a class="tc" data-c="${SHORT[catOf(id)!]}" href="/${id}/"><span class="ic" data-ic="${id}"></span><span><b>${esc(nameOf(id))}</b><em>${esc(CATS[catOf(id)!].title)}</em><small>${esc(toolOf(id).desc)}</small></span></a>`;
  return `${crumb([['All Tools']])}
<div class="th"><h1 id="th1">${esc(ALL_TOOLS_PAGE.h1)}</h1><p id="th2">${esc(ALL_TOOLS_PAGE.intro)}</p></div>
<div class="tabs" role="tablist" aria-label="Tool categories" id="tb" hidden></div>
<div class="row" id="trow" style="justify-content:center" hidden><input class="search" id="q" type="search" placeholder="Search ${TOOLS.length} tools" aria-label="Search tools" style="max-width:420px"><select id="so" aria-label="Sort tools"><option value="p">Popular</option><option value="a">A–Z</option></select></div>
<p id="cnt" class="note" style="text-align:center">Showing ${TOOLS.length} of ${TOOLS.length} tools</p>
<div class="tgrid" id="gr">${TOOL_IDS.map(tc).join('')}</div>
<section class="seo" aria-label="Browse by category"><h2>Browse by category</h2><ul>${Object.keys(CAT_OF).map((k) => `<li><a href="/${k}/">${esc(CATEGORY[k].h1)}</a>: ${esc(CATS[k].desc)}</li>`).join('')}</ul></section>`;
}

/* ---------- homepage ---------- */
const HR: [string, string, string, string][] = [['PDF Tools', 'pdf-tools', 'var(--red)', '#fff'], ['Image Tools', 'image-tools', 'var(--blue)', '#fff'], ['Text Tools', 'text-tools', 'var(--grn)', '#fff'], ['Developer Tools', 'developer-tools', 'var(--yel)', 'var(--ink)'], ['Productivity Tools', 'productivity-tools', 'var(--vio)', '#fff'], ['Calculator Tools', 'calculator-tools', 'var(--pnk)', 'var(--ink)']];
const WI = (d: string) => `<span class="wi"><svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg></span>`;
const WHY: [string, string, string][] = [
  ['<path d="M20 12v9H4v-9M2 7h20v5H2zM12 22V7M12 7H7.5a2.5 2.5 0 1 1 0-5C11 2 12 7 12 7zM12 7h4.5a2.5 2.5 0 1 0 0-5C13 2 12 7 12 7z"/>', 'Free online tools', 'Use every tool at no cost. There is nothing to buy or unlock.'],
  ['<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>', 'No signup or login', 'Open a tool and start. No account, no email, no forms to fill in.'],
  ['<path d="m5 12 5 5L20 7"/>', 'Easy to use', 'Simple steps and clear previews. Add a file, adjust a setting, download.'],
  ['<path d="M13 2 4 14h7l-1 8 9-12h-7z"/>', 'Quick processing', byMode('Work happens on your own device, so there is no upload wait. Speed depends on your device and file size.', 'Most work happens on your own device, without an upload wait. Speed depends on your device, connection and file size.')],
  ['<circle cx="12" cy="12" r="10"/><path d="M2 12h20M12 2a15 15 0 0 1 0 20M12 2a15 15 0 0 0 0 20"/>', 'Privacy-first processing', byMode('Files are processed in your browser and stay on your device. Each tool page shows where its work happens. Some tools load code libraries online when you first use them.', 'Most tools work in your browser, and your files stay on your device. Some advanced PDF tools upload files to our servers and keep them only temporarily. Each tool page shows which applies.')],
  ['<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>', 'Many tools in one place', 'PDF, image, text, developer and calculator tools, all under one roof.'],
  ['<rect x="2" y="4" width="14" height="11" rx="2"/><path d="M6 19h6M9 15v4"/><rect x="18" y="8" width="4" height="10" rx="1"/>', 'Desktop and mobile', 'Layouts adapt to your screen, so the tools work on phones, tablets and computers.'],
];
const QA: [string, string][] = [
  ['Are the tools free?', 'Yes, every tool on ToolNest is free to use with no sign-up.'],
  ['Are my files uploaded?', byMode('No. At the moment, every tool processes files in your browser, and they stay on your device. If a tool uses cloud processing in future, its page will say so before you add a file.', `Most tools process files in your browser, and they stay on your device. These upload your file when you start them: ${CLOUD_NAMES}. Uploaded files are temporary and are deleted automatically, as the Privacy Policy explains.`)],
  ['Which formats are supported?', 'PDF for the PDF tools; JPG, PNG and WebP for most image tools, with more output formats in the Image Converter.'],
  ['Does it work on mobile?', 'Yes, though very large files may be slow on older phones.'],
];
const fan = (c: string) => `<div class="fp"><i style="background:${c}"></i><u></u><u></u><u></u></div>`;
const FAN = `<div class="fan" aria-hidden="true"><div class="fanbg"></div><div class="fpw f1">${fan('var(--red)')}</div><div class="fpw f2">${fan('var(--blue)')}</div><div class="fpw f3">${fan('var(--grn)')}</div><div class="fanbadge"><span><svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="m5 12 5 5 9-10"/></svg></span>3 files → 1 PDF</div></div>`;
const cap = (x: string) => x.charAt(0).toUpperCase() + x.slice(1);
const SHOW: Record<string, number> = { 'pdf-tools': 6, 'image-tools': 5, 'text-tools': 2, 'developer-tools': 2, 'productivity-tools': 1, 'calculator-tools': 3 };
const bento = () => `<div class="bento">${Object.keys(CAT_OF).map((k) => {
  const n = CAT_OF[k].length, shown = CAT_OF[k].slice(0, SHOW[k]), more = n - shown.length;
  return `<div class="bb b-${SHORT[k]}" data-c="${SHORT[k]}"><div class="deco" data-ic="${DECO[k]}" aria-hidden="true"></div><a class="bt" href="/${k}/"><h3>${esc(k === 'pdf-tools' ? 'PDF' : k === 'image-tools' ? 'Image' : k === 'text-tools' ? 'Text' : k === 'developer-tools' ? 'Developer' : k === 'productivity-tools' ? 'Productivity' : 'Calculators')}</h3><span>${n} tool${n > 1 ? 's' : ''}</span></a><div class="bps">${shown.map((id) => `<a href="/${id}/">${esc(nameOf(id))}</a>`).join('')}${more > 0 ? `<a class="more" href="/${k}/">+${more} more →</a>` : ''}</div></div>`;
}).join('')}</div>`;
export function homeHtml(): string {
  const chips = ['merge-pdf', 'split-pdf', 'compress-pdf', 'jpg-to-pdf'].map((id) => `<a href="/${id}/"><i class="ci" data-icr="${id}"></i> ${esc(nameOf(id))}</a>`).join('');
  const groups = Object.keys(CAT_OF).map((k) => `<optgroup label="${esc(CATS[k].title)}">${CAT_OF[k].map((id) => `<option value="${id}" data-v="${esc(TASK[id][0])}" data-o="${esc(TASK[id][1])}" data-c="${SHORT[k]}"${id === 'merge-pdf' ? ' selected' : ''}>${esc(cap(TASK[id][0]) + ' ' + TASK[id][1])}</option>`).join('')}</optgroup>`).join('');
  const pop = ['merge-pdf', 'compress-pdf', 'image-compressor', 'json-formatter', 'word-counter'];
  return `<section class="hero"><div class="hl"><span class="badge"><i class="pdot" aria-hidden="true"></i>Free · No sign-up · ${byMode('Runs in your browser', 'Nothing to install')}</span>
<h1 class="hh"><span class="hs">One Place for All Your</span><span class="rot" id="rot">${HR.map(([n, h, bg, fg], i) => `<a class="rw${i ? '' : ' on'}" style="--rc:${bg};--rt:${fg}" href="/${h}/"${i ? ' tabindex="-1" aria-hidden="true"' : ''}>${n}</a>`).join('')}</span></h1>
<p>Free online tools for PDF, images, text, code and everyday calculations, all in one place. Merge a PDF, compress an image or format JSON in your browser, with no sign-up.</p>
<div class="say"><span>I want to</span><span class="pick" data-c="pdf"><span class="vb"><span id="vbt">merge</span><svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg></span><span class="ob" id="ob">PDF files</span><select id="task" aria-label="Choose what you want to do">${groups}</select></span><a class="gobtn" id="gotask" href="/merge-pdf/">Let’s go <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg></a></div>
<input class="search" id="q" type="search" autocomplete="off" placeholder="Or search all ${TOOLS.length} tools, e.g. resize, JSON" aria-label="Search tools">
<div class="chips">${chips}</div>
<div class="note">${byMode('Privacy-first: files are processed in your browser and stay on your device.', 'Privacy-first: most tools keep files on your device. Some advanced PDF tools use secure cloud processing and say so on their page.')}</div></div>${FAN}</section>
<div id="res"></div><div id="home-rest">
<h2 class="first">Pick a category</h2>${bento()}
<h2>Popular right now</h2><div class="grid pop">${pop.map(card).join('')}</div>
${Object.keys(CAT_OF).map((k) => `<h2 id="${SHORT[k]}" class="sec" data-c="${SHORT[k]}"><span class="dotc"></span>${esc(CATS[k].title)} <a class="all" href="/${k}/">View all →</a></h2>${carousel(CAT_OF[k], CATS[k].title)}`).join('\n')}
<h2>Why ToolNest</h2><p class="why-i">Everyday file and text tasks, without the usual hassle.</p><div class="why">${WHY.map(([i, t, d]) => `<div>${WI(i)}<div><b>${t}</b><p>${d}</p></div></div>`).join('')}</div>
<h2>How it works</h2><div class="feat"><div class="step"><i>1</i><b>Select a tool</b><p>Search or browse the categories.</p></div><div class="step"><i>2</i><b>Add your content</b><p>Drop a file or paste your text.</p></div><div class="step"><i>3</i><b>Download</b><p>Check the result and save it.</p></div></div>
<h2>Quick answers</h2>
${QA.map(([q, a]) => `<details><summary>${q}</summary><p>${a}</p></details>`).join('\n')}</div>`;
}

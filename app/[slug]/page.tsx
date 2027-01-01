import { notFound } from 'next/navigation';
import type { Metadata } from 'next';
import type { ReactNode } from 'react';
import { TOOLS, CATS, STATIC, SITE, CONTACT_EMAIL, CAT_OF, catOf, abs } from '@/lib/site';
import { SEO } from '@/lib/seo';
import { CATEGORY, ALL_TOOLS_PAGE, CONTENT } from '@/lib/content';
import { toolHtml, categoryHtml, toolsHtml, nameOf } from '@/lib/html';
import { hasPilot, pilotApi, transferMode } from '@/lib/pilot-config';
import { byMode, isCloud } from '@/lib/processing';

export const dynamicParams = false;
type Props = { params: Promise<{ slug: string }> };

// Meta descriptions for the information pages (the first sentence of the page text is not always the best snippet).
const STATIC_DESC: Record<string, string> = {
  about: 'ToolNest is a free collection of PDF, image, text and developer tools ' + byMode('that run in your browser. ', 'for everyday tasks. ') + 'No sign-up or installation needed.',
  contact: 'Contact ToolNest by email with questions, feedback or a problem with a tool. See which details help us understand the issue.',
};

export function generateStaticParams() {
  return [...TOOLS.map((t) => t.id), ...Object.keys(CATS), ...Object.keys(STATIC)].map((slug) => ({ slug }));
}

type Info = { kind: 'tool' | 'cat' | 'tools' | 'text'; title: string; desc: string };
function info(slug: string): Info | null {
  if (SEO[slug] && CONTENT[slug]) return { kind: 'tool', title: SEO[slug][0], desc: isCloud(slug) ? SEO[slug][1].replace(/(,| and processed) in your browser/, '') : SEO[slug][1] };
  if (slug === 'tools') return { kind: 'tools', title: ALL_TOOLS_PAGE.metaTitle, desc: ALL_TOOLS_PAGE.metaDesc };
  if (CATEGORY[slug]) return { kind: 'cat', title: CATEGORY[slug].metaTitle, desc: CATEGORY[slug].metaDesc };
  if (STATIC[slug]) return { kind: 'text', title: STATIC[slug].title, desc: STATIC_DESC[slug] || STATIC[slug].body[0] };
  return null;
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { slug } = await params;
  const i = info(slug);
  if (!i) return {};
  const full = `${i.title} | ToolNest`;
  const url = abs(`/${slug}/`); // undefined until NEXT_PUBLIC_SITE_URL is set: no canonical is better than a wrong one
  return {
    title: { absolute: full },
    description: i.desc,
    alternates: url ? { canonical: url } : undefined,
    robots: { index: true, follow: true },
    openGraph: { title: full, description: i.desc, type: 'website', siteName: 'ToolNest', ...(url ? { url } : {}) },
    twitter: { card: 'summary', title: full, description: i.desc },
  };
}

const jsonLd = (items: object[]) => (
  items.length ? <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(items.length === 1 ? items[0] : items).replace(/</g, '\\u003c') }} /> : null
);

export default async function Page({ params }: Props) {
  const { slug } = await params;
  const i = info(slug);
  if (!i) notFound();
  if (i.kind === 'text') {
    const st = STATIC[slug];
    const crumb = <nav className="crumb" aria-label="Breadcrumb"><a href="/">Home</a> / <span aria-current="page">{st.title}</span></nav>;
    if (slug === 'contact') {
      return (
        <main className="w">
          {crumb}
          <h1>Contact ToolNest</h1>
          <p style={{ maxWidth: 680, color: 'var(--mu)' }}>Questions, feedback or a problem with a tool? Send us an email and we will read it.</p>
          <div className="cgrid">
            <section className="cc">
              <h2>Email us</h2>
              <p>The best way to reach us is by email.</p>
              <a className="cmail" href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>
              <p style={{ marginTop: 16 }}><a className="cbtn" href={`mailto:${CONTACT_EMAIL}?subject=ToolNest%20feedback`}>Write an email</a></p>
              <p style={{ margin: 0, fontSize: 13.5 }}>This opens your own email app. ToolNest has no contact form, so nothing is sent from this page.</p>
            </section>
            <section className="cc">
              <h2>Helpful details to include</h2>
              <ul>
                <li>The name of the tool you were using.</li>
                <li>What you expected and what happened instead.</li>
                <li>Your browser and device (for example Chrome on Android).</li>
                <li>The file type and approximate size, if relevant.</li>
              </ul>
              <p style={{ margin: '14px 0 0', fontSize: 13.5 }}>Please do not attach sensitive or confidential documents.</p>
            </section>
          </div>
        </main>
      );
    }
    const out: ReactNode[] = [];
    let list: string[] = [];
    const flush = () => { if (list.length) { out.push(<ul key={'l' + out.length}>{list.map((x, n) => <li key={n}>{x}</li>)}</ul>); list = []; } };
    st.body.forEach((p, n) => {
      if (p.startsWith('- ')) { list.push(p.slice(2)); return; }
      flush();
      if (p.startsWith('## ')) out.push(<h2 key={n}>{p.slice(3)}</h2>);
      else if (p.startsWith('!')) out.push(<div key={n} className="notice" role="note"><p><b>Please read</b>{p.slice(1)}</p></div>);
      else if (p.startsWith('~')) out.push(<p key={n} className="upd">{p.slice(1)}</p>);
      else out.push(<p key={n}>{p}</p>);
    });
    flush();
    return (
      <main className="w">
        {crumb}
        <h1>{st.title}</h1>
        <div className="doc">{out}</div>
      </main>
    );
  }
  // Tool, category and "All Tools" pages: the content is static HTML (lib/html.ts); public/toolnest.js adds the interactive parts.
  const catKey = i.kind === 'tool' ? catOf(slug) : undefined;
  const html = i.kind === 'tool' ? toolHtml(slug) : i.kind === 'cat' ? categoryHtml(slug) : toolsHtml();
  const label = i.kind === 'tool' ? nameOf(slug) : i.kind === 'cat' ? CATS[slug].title : 'All Tools';
  const crumbs = [{ name: 'Home', url: abs('/') }, ...(catKey ? [{ name: CATS[catKey].title, url: abs(`/${catKey}/`) }] : []), { name: label, url: abs(`/${slug}/`) }];
  const ld: object[] = [];
  if (SITE) {
    ld.push({ '@context': 'https://schema.org', '@type': 'BreadcrumbList', itemListElement: crumbs.map((c, n) => ({ '@type': 'ListItem', position: n + 1, name: c.name, item: c.url })) });
    if (i.kind === 'tool') {
      ld.push({ '@context': 'https://schema.org', '@type': 'WebApplication', name: label, url: abs(`/${slug}/`), description: i.desc, applicationCategory: 'UtilitiesApplication', operatingSystem: 'Any (web browser)', browserRequirements: 'Requires JavaScript', isAccessibleForFree: true });
    }
  }
  // The backend, off by default. Without BACKEND_IN_PRODUCTION=true, `next build` drops this branch.
  let pilot: ReactNode = null;
  if ((process.env.NODE_ENV === 'development' || process.env.BACKEND_IN_BUILD === 'yes') && hasPilot(slug)) {
    const api = pilotApi(slug, process.env);
    if (api) {
      const { default: PdfPilot } = await import('./pdf-pilot');
      pilot = <PdfPilot api={api} tool={slug} transfer={transferMode(process.env)} />;
    }
  }
  return (
    <>
      <main className="w" id="app" suppressHydrationWarning dangerouslySetInnerHTML={{ __html: html }} />
      {jsonLd(ld)}
      {pilot}
    </>
  );
}

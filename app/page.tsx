import type { Metadata } from 'next';
import { SITE, abs } from '@/lib/site';
import { homeHtml } from '@/lib/html';
import { byMode } from '@/lib/processing';

const title = 'Free Online Tools for PDF, Images, Text and More | ToolNest';
const description = 'Free online tools to merge, split and compress PDFs, convert and resize images, count words, format JSON and more. No sign-up; ' + byMode('files are processed in your browser.', 'most tools work in your browser.');
const url = abs('/');

export const metadata: Metadata = {
  title: { absolute: title },
  description,
  alternates: url ? { canonical: url } : undefined,
  robots: { index: true, follow: true },
  openGraph: { title, description, type: 'website', siteName: 'ToolNest', ...(url ? { url } : {}) },
  twitter: { card: 'summary', title, description },
};

export default function Home() {
  const ld = SITE ? { '@context': 'https://schema.org', '@type': 'WebSite', name: 'ToolNest', url: `${SITE}/`, description } : null;
  return (
    <>
      <main className="w" id="app" suppressHydrationWarning dangerouslySetInnerHTML={{ __html: homeHtml() }} />
      {ld && <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(ld).replace(/</g, '\\u003c') }} />}
    </>
  );
}

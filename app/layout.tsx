import type { Metadata } from 'next';
import Script from 'next/script';
import './globals.css';
import { SITE } from '@/lib/site';
import { byMode } from '@/lib/processing';

export const metadata: Metadata = {
  ...(SITE ? { metadataBase: new URL(SITE) } : {}),
  title: { default: 'Free Online Tools for PDF, Images, Text and More | ToolNest', template: '%s | ToolNest' },
  description: 'Free online tools to merge, split and compress PDFs, convert and resize images, count words, format JSON and more. No sign-up; ' + byMode('files are processed in your browser.', 'most tools work in your browser.'),
  openGraph: { siteName: 'ToolNest', type: 'website' },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" data-theme="light" suppressHydrationWarning>
      <head>
        <link rel="preload" href="/fonts/montserrat-latin.woff" as="font" type="font/woff" crossOrigin="anonymous" />
        <link rel="preload" href="/fonts/dm-sans-latin.woff" as="font" type="font/woff" crossOrigin="anonymous" />
        <script dangerouslySetInnerHTML={{ __html: "(function(){try{var t=localStorage.getItem('tn-theme');if(t!=='dark'&&t!=='light')t='light';document.documentElement.dataset.theme=t}catch(e){document.documentElement.dataset.theme='light'}})()" }} /></head>
      <body>
        <header><div className="w nav">
          <a className="logo" href="/" aria-label="ToolNest home"><span className="mark" aria-hidden="true"><i /><i /><i /><i /></span><span>ToolNest</span></a>
          <nav className="links" id="nav-links" aria-label="Main">
            <a href="/tools/">All tools</a><a href="/pdf-tools/" aria-label="PDF Tools">PDF</a><a href="/image-tools/" aria-label="Image Tools">Image</a><a href="/text-tools/" aria-label="Text Tools">Text</a><a href="/developer-tools/" aria-label="Developer Tools">Developer</a><a href="/productivity-tools/" aria-label="Productivity Tools">Productivity</a><a href="/calculator-tools/" aria-label="Calculator Tools">Calculators</a>
          </nav>
          <div className="acts">
            <a className="sbtn" href="/tools/" aria-label="Search tools"><svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/></svg><span>Search tools</span></a>
            <button id="th" className="ib" aria-label="Toggle dark mode"><svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg></button>
            <button id="mb" className="ib" aria-label="Open menu" aria-controls="nav-links"><svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg></button>
          </div>
        </div></header>
        <noscript><p className="w">ToolNest needs JavaScript to run its tools.</p></noscript>
        {children}
        <footer><div className="w">
          <div className="ftop"><p className="ftag">Files, <b>sorted.</b></p><p className="fsub">Free online PDF, image, text and developer tools in one place. No sign-up needed, and most tools run right in your browser.</p></div>
          <div className="fg">
            <div className="fb"><a className="flogo" href="/" aria-label="ToolNest home"><span className="mark" aria-hidden="true"><i /><i /><i /><i /></span>ToolNest</a></div>
            <nav className="fc" aria-label="Tool categories"><h2 className="fh">Tool Categories</h2><a href="/pdf-tools/">PDF Tools</a><a href="/image-tools/">Image Tools</a><a href="/text-tools/">Text Tools</a><a href="/developer-tools/">Developer Tools</a><a href="/productivity-tools/">Productivity Tools</a><a href="/calculator-tools/">Calculator Tools</a></nav>
            <nav className="fc" aria-label="Popular tools"><h2 className="fh">Popular Tools</h2><a href="/merge-pdf/">Merge PDF</a><a href="/compress-pdf/">Compress PDF</a><a href="/image-compressor/">Image Compressor</a><a href="/image-converter/">Image Converter</a><a href="/json-formatter/">JSON Formatter</a><a href="/word-counter/">Word Counter</a></nav>
            <nav className="fc" aria-label="Company"><h2 className="fh">Company</h2><a href="/about/">About</a><a href="/contact/">Contact</a><a href="/tools/">All Tools</a></nav>
            <nav className="fc" aria-label="Legal and support"><h2 className="fh">Legal &amp; Support</h2><a href="/terms/">Terms and Conditions</a><a href="/privacy/">Privacy Policy</a><a href="/disclaimer/">Disclaimer</a><a href="/contact/">Support</a></nav>
          </div>
          <div className="fbot"><p>© {new Date().getFullYear()} ToolNest. All rights reserved.</p><p>Results depend on your device and file. Always keep a copy of your originals.</p></div>
        </div></footer>
        <div id="toast" role="status"></div>
        <Script src="/toolnest.js" strategy="afterInteractive" />
      </body>
    </html>
  );
}

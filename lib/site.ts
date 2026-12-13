// Production domain: set NEXT_PUBLIC_SITE_URL (origin only, e.g. https://your-domain.com) before building.
// See .env.example and README.md. There is deliberately NO fallback domain: when it is not set,
// canonical URLs, Open Graph URLs, structured data URLs and the sitemap are omitted instead of pointing to a wrong site.
const rawSite = (process.env.NEXT_PUBLIC_SITE_URL || '').trim().replace(/\/+$/, '');
export const SITE: string = /^https?:\/\/[^/\s?#]+$/.test(rawSite) ? rawSite : '';
if (!SITE && process.env.NODE_ENV === 'production') {
  console.warn('[ToolNest SEO] NEXT_PUBLIC_SITE_URL is not set (or is not a plain origin). Canonicals, sitemap and structured data URLs are being omitted. Set it before deploying.');
}
/** Absolute URL for a path like "/merge-pdf/", or undefined when the production domain is not configured. */
export const abs = (path: string): string | undefined => (SITE ? SITE + path : undefined);
export const CONTACT_EMAIL = 'Adityathakur@gmail.com';
export const TOOLS = [
  { id: 'merge-pdf', title: 'Merge PDF – Free Online Tool', desc: 'Combine several PDFs into one file.' },
  { id: 'split-pdf', title: 'Split PDF – Free Online Tool', desc: 'Extract pages or ranges into new PDFs.' },
  { id: 'compress-pdf', title: 'Compress PDF – Free Online Tool', desc: 'Shrink PDFs and see the real size change.' },
  { id: 'jpg-to-pdf', title: 'JPG to PDF – Free Online Tool', desc: 'Turn images into one PDF with size and margin options.' },
  { id: 'extract-pdf-pages', title: 'Extract PDF Pages – Free Online Tool', desc: 'Create a new PDF from selected pages.' },
  { id: 'delete-pdf-pages', title: 'Delete PDF Pages – Free Online Tool', desc: 'Remove unwanted pages from a PDF.' },
  { id: 'rotate-pdf', title: 'Rotate PDF – Free Online Tool', desc: 'Rotate all or selected pages by 90, 180 or 270 degrees.' },
  { id: 'add-page-numbers', title: 'Add Page Numbers – Free Online Tool', desc: 'Number PDF pages with position and format options.' },
  { id: 'pdf-watermark', title: 'PDF Watermark – Free Online Tool', desc: 'Stamp text across PDF pages with opacity and rotation.' },
  { id: 'image-converter', title: 'Image Converter – Free Online Tool', desc: 'Convert between JPG, PNG and WebP.' },
  { id: 'image-compressor', title: 'Image Compressor – Free Online Tool', desc: 'Reduce image size with a quality slider.' },
  { id: 'image-resizer', title: 'Image Resizer – Free Online Tool', desc: 'Change width and height, keep proportions.' },
  { id: 'image-color-picker', title: 'Image Color Picker – Free Online Tool', desc: 'Click an image to get HEX, RGB and HSL.' },
  { id: 'image-to-base64', title: 'Image to Base64 – Free Online Tool', desc: 'Convert an image into a Base64 string.' },
  { id: 'base64-to-image', title: 'Base64 to Image – Free Online Tool', desc: 'Decode Base64 into a viewable, downloadable image.' },
  { id: 'word-counter', title: 'Word Counter – Free Online Tool', desc: 'Words, characters, sentences, reading time.' },
  { id: 'character-counter', title: 'Character Counter – Free Online Tool', desc: 'Live character, word and sentence counts.' },
  { id: 'case-converter', title: 'Case Converter – Free Online Tool', desc: 'Upper, lower, title, sentence and alternating case.' },
  { id: 'remove-duplicate-lines', title: 'Remove Duplicate Lines – Free Online Tool', desc: 'Delete repeated lines, keep the original order.' },
  { id: 'remove-extra-spaces', title: 'Remove Extra Spaces – Free Online Tool', desc: 'Clean up extra spaces and blank lines.' },
  { id: 'text-diff-checker', title: 'Text Diff Checker – Free Online Tool', desc: 'Compare two texts and highlight changes.' },
  { id: 'json-formatter', title: 'JSON Formatter – Free Online Tool', desc: 'Format, validate and minify JSON.' },
  { id: 'json-minifier', title: 'JSON Minifier – Free Online Tool', desc: 'Strip spaces and line breaks from JSON.' },
  { id: 'url-encoder-decoder', title: 'URL Encoder/Decoder – Free Online Tool', desc: 'Encode and decode URLs and components.' },
  { id: 'base64-encoder-decoder', title: 'Base64 Encoder/Decoder – Free Online Tool', desc: 'Convert text to and from Base64.' },
  { id: 'html-formatter', title: 'HTML Formatter – Free Online Tool', desc: 'Indent and tidy HTML code.' },
  { id: 'css-formatter', title: 'CSS Formatter – Free Online Tool', desc: 'Format CSS with consistent indentation.' },
  { id: 'javascript-formatter', title: 'JavaScript Formatter – Free Online Tool', desc: 'Beautify JavaScript code.' },
  { id: 'uuid-generator', title: 'UUID Generator – Free Online Tool', desc: 'Generate one or many random UUIDs.' },
  { id: 'password-generator', title: 'Password Generator – Free Online Tool', desc: 'Create strong random passwords securely.' },
  { id: 'percentage-calculator', title: 'Percentage Calculator – Free Online Tool', desc: 'Percent of, change and difference.' },
  { id: 'age-calculator', title: 'Age Calculator – Free Online Tool', desc: 'Age in years, months and days.' },
  { id: 'date-difference-calculator', title: 'Date Difference – Free Online Tool', desc: 'Time between two dates.' },
  { id: 'image-to-text', title: 'Image to Text (OCR) – Free Online Tool', desc: 'Extract text from images, right in your browser.' },
  { id: 'social-media-image-resizer', title: 'Social Media Image Resizer – Free Online Tool', desc: 'Resize images for Instagram, Facebook, YouTube and LinkedIn.' },
  { id: 'image-watermark', title: 'Image Watermark – Free Online Tool', desc: 'Add a text or logo watermark to your images.' },
  { id: 'regex-tester', title: 'Regex Tester – Free Online Tool', desc: 'Test regular expressions with live match highlighting.' },
  { id: 'xml-formatter', title: 'XML Formatter and Validator – Free Online Tool', desc: 'Format, minify and validate XML with clear errors.' },
  { id: 'sql-formatter', title: 'SQL Formatter – Free Online Tool', desc: 'Format and minify SQL for easier reading.' },
];
export const CATS: Record<string, { title: string; desc: string }> = {
  'pdf-tools': { title: 'PDF Tools', desc: 'Merge, split, compress, rotate and edit PDF files in your browser.' },
  'image-tools': { title: 'Image Tools', desc: 'Convert, compress, resize and inspect images, and work with Base64.' },
  'text-tools': { title: 'Text Tools', desc: 'Count, clean, convert and compare text.' },
  'developer-tools': { title: 'Developer Tools', desc: 'Format and convert JSON, HTML, CSS, JavaScript, URLs and Base64.' },
  'productivity-tools': { title: 'Productivity', desc: 'Everyday helpers such as a secure password generator.' },
  'calculator-tools': { title: 'Calculators', desc: 'Percentages, ages and date differences.' },
  'tools': { title: 'All Tools', desc: 'Browse every ToolNest tool for PDFs, images, text, code and calculations.' },
};
export const STATIC: Record<string, { title: string; body: string[] }> = {
  about: { title: 'About ToolNest', body: [
    'ToolNest is a free collection of everyday PDF, image, text and developer tools that run in your web browser.',
    'Our goal is to make common file tasks simple, without installing software or creating an account.',
    '## What you can do',
    '- Merge, split, compress, rotate and watermark PDFs, extract or delete pages, add page numbers and turn images into a PDF.',
    '- Convert, compress and resize images, add watermarks, pick colors, extract text with OCR and work with Base64.',
    '- Count words, change text case, remove duplicate lines and extra spaces, and compare two texts.',
    '- Format JSON, XML, HTML, CSS, JavaScript and SQL, test regular expressions, encode URLs and generate UUIDs and passwords.',
    '- Calculate percentages, exact age and the time between dates.',
    '## How ToolNest works',
    'Each tool opens in your browser and does its work on your own device. The tool code does not send your files to ToolNest servers. Some tools download open-source code libraries from public CDNs the first time they are used. Results depend on your device, your browser and the files you provide, so always check an output before relying on it.',
    '## Get in touch',
    'Found a problem, or have an idea for a tool? Please use the Contact page.'] },
  privacy: { title: 'Privacy Policy', body: ['The ToolNest tools process files inside your browser. The tool code does not send your files to our servers.', 'Your browser downloads code libraries from a public CDN (cdnjs) to run the tools, and the hosting provider may keep standard server logs.', 'If advertising or analytics are added in future, this policy will be updated to describe them, including cookies and data sharing.', 'Questions: see the Contact page.'] },
  terms: { title: 'Terms and Conditions', body: [
    'These Terms explain the rules for using ToolNest. By using the website you agree to them. If you do not agree, please do not use the tools.',
    '## Privacy and safety notice',
    '!Please do not upload highly sensitive, confidential or personal documents (for example identity documents, financial or medical records, or legally privileged files) unless you understand and accept the risks. ToolNest tools are designed to work in your browser, but no website or device can be guaranteed risk-free, and you remain responsible for the files you choose to process.',
    '## Acceptable use',
    '- Use ToolNest only for lawful purposes.',
    '- Do not use the site to process content that infringes the rights of others or that you have no right to use.',
    '- Do not attempt to disrupt, overload, reverse engineer or gain unauthorised access to the website or its services.',
    '- Do not use the tools to create or spread harmful, deceptive or illegal material.',
    '## User responsibilities',
    '- You are responsible for the files and text you process and for having the right to use them.',
    '- Keep a copy of your original files. Tools create new output files and do not change your originals.',
    '- Check every result before you rely on it, share it or submit it.',
    '- Keep your own device, browser and network secure.',
    '## File processing and browser-based operations',
    'ToolNest tools are built to process files in your web browser, on your own device. The tool code does not upload your files to ToolNest servers. To run, your browser may load code libraries and language data from third-party content delivery networks, and the hosting provider may keep standard server logs. Processing speed and results depend on your device, browser and the size and condition of your files. Very large or damaged files may fail or run slowly.',
    '## Intellectual property',
    'The ToolNest name, design, text and code are owned by ToolNest or its licensors and may not be copied or reused without permission, except as allowed by law. You keep all rights to the files and content you process. ToolNest does not claim ownership of your content. Third-party libraries used by the site remain the property of their respective owners and are subject to their own licences.',
    '## Service availability and limitations',
    'ToolNest is provided free of charge and on an "as is" and "as available" basis. We do not promise that the website will always be available, uninterrupted or error-free, or that any tool will meet your particular needs or produce perfect results. We may change, suspend or remove any tool or feature at any time, with or without notice.',
    '## Limitation of liability',
    'To the extent permitted by law, ToolNest and its owner are not liable for any loss or damage arising from your use of, or inability to use, the website or its tools. This includes lost or damaged files, incorrect output, lost data or lost profits. Nothing in these Terms limits any rights or liability that cannot be limited under applicable law.',
    '## Changes to these terms',
    'We may update these Terms from time to time. The latest version will always be on this page, and continuing to use ToolNest after changes means you accept the updated Terms.',
    '## Contact',
    'Questions about these Terms? See the Contact page.',
    '~Last updated: 15 November 2026'] },
  disclaimer: { title: 'Disclaimer', body: ['Results depend on your device, browser and the files you use. Check every output before relying on it.', 'PDF compression works by rebuilding pages as images, which can remove selectable text and sometimes increases file size.'] },
  contact: { title: 'Contact', body: ['For questions or feedback, email ' + CONTACT_EMAIL + '.'] },
};

/* Category membership for every tool (single source of truth; the same data drives breadcrumbs, category pages and Similar Tools). */
export const CAT_OF: Record<string, string[]> = {
  'pdf-tools': ['merge-pdf','split-pdf','compress-pdf','jpg-to-pdf','extract-pdf-pages','delete-pdf-pages','rotate-pdf','add-page-numbers','pdf-watermark'],
  'image-tools': ['image-converter','image-compressor','image-resizer','image-color-picker','image-to-base64','base64-to-image','image-to-text','social-media-image-resizer','image-watermark'],
  'text-tools': ['word-counter','character-counter','case-converter','remove-duplicate-lines','remove-extra-spaces','text-diff-checker'],
  'developer-tools': ['json-formatter','json-minifier','url-encoder-decoder','base64-encoder-decoder','html-formatter','css-formatter','javascript-formatter','uuid-generator','regex-tester','xml-formatter','sql-formatter'],
  'productivity-tools': ['password-generator'],
  'calculator-tools': ['percentage-calculator','age-calculator','date-difference-calculator'],
};
export const catOf = (slug: string): string | undefined => Object.keys(CAT_OF).find((k) => CAT_OF[k].includes(slug));
export const TOOL_IDS = TOOLS.map((t) => t.id);

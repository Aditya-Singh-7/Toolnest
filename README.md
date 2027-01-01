# ToolNest

Free PDF, image and text tools that run in the browser. Built with Next.js (static export).

## Run on your PC
1. Install Node.js 20 or newer from https://nodejs.org (choose the LTS version).
2. Open a terminal in this folder and run: `npm install`
3. Start the site: `npm run dev` and open http://localhost:3000

## Build for hosting
`npm run build` creates a folder called `out` containing the finished website. Preview it with `npm start`.

## Deploy to Cloudflare Pages
1. Upload this project to a GitHub repository.
2. In Cloudflare: Workers & Pages > Create > Pages > Connect to Git, pick the repository.
3. Build command: `npm run build`. Build output directory: `out`. Deploy.

## Host it on your own server
Not in use yet. Caddy, a free web server, can serve the `out` folder from any Linux server, without Node.js or a paid host. `deploy/README.md` explains the setup,
which also holds the backend in Docker.

## Before you publish
- **Set your production domain**: create `.env.production` (see `.env.example`) containing `NEXT_PUBLIC_SITE_URL=https://your-domain.com` (origin only), or set the same variable in your hosting dashboard (Cloudflare Pages: Settings > Variables). It is read in one place, `lib/site.ts`. Without it the build prints a warning and leaves out canonicals, sitemap URLs and structured-data URLs. Then run `npm run build && npm run verify:seo`.
- Edit `CONTACT_EMAIL` in `lib/site.ts` if needed.
- Review the Privacy, Terms and Disclaimer text in `lib/site.ts`.

## Structure
- `app/` pages, layout, sitemap and robots. `lib/site.ts` tool names, SEO text and info pages.
- `public/toolnest.js` the code for all the tools (runs in the browser). `app/globals.css` styles.

## Notes
- Compress PDF has two methods: "Keep text" recompresses large JPEG images inside the PDF (text stays selectable); "Scanned PDF" rebuilds pages as images. Text-only PDFs usually cannot shrink much, and the tool shows the real size change.
- Page content (heading, introduction, steps, features, limits, FAQ, similar tools) is generated as static HTML at build time from `lib/content.ts` and `lib/html.ts`. `public/toolnest.js` only adds the interactive tool interface, carousels and search. PDF and ZIP libraries load only on the tools that use them.
- Not included: blog and ad placements.

## Backend (not used by the published site)
`backend/` holds a file-processing service. Private pilots connect Rotate PDF, Compress PDF, Extract PDF Pages and Delete PDF Pages to it in local development: see `backend/PDF_PLATFORM.md` and `backend/FRONTEND_INTEGRATION.md`. A published build uses it only if `BACKEND_IN_PRODUCTION=true` is set for the build.

It can run on a server of your own (`deploy/README.md`) or on Google Cloud Run: start with `SERVERLESS_ARCHITECTURE.md`. Neither is deployed yet.

## Tools
39 tools are included (see `lib/site.ts`, `lib/content.ts` and the `T` list in `public/toolnest.js`; keep their names and descriptions identical). Not yet built: PDF to JPG, Reorder PDF Pages, Image Cropper, Favicon Generator, QR Code Generator. HTML, CSS, JavaScript and SQL formatters load a library from a CDN on first use, and OCR loads Tesseract.js and language data.

## Image Converter formats
Open: whatever your browser can decode (JPG, PNG, WebP, GIF first frame, BMP, SVG, AVIF, ICO). Save as: PNG, JPG, WebP, BMP, ICO, and AVIF where the browser can encode it. Not included: TIFF, HEIC/HEIF, RAW, PSD, TGA, DDS, JP2, JXL, PNM, animated output (these need extra decoders).

## SEO and search engines
- **Where things live:** `lib/seo.ts` has each tool's meta title and description. `lib/content.ts` has all visible tool-page content, category-page content and the keyword mapping (one primary keyword per tool). `lib/html.ts` renders it to static HTML. `app/[slug]/page.tsx` and `app/page.tsx` add metadata, canonicals and JSON-LD (WebSite, BreadcrumbList, WebApplication).
- **Adding or changing a tool:** update the `T` list in `public/toolnest.js`, `TOOLS` and `CAT_OF` in `lib/site.ts`, a title/description in `lib/seo.ts` and a content entry in `lib/content.ts`. `npm run verify:seo` fails if a page is missing content, titles repeat, links break or a page is orphaned.
- **Verify after every build:** `npm run build` then `NEXT_PUBLIC_SITE_URL=https://your-domain.com npm run verify:seo`. It checks title, description, canonical, one H1, content in the initial HTML, section order, JSON-LD, internal links, orphans, sitemap and robots.
- **No ratings or reviews** are stored or displayed, and none appear in structured data. FAQ markup is not used because Google no longer shows FAQ rich results for sites like this; the FAQs are visible text.
- **After deploying:** add your domain in Google Search Console, verify ownership (DNS is easiest), submit `https://your-domain.com/sitemap.xml`, run URL Inspection on key pages, and watch the Pages and Performance reports. Indexing and rankings are decided by Google and are not guaranteed.

## Design system (Color Blocks)
- The look lives in the last block of `app/globals.css` ("COLOR BLOCKS THEME"). Colours are CSS variables: `--red`, `--blue`, `--grn`, `--yel`, `--vio`, `--pnk` for the six categories (PDF, Image, Text, Developer, Productivity, Calculators) plus light and dark palettes (`:root[data-theme=light]` / default dark).
- Anything inside `data-c="pdf|image|text|dev|prod|calc"` picks up its category colour through `--cc` (fill), `--on` (text on that fill) and `--ct` (readable text colour). Add `data-c` to a new element to colour it.
- Fonts are self-hosted in `public/fonts` (Montserrat for headings, DM Sans for text, Latin subset, SIL Open Font License, licence files included). Both are preloaded in `app/layout.tsx`.
- Contrast: white text is only used on colours that pass 4.5:1 (red, blue, green, violet); yellow and pink blocks use dark text.
- Homepage "I want to ..." picker: the verb and object for every tool are in `TASK` in `lib/content.ts`. Category-page helper links are in `HELP`.

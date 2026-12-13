import type { MetadataRoute } from 'next';
import { TOOLS, CATS, STATIC, SITE } from '@/lib/site';
export const dynamic = 'force-static';
// Lists every indexable page once, with the trailing-slash form that is also used for canonicals.
// Returns an empty sitemap until NEXT_PUBLIC_SITE_URL is configured (sitemap URLs must be absolute and correct).
export default function sitemap(): MetadataRoute.Sitemap {
  if (!SITE) return [];
  const slugs = ['', ...TOOLS.map((t) => t.id), ...Object.keys(CATS), ...Object.keys(STATIC)];
  return [...new Set(slugs)].map((s) => ({ url: `${SITE}/${s ? s + '/' : ''}` }));
}

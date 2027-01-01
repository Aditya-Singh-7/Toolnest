// The private backend pilots, one flag for each tool (see backend/FRONTEND_INTEGRATION.md). Off unless every check below passes.
const FLAGS = {
  'rotate-pdf': 'NEXT_PUBLIC_ROTATE_PDF_BACKEND_PILOT',
  'compress-pdf': 'NEXT_PUBLIC_COMPRESS_PDF_BACKEND_PILOT',
  'extract-pdf-pages': 'NEXT_PUBLIC_EXTRACT_PDF_PAGES_BACKEND_PILOT',
  'delete-pdf-pages': 'NEXT_PUBLIC_DELETE_PDF_PAGES_BACKEND_PILOT',
} as const;
type PilotTool = keyof typeof FLAGS;
type Env = { NODE_ENV?: string; NEXT_PUBLIC_API_BASE_URL?: string } & { [name in (typeof FLAGS)[PilotTool]]?: string };

const LOCAL = ['localhost', '127.0.0.1', '[::1]'];

export const hasPilot = (slug: string): slug is PilotTool => Object.hasOwn(FLAGS, slug);

/** The API origin to use, or null when the page must work in the browser only. */
export function pilotApi(tool: PilotTool, env: Env, warn: (message: string) => void = console.warn): string | null {
  // Only `next dev` runs in development mode, so a published build can never contain the pilot.
  if (env.NODE_ENV !== 'development') return null;
  const name = FLAGS[tool];
  const flag = (env[name] || '').trim();
  if (flag !== 'true') {
    if (flag && flag !== 'false') warn(`Pilot for ${tool} is off: ${name} must be exactly "true" or "false".`);
    return null;
  }
  try {
    const url = new URL((env.NEXT_PUBLIC_API_BASE_URL || '').trim());
    const originOnly = url.pathname === '/' && !url.search && !url.hash && !url.username && !url.password;
    if (/^https?:$/.test(url.protocol) && LOCAL.includes(url.hostname) && originOnly) return url.origin;
  } catch { /* reported below */ }
  warn(`Pilot for ${tool} is off: NEXT_PUBLIC_API_BASE_URL must be a local address such as http://localhost:8000, without a path.`);
  return null;
}

/** The tools that upload files in this environment. The website's privacy texts follow this list. */
export const cloudTools = (env: Env) => (Object.keys(FLAGS) as PilotTool[]).filter((tool) => pilotApi(tool, env, () => {}) !== null);

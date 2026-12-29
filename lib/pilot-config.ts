// The private Rotate PDF pilot (see backend/FRONTEND_INTEGRATION.md). Off unless every check below passes.
type Env = { NODE_ENV?: string; NEXT_PUBLIC_ROTATE_PDF_BACKEND_PILOT?: string; NEXT_PUBLIC_API_BASE_URL?: string };

const LOCAL = ['localhost', '127.0.0.1', '[::1]'];

/** The API origin to use, or null when the page must work in the browser only. */
export function rotatePilotApi(env: Env, warn: (message: string) => void = console.warn): string | null {
  // Only `next dev` runs in development mode, so a published build can never contain the pilot.
  if (env.NODE_ENV !== 'development') return null;
  const flag = (env.NEXT_PUBLIC_ROTATE_PDF_BACKEND_PILOT || '').trim();
  if (flag !== 'true') {
    if (flag && flag !== 'false') warn('Rotate PDF pilot is off: NEXT_PUBLIC_ROTATE_PDF_BACKEND_PILOT must be exactly "true" or "false".');
    return null;
  }
  try {
    const url = new URL((env.NEXT_PUBLIC_API_BASE_URL || '').trim());
    const originOnly = url.pathname === '/' && !url.search && !url.hash && !url.username && !url.password;
    if (/^https?:$/.test(url.protocol) && LOCAL.includes(url.hostname) && originOnly) return url.origin;
  } catch { /* reported below */ }
  warn('Rotate PDF pilot is off: NEXT_PUBLIC_API_BASE_URL must be a local address such as http://localhost:8000, without a path.');
  return null;
}

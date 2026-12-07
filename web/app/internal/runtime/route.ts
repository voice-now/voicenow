import { createHash, timingSafeEqual } from 'node:crypto';

// Request-time Node runtime; never prerender this evidence.
// https://nextjs.org/docs/app/api-reference/file-conventions/route#segment-config-options
export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

export function GET(request: Request) {
  const headers = {
    'Cache-Control': 'private, no-store, max-age=0',
    'Vary': 'Authorization',
    'X-Content-Type-Options': 'nosniff',
  };
  const deny = () => Response.json({ error: 'Not found' }, { status: 404, headers });
  const secret = process.env.VOICE_NOW_RUNTIME_PROBE_TOKEN;
  const deploymentUrl = process.env.VERCEL_URL;
  const commitSha = process.env.VERCEL_GIT_COMMIT_SHA;
  // Preview-only opt-in, restricted to the staging branch. Missing platform binding
  // must not produce evidence that could be mistaken for the deployed runtime.
  // https://vercel.com/docs/environment-variables/system-environment-variables
  if (
    process.env.VERCEL_ENV !== 'preview' ||
    process.env.VERCEL_GIT_COMMIT_REF !== 'staging' ||
    !secret || !/^[A-Za-z0-9_-]{32,256}$/.test(secret) ||
    !deploymentUrl || !/^[a-z0-9-]+\.vercel\.app$/i.test(deploymentUrl) ||
    !commitSha || !/^[a-f0-9]{40}$/i.test(commitSha)
  ) return deny();

  const match = /^Bearer ([A-Za-z0-9_-]{32,256})$/.exec(request.headers.get('authorization') ?? '');
  if (!match) return deny();
  // Fixed-size hashes permit timingSafeEqual even when bearer lengths differ.
  // https://nodejs.org/docs/latest-v22.x/api/crypto.html#cryptotimingsafeequala-b
  const digest = (value: string) => createHash('sha256').update(value).digest();
  if (!timingSafeEqual(digest(secret), digest(match[1]))) return deny();

  // https://nodejs.org/docs/latest-v22.x/api/process.html#processversion
  return Response.json({
    runtime: 'nodejs',
    node: process.version,
    deploymentUrl,
    commitSha,
    observedAt: new Date().toISOString(),
  }, { headers });
}

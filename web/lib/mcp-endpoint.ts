/**
 * The `/api/mcp` URL shown in Settings → Agents & API.
 *
 * A self-hosted API runs behind the dashboard proxy, so `request.base_url` in
 * the API container is an internal service address that no agent can reach.
 * The panel must fall back in this order:
 *
 *   1. `PUBLIC_BASE_URL`, when the operator configured a public origin;
 *   2. the browser's own origin, which is reachable by definition;
 *   3. a visible warning when neither is public.
 *
 * The internal Docker hostname is never returned: if `PUBLIC_BASE_URL` itself
 * points at one, it is ignored like a missing value.
 */

export const MCP_PATH = '/api/mcp';
export const PUBLIC_ORIGIN_PLACEHOLDER = 'https://your-public-origin.example';

export type McpEndpointInput = {
  /** Endpoint returned by `GET /api/settings/agent-tokens`. */
  endpoint?: string | null;
  /** True when the API resolved the endpoint from `PUBLIC_BASE_URL`. */
  originConfigured?: boolean;
  /** `window.location.origin`; empty during server rendering. */
  browserOrigin?: string;
};

export type McpEndpoint = {
  url: string;
  /** False when the URL is loopback, private or plain HTTP: warn, do not hide it. */
  isPublic: boolean;
  /** True when no reachable origin was known and the placeholder is shown. */
  isPlaceholder: boolean;
};

/** Onboarding hides copy/mint unless the resolved endpoint is a real public origin. */
export function isMcpEndpointUsable(endpoint: McpEndpoint | null | undefined): boolean {
  return Boolean(endpoint && endpoint.isPublic && !endpoint.isPlaceholder);
}

function parseHttpUrl(value: string | null | undefined): URL | null {
  if (!value) return null;
  try {
    const url = new URL(value);
    return url.protocol === 'http:' || url.protocol === 'https:' ? url : null;
  } catch {
    return null;
  }
}

/** Loopback, private ranges, `.local` names and single-label Docker names. */
export function isInternalHostname(hostname: string): boolean {
  const host = hostname.toLowerCase().replace(/^\[/, '').replace(/\]$/, '');
  if (!host) return true;
  if (host === 'localhost' || host.endsWith('.localhost') || host.endsWith('.local')) return true;
  if (host === '0.0.0.0' || host === '::1' || host === '::') return true;
  if (/^127\./.test(host)) return true;
  if (/^10\./.test(host)) return true;
  if (/^192\.168\./.test(host)) return true;
  if (/^172\.(1[6-9]|2\d|3[01])\./.test(host)) return true;
  if (/^fe80:/i.test(host) || /^f[cd][0-9a-f]{2}:/i.test(host)) return true;
  // A single label (`api`, `web`, `kong`) only resolves inside the Docker network.
  if (!host.includes('.') && !host.includes(':')) return true;
  return false;
}

/**
 * A host the browser itself cannot be using: a single-label Docker service
 * name such as `api` or `kong`. Loopback is not in this set — a browser opened
 * on localhost is a real origin, it just is not public.
 */
export function isUnreachableServiceHostname(hostname: string): boolean {
  const host = hostname.toLowerCase().replace(/^\[/, '').replace(/\]$/, '');
  if (!host) return true;
  if (host === 'localhost' || host.endsWith('.localhost')) return false;
  if (/^127\./.test(host) || host === '::1' || host === '::') return false;
  return !host.includes('.') && !host.includes(':');
}

/** Public means HTTPS on a name an outside agent can resolve and trust. */
export function isPublicOrigin(origin: string): boolean {
  const url = parseHttpUrl(origin);
  if (!url || url.protocol !== 'https:') return false;
  return !isInternalHostname(url.hostname);
}

function endpointFor(origin: URL): string {
  return `${origin.origin}${MCP_PATH}`;
}

export function resolveMcpEndpoint(input: McpEndpointInput): McpEndpoint {
  if (input.originConfigured) {
    const configured = parseHttpUrl(input.endpoint);
    if (configured && !isInternalHostname(configured.hostname)) {
      return {
        url: endpointFor(configured),
        isPublic: isPublicOrigin(configured.origin),
        isPlaceholder: false,
      };
    }
  }

  const browser = parseHttpUrl(input.browserOrigin);
  if (browser && !isUnreachableServiceHostname(browser.hostname)) {
    return {
      url: endpointFor(browser),
      isPublic: isPublicOrigin(browser.origin),
      isPlaceholder: false,
    };
  }

  // Nothing reachable is known yet: show the shape and warn, never an internal host.
  return {
    url: `${PUBLIC_ORIGIN_PLACEHOLDER}${MCP_PATH}`,
    isPublic: false,
    isPlaceholder: true,
  };
}

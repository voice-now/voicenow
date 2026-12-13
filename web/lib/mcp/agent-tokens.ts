import { apiFetch } from '@/lib/api';

/**
 * Owner-authorized agent-token API shared by Settings and the onboarding MCP
 * disclosure. The plain token exists only in the create response; this module
 * never stores it.
 */

export type AgentToken = {
  id: string;
  name: string;
  hint: string;
  scopes: string[];
  created_at: string | null;
  expires_at: string | null;
  revoked_at: string | null;
  last_used_at: string | null;
};

export type AgentTokenList = {
  endpoint: string;
  origin_configured?: boolean;
  tokens: AgentToken[];
  available_scopes: string[];
  default_scopes: string[];
};

export type CreatedAgentToken = {
  token: string;
  token_meta: AgentToken;
  endpoint: string;
  origin_configured?: boolean;
  notice: string;
};

/** The only scope the onboarding read-only token is allowed to request. */
export const READ_ONLY_SCOPE = 'read';
/**
 * Full agent-setup preset: read plus the two write scopes an agent needs to
 * connect WhatsApp and publish a flow from Claude/Codex through the VoiceNow
 * MCP. It is never inferred — every scope must be listed by the server.
 */
export const SETUP_SCOPES = ['read', 'channels:write', 'flows:publish'] as const;
/** Onboarding tokens are deliberately short-lived. */
export const ONBOARDING_TOKEN_DAYS = 7;

export type OnboardingScopePreset = 'read' | 'setup';

/** Pick the read-only scope from the server list; never invent or widen it. */
export function readOnlyScopes(data: AgentTokenList | null | undefined): string[] {
  return data?.available_scopes?.includes(READ_ONLY_SCOPE) ? [READ_ONLY_SCOPE] : [];
}

/** The full preset only when the server offers every scope it needs. */
export function setupScopes(data: AgentTokenList | null | undefined): string[] {
  const available = data?.available_scopes ?? [];
  return SETUP_SCOPES.every((scope) => available.includes(scope)) ? [...SETUP_SCOPES] : [];
}

/** Read-only stays the default; the wider preset is an explicit owner choice. */
export function scopesForPreset(
  data: AgentTokenList | null | undefined,
  preset: OnboardingScopePreset,
): string[] {
  return preset === 'setup' ? setupScopes(data) : readOnlyScopes(data);
}

export function listAgentTokens(): Promise<AgentTokenList> {
  return apiFetch<AgentTokenList>('/api/settings/agent-tokens');
}

export function createAgentToken(input: {
  name: string;
  scopes: string[];
  expires_in_days?: number;
}): Promise<CreatedAgentToken> {
  return apiFetch<CreatedAgentToken>('/api/settings/agent-tokens', {
    method: 'POST',
    body: JSON.stringify(input),
  });
}

export async function revokeAgentToken(id: string): Promise<void> {
  await apiFetch(`/api/settings/agent-tokens/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

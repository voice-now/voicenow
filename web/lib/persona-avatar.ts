// UI-A02 / PERS-02 — Persona avatar registry contract (client mirror).
//
// Single metadata contract shared by the admin gallery/editor (UI-A04) and
// user surfaces (UI-A06). The backend (UI-A03/PERS-01) validates avatar_key
// against src/persona_avatar_catalog.json — this module MUST NOT invent a
// second hardcoded allowlist. Canonical ids come from the registry file;
// this module only carries the fallback chain and path helpers.
//
// Asset family (and portrait file stem) is encoded in the stable registry id:
// `portrait-<stem>` is the portrait photo `personas/portraits/<stem>.jpg`
// (the catalog's file names do NOT repeat the `portrait-` prefix); every other
// id is the vector illustration `personas/vectors/<id>.svg`. That prefix is
// the contract the backend already validated, so no second list is needed.
//
// Fallback chain: explicit API path -> key convention (portrait/vector) ->
// neutral icon -> initial. Unknown/missing/broken asset renders a tidy
// fallback and NEVER resets metadata/selection.

export type AvatarEntry = {
  id: string;
  label: string;
  path: string;
  version: string;
  credit: string;
};

export const NEUTRAL_AVATAR_ID = 'voice-neutral-v1';

// Same safe shape the backend enforces for avatar_key (lowercase registry ids).
const AVATAR_KEY_RE = /^[a-z0-9-]{1,64}$/;
const PORTRAIT_KEY_PREFIX = 'portrait-';

// Only relative static paths under the one public avatar root — mirrors the
// backend path allowlist. Never a URL, absolute path, or traversal.
const AVATAR_PATH_RE =
  /^personas\/(?:vectors\/[A-Za-z0-9_-]+\.svg|portraits\/[A-Za-z0-9_-]+\.jpg)$/;
const PORTRAIT_PATH_PREFIX = 'personas/portraits/';
const PORTRAIT_EXT = '.jpg';

export type AvatarKind = 'portrait' | 'vector' | 'neutral';

function isSafeAvatarKey(avatarKey: unknown): avatarKey is string {
  return typeof avatarKey === 'string' && AVATAR_KEY_RE.test(avatarKey);
}

function isSafeAvatarPath(avatarPath: unknown): avatarPath is string {
  return typeof avatarPath === 'string' && AVATAR_PATH_RE.test(avatarPath);
}

/** Portrait file stem from a registry id (`portrait-a` -> `a`), else null. */
function portraitStem(avatarKey: string): string | null {
  if (!avatarKey.startsWith(PORTRAIT_KEY_PREFIX)) return null;
  const stem = avatarKey.slice(PORTRAIT_KEY_PREFIX.length);
  return stem.length > 0 ? stem : null;
}

/** Key convention only (no API path): portrait-* -> JPG stem, else vector SVG. */
export function avatarSrc(avatarKey: string | null | undefined): string {
  if (isSafeAvatarKey(avatarKey)) {
    const stem = portraitStem(avatarKey);
    if (stem) return `/personas/portraits/${stem}${PORTRAIT_EXT}`;
    if (!avatarKey.startsWith(PORTRAIT_KEY_PREFIX)) {
      return `/personas/vectors/${avatarKey}.svg`;
    }
  }
  return `/personas/vectors/${NEUTRAL_AVATAR_ID}.svg`;
}

// Resolve visual identity without touching stored metadata. A safe relative
// `avatarPath` from the API wins; otherwise the id convention decides, then
// neutral. `personaName`/`allowLegacyPhoto` stay accepted for existing call
// sites (no legacy photo source is ever rendered).
export function resolveAvatarSrc(opts: {
  avatarKey?: string | null;
  /** Relative display path from the API (`avatar_path`), e.g. `personas/portraits/x.jpg`. */
  avatarPath?: string | null;
  personaName?: string | null;
  allowLegacyPhoto?: boolean;
}): { src: string; kind: AvatarKind } {
  const { avatarKey, avatarPath } = opts;

  if (isSafeAvatarPath(avatarPath)) {
    return {
      src: `/${avatarPath}`,
      kind: avatarPath.startsWith(PORTRAIT_PATH_PREFIX) ? 'portrait' : 'vector',
    };
  }

  // Key convention. A malformed `portrait-` (empty stem) and unknown keys both
  // land on the neutral vector; a known-neutral id fails straight to initial.
  const src = avatarSrc(avatarKey);
  if (src === avatarSrc(null)) return { src, kind: 'neutral' };
  if (isSafeAvatarKey(avatarKey) && portraitStem(avatarKey)) {
    return { src, kind: 'portrait' };
  }
  return { src, kind: 'vector' };
}

export function initialOf(name: string | null | undefined): string {
  const c = (name ?? '').trim().charAt(0);
  return c ? c.toUpperCase() : '•';
}

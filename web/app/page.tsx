import { redirect } from 'next/navigation';

/**
 * `/` is the app's front door, not a landing page.
 *
 * This repository ships only the product: the marketing site (features, legal
 * pages, demo) lives on the project site and is not served from here. A
 * signed-in visitor still reaches the dashboard in one hop — `/login` runs the
 * reverse auth gate (`components/auth/auth-gate.tsx`), which resolves the
 * post-auth destination (`/dashboard`, `/admin`, `/start`) from the session.
 *
 * The redirect is issued by the server during rendering, so a visitor never
 * sees a marketing page or a client-side "redirecting…" flash. The session
 * itself is stored in the browser (supabase-js, PKCE + localStorage), which is
 * why the authenticated branching happens in the gate rather than here.
 */
export default function RootPage(): never {
  redirect('/login');
}

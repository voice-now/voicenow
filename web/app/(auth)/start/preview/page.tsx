import { redirect } from 'next/navigation';

/**
 * Retired draft-flow preview.
 *
 * The founder reached this screen and found "Try your agent's flow" ambiguous,
 * so the forward path now asks the one actionable question instead: set up the
 * AI model (or skip). Agent testing lives in Agent Studio (`/agents/uji`); this
 * URL stays as a redirect so bookmarks and in-flight signups never 404 and a
 * reload resumes at the model step.
 */
export default function StartPreviewRedirect() {
  redirect('/start/model');
}

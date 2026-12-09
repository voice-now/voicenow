import { redirect } from 'next/navigation';

/**
 * Retired persona step.
 *
 * The open-source core ships no persona catalogue, so the commercial catalogue
 * endpoint never existed here and this step could not render a choice. Voice
 * identity is now deployment data (`agent_config.persona_id`/`voice_id`), and
 * the wizard goes straight from the template to the flow preview. Keep the URL
 * as a redirect so old bookmarks and in-flight signups never land on a 404.
 */
export default function StartVoiceRedirect() {
  redirect('/start/preview');
}

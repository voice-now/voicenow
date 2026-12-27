'use client';

import { useEffect } from 'react';
import { useRouter } from 'next/navigation';
import { SetupGuide } from '@/components/dashboard/setup-guide';
import { GuidedMetaWizard } from '@/components/integrations/guided-meta-wizard';
import { InstagramSetupPanel } from '@/components/integrations/instagram-setup-panel';
import { MessengerSetupPanel } from '@/components/integrations/messenger-setup-panel';
import { MetaHubSocialPanel } from '@/components/integrations/meta-hub-connect';
import { McpSetupPanel } from '@/components/integrations/mcp-setup-panel';
import { useActivation } from '@/lib/dashboard/use-activation';
import { useWaStatus } from '@/lib/use-wa-status';

/** Prototype punya route /setup. Dashboard memakai SetupGuide yang sama saat tenant masih menyiapkan. */
export default function SetupPage() {
  const router = useRouter();
  const activation = useActivation();
  const { hubConfigured } = useWaStatus();

  useEffect(() => {
    if (!activation.loading && !activation.setup) router.replace('/dashboard');
  }, [activation.loading, activation.setup, router]);

  if (activation.loading) return null;
  if (!activation.setup) return null;
  return (
    <div className="min-w-0 w-full space-y-5">
      <section id="dash-overview" className="w-full scroll-mt-4">
        <SetupGuide />
      </section>
      <section id="meta-wizard" className="w-full scroll-mt-4">
        <GuidedMetaWizard />
      </section>
      {hubConfigured ? (
        <section id="messenger-setup" className="w-full scroll-mt-4">
          <MetaHubSocialPanel />
        </section>
      ) : (
        <>
          <section id="messenger-setup" className="w-full scroll-mt-4">
            <MessengerSetupPanel />
          </section>
          <section id="instagram-setup" className="w-full scroll-mt-4">
            <InstagramSetupPanel />
          </section>
        </>
      )}
      <section id="mcp-setup" className="w-full scroll-mt-4">
        <McpSetupPanel />
      </section>
    </div>
  );
}

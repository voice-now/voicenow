'use client';

import { useEffect } from 'react';
import { useRouter } from 'next/navigation';
import { SetupGuide } from '@/components/dashboard/setup-guide';
import { GuidedMetaWizard } from '@/components/integrations/guided-meta-wizard';
import { McpSetupPanel } from '@/components/integrations/mcp-setup-panel';
import { useActivation } from '@/lib/dashboard/use-activation';

/** Prototype punya route /setup. Dashboard memakai SetupGuide yang sama saat tenant masih menyiapkan. */
export default function SetupPage() {
  const router = useRouter();
  const activation = useActivation();

  useEffect(() => {
    if (!activation.loading && !activation.setup) router.replace('/dashboard');
  }, [activation.loading, activation.setup, router]);

  if (activation.loading) return null;
  if (!activation.setup) return null;
  return (
    <div className="space-y-5">
      <SetupGuide />
      <GuidedMetaWizard />
      <McpSetupPanel />
    </div>
  );
}

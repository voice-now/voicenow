import { PageHeader } from '@/components/layout/page-header';
import { GuidedGuardrailsPanel } from '@/components/agents/GuidedGuardrailsPanel';

export const metadata = { title: 'Guardrails' };

export default function PagarPengamanPage() {
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title="Guardrails"
      />
      <GuidedGuardrailsPanel />
    </div>
  );
}

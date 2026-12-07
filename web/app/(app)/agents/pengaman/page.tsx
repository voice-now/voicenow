import { PageHeader } from '@/components/layout/page-header';
import { GuidedGuardrailsPanel } from '@/components/agents/GuidedGuardrailsPanel';

export const metadata = { title: 'Pagar pengaman agen' };

export default function PagarPengamanPage() {
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title="Pagar pengaman"
        description="Batas yang menjaga agen tetap sopan, fokus pada bisnis, dan aman untuk pelanggan."
      />
      <GuidedGuardrailsPanel />
    </div>
  );
}

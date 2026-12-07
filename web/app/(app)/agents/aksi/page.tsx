import { PageHeader } from '@/components/layout/page-header';
import { GuidedToolsPanel } from '@/components/agents/GuidedToolsPanel';

export const metadata = { title: 'Aksi & integrasi agen' };

export default function AksiIntegrasiPage() {
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title="Aksi & integrasi"
        description="Apa yang boleh dilakukan agen setelah memahami kebutuhan pelanggan."
      />
      <GuidedToolsPanel />
    </div>
  );
}

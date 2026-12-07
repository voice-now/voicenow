import { PageHeader } from '@/components/layout/page-header';
import { EvaluationTopicsPanel } from '@/components/agents/EvaluationTopicsPanel';

export const metadata = { title: 'Evaluasi & topik agen' };

export default function EvaluasiTopikPage() {
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title="Evaluasi & topik"
        description="Data yang dicatat agen, pertanyaan penilaian, dan ringkasan topik pelanggan."
      />
      <EvaluationTopicsPanel />
    </div>
  );
}

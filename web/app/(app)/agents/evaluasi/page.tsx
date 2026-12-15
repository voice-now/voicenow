import { PageHeader } from '@/components/layout/page-header';
import { EvaluationTopicsPanel } from '@/components/agents/EvaluationTopicsPanel';

export const metadata = { title: 'Evaluation & topics' };

export default function EvaluasiTopikPage() {
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title="Evaluation & topics"
      />
      <EvaluationTopicsPanel />
    </div>
  );
}

import { PageHeader } from '@/components/layout/page-header';
import { GuidedAudioQueuePanel } from '@/components/agents/GuidedAudioQueuePanel';

export const metadata = { title: 'Voice & queue' };

export default function SuaraAntreanPage() {
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title="Voice & queue"
      />
      <GuidedAudioQueuePanel />
    </div>
  );
}

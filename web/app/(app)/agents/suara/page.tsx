import { PageHeader } from '@/components/layout/page-header';
import { GuidedAudioQueuePanel } from '@/components/agents/GuidedAudioQueuePanel';

export const metadata = { title: 'Suara & antrean agen' };

export default function SuaraAntreanPage() {
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title="Suara & antrean"
        description="Pilih bagaimana agen terdengar dan apa yang terjadi saat banyak pelanggan menelepon."
      />
      <GuidedAudioQueuePanel />
    </div>
  );
}

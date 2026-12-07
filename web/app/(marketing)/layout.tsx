import { FloatingCallWidget } from '@/components/marketing/floating-call-widget';
import TrackPageview from '@/lib/track-pageview';

// DEMO-V2: CallSessionProvider pindah ke root layout supaya panggilan demo tetap
// hidup saat agen membuka /signup (grup (auth)).
export default function MarketingLayout({ children }: { children: React.ReactNode }) {
  return (
    <>
      <TrackPageview />
      <div className="marketing-scope min-h-screen bg-background text-foreground font-sans pb-[72px] sm:pb-0">{children}</div>
      <FloatingCallWidget />
    </>
  );
}

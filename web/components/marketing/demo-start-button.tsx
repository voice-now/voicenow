'use client';

import { usePathname } from 'next/navigation';
import { Mic } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { useCallCtx } from '@/components/marketing/call-session-provider';
import { demoContextForPath } from '@/lib/demo-context';
import { useT } from '@/lib/i18n/use-t';

/**
 * LANDING-V3-T3: mulai demo di halaman ini (konteks dari path: use-case, pricing, language),
 * menggantikan tautan `/#demo` yang membawa pengunjung keluar dari halamannya.
 * `enabled` false = demo dimatikan server; `live` = panggilan sedang berjalan.
 */
export function useDemoStart(surface: 'hero' | 'page' = 'page') {
  const { locale } = useT();
  const cs = useCallCtx();
  const pathname = usePathname();
  // Kontrol panggilan muncul sendiri di FloatingCallWidget selama panggilan hidup.
  const start = () => cs.startCall({ demo: true, locale, context: demoContextForPath(pathname), surface });
  return { start, enabled: cs.demoEnabled !== false, live: cs.state === 'connecting' || cs.state === 'connected' };
}

export function DemoStartButton({ variant = 'default', label, className = '' }: { variant?: 'default' | 'outline'; label?: string; className?: string }) {
  const { t } = useT();
  const demo = useDemoStart();
  if (!demo.enabled) return null;
  return (
    <Button type="button" size="lg" variant={variant} disabled={demo.live} onClick={demo.start} className={`h-11 rounded-lg px-6 font-semibold ${className}`}>
      <Mic size={16} className="mr-2" aria-hidden="true" /> {label ?? t.hero.ctaDemo}
    </Button>
  );
}

'use client';
import { usePolicy } from '@/lib/queries';
import { POLICY_DEFAULT, policyStatusLabel } from '@/lib/policy';

function badgeClass(): string {
  return 'inline-flex items-center rounded-full border border-border bg-secondary/50 px-3 py-1 text-xs font-medium';
}

type Doc = 'terms' | 'privacy';

// Status runtime hanya berlaku untuk versi halaman yang SAMA dengan versi API —
// "Berlaku sejak" tidak boleh menempel pada teks versi lain (deploy skew).
function liveFor(data: ReturnType<typeof usePolicy>['data'], doc: Doc, version: string): boolean {
  return !!data && data.source === 'api' && !data.failure && data.policy[`${doc}_version`] === version;
}

export function PolicyStatusBadge({ doc, version, drafted, draftedEn, lang = 'id' }: { doc: Doc; version: string; drafted: string; draftedEn: string; lang?: 'id' | 'en' }) {
  const { data } = usePolicy();
  const p = data?.policy ?? POLICY_DEFAULT;
  const live = liveFor(data, doc, version);
  const label = live
    ? policyStatusLabel(p, lang)
    : lang === 'en'
      ? `Release candidate, drafted ${draftedEn} (status unavailable)`
      : `Kandidat rilis, disusun ${drafted} (status tidak tersedia)`;
  return (
    <>
      <span className={badgeClass()} data-testid="policy-version-badge">{version}</span>
      <span className={badgeClass()} data-testid="policy-status-badge">{label}</span>
    </>
  );
}

export function PolicyEffectiveLine({ doc, version, drafted, lang = 'id' }: { doc: Doc; version: string; drafted: string; lang?: 'id' | 'en' }) {
  const { data } = usePolicy();
  const p = data?.policy ?? POLICY_DEFAULT;
  const live = liveFor(data, doc, version);
  const eff = live && p.status === 'active' && p.effective_at ? p.effective_at : null;
  const text = eff
    ? (lang === 'en' ? `effective ${eff}` : `Berlaku sejak ${eff}`)
    : (lang === 'en' ? `not yet effective (candidate ${drafted})` : `belum ditetapkan (kandidat ${drafted})`);
  return (
    <span>
      <span className="text-muted-foreground">{lang === 'en' ? 'Effective date:' : 'Tanggal berlaku:'} </span>
      <strong className="text-foreground" data-testid="policy-effective-line">{text}</strong>
      <span className="sr-only"> · {lang === 'en' ? 'policy' : 'kebijakan'} {version}</span>
    </span>
  );
}

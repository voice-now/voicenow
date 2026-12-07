'use client';

import { useT } from '@/lib/i18n/use-t';
import { LEGAL_ENTITY } from '@/lib/legal-entity';

export function CompanyIdentity({ footer = false }: { footer?: boolean }) {
  const { locale } = useT();
  const operator = locale === 'en' ? 'Operated by' : 'Dioperasikan oleh';

  return (
    <div className={`${footer ? 'max-w-xs text-xs' : 'text-sm'} leading-relaxed text-foreground/80`}>
      <p className="font-semibold text-foreground">
        {operator} {LEGAL_ENTITY.name}
      </p>
      <address className={`mt-2 space-y-1 not-italic${footer ? ' text-muted-foreground' : ''}`}>
        <p>{LEGAL_ENTITY.address}</p>
        <a href={`tel:${LEGAL_ENTITY.phone.replace(/[ -]/g, '')}`} className="block w-fit underline underline-offset-2">
          {LEGAL_ENTITY.phone}
        </a>
        <a href={`mailto:${LEGAL_ENTITY.email}`} className="block w-fit underline underline-offset-2">
          {LEGAL_ENTITY.email}
        </a>
      </address>
    </div>
  );
}

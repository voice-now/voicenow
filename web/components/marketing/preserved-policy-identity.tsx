'use client';

import { useT } from '@/lib/i18n/use-t';
import { CompanyIdentity } from './company-identity';

export function PreservedPolicyIdentity() {
  const { locale } = useT();
  const en = locale === 'en';
  return (
    <aside className="mx-auto mt-8 max-w-3xl rounded-xl border bg-secondary/40 p-4" role="note">
      <p className="mb-3 text-sm leading-relaxed">
        {en
          ? 'This preserved version contains an incorrect operator name and address. The correct company details are:'
          : 'Versi yang disimpan ini memuat nama dan alamat penyelenggara yang keliru. Identitas perusahaan yang benar adalah:'}
      </p>
      <CompanyIdentity />
    </aside>
  );
}

import type { Metadata } from 'next';
import { pageMeta } from '@/lib/seo';
import { UseCaseIndex } from '@/components/marketing/use-case-index';
import { enDict } from '@/lib/i18n/dictionaries/en';

// Metadata is Indonesian: LocaleProvider always seeds 'id' on the server, so
// crawlers only ever see the Indonesian render anyway.
export const metadata: Metadata = pageMeta({ title: `${enDict.useCase.indexTitle} · Voice Now`, description: enDict.useCase.indexSubtitle, path: '/use-case' });

export default function UseCaseIndexPage() {
  return <UseCaseIndex />;
}

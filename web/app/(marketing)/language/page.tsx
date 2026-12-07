import type { Metadata } from 'next';
import { pageMeta } from '@/lib/seo';
import { dict } from '@/lib/i18n/dictionaries/id';
import { enDict } from '@/lib/i18n/dictionaries/en';
import LanguageView from '@/components/marketing/language-view';
import { OMNI_LANGUAGES } from '@/lib/omni-languages';

export const metadata: Metadata = pageMeta({ title: `${enDict.languagePage.title} · Voice Now`, description: enDict.languagePage.subtitle, path: '/language' });

export default function LanguagePage() {
  const siteUrl = process.env.NEXT_PUBLIC_SITE_URL || 'http://localhost:3000';
  const jsonLd = {
    '@context': 'https://schema.org',
    '@type': 'CollectionPage',
    name: dict.languagePage.title,
    description: dict.languagePage.subtitle,
    url: siteUrl + '/language',
    hasPart: {
      '@type': 'ItemList',
      numberOfItems: 40,
      itemListElement: OMNI_LANGUAGES.map((l, i) => ({
        '@type': 'ListItem',
        position: i + 1,
        url: siteUrl + '/language#' + l.slug,
        name: l.displayNameEn,
      })),
    },
  };
  return (
    <>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }} />
      <LanguageView />
    </>
  );
}

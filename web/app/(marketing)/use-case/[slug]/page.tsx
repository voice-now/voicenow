import type { Metadata } from 'next';
import { pageMeta } from '@/lib/seo';
import { permanentRedirect } from 'next/navigation';
import { UseCaseDetail, type UseCaseSlug } from '@/components/marketing/use-case-detail';
import { dict } from '@/lib/i18n/dictionaries/id';
import { enDict } from '@/lib/i18n/dictionaries/en';
import { absoluteUrl, siteUrl } from '@/lib/site-url';

const SLUGS = Object.keys(dict.useCase.pages) as UseCaseSlug[];

const isSlug = (s: string): s is UseCaseSlug => (SLUGS as string[]).includes(s);

// DEMO-FIX-404: sinonim/salah-ketik slug umum (termasuk dari agent navigasi)
// → slug kanonik. Sumber kebenaran sama dgn VALID_USE_CASE_SLUGS di src/tools.py.
const SLUG_SYNONYMS: Record<string, UseCaseSlug> = {
  scafe: 'restoran', cafe: 'restoran', kafe: 'restoran', resto: 'restoran', restaurant: 'restoran', warung: 'restoran',
  hotel: 'hospitality', villa: 'hospitality', homestay: 'hospitality',
  spa: 'klinik', clinic: 'klinik',
  toko: 'retail', store: 'retail', 'toko-online': 'retail',
  property: 'properti', sewa: 'properti',
  kurir: 'logistik', pengiriman: 'logistik', logistic: 'logistik',
};

export function generateStaticParams() {
  return SLUGS.map((slug) => ({ slug }));
}

export async function generateMetadata({ params }: { params: Promise<{ slug: string }> }): Promise<Metadata> {
  const { slug } = await params;
  if (!isSlug(slug)) return {};
  // SEO-EN-20261118: judul/deskripsi/kartu share berbahasa Inggris (isi halaman tetap Indonesia).
  // Intent industri + "WhatsApp" eksplisit; nama produk = AI receptionist (LANDING-V2).
  const page = enDict.useCase.pages[slug];
  return pageMeta({ title: `AI Receptionist on WhatsApp for ${page.title} · Voice Now`, description: page.tagline, path: `/use-case/${slug}` });
}

export default async function UseCasePage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  if (!isSlug(slug)) {
    // DEMO-FIX-404: slug tak valid → redirect permanen ke slug kanonik bila
    // dikenali sinonimnya, kalau tidak ke indeks /use-case. Tidak pernah 404.
    const canon = SLUG_SYNONYMS[slug.toLowerCase()];
    permanentRedirect(canon ? `/use-case/${canon}` : '/use-case');
  }


  const page = dict.useCase.pages[slug];
  // Fallback localhost di sini dulu menulis URL lokal ke JSON-LD build produksi.
  const origin = siteUrl();
  const jsonLd = {
    '@context': 'https://schema.org',
    '@graph': [
      {
        '@type': 'Service',
        name: `Voice Now — ${page.title}`,
        description: page.tagline,
        serviceType: 'AI voice agent for inbound WhatsApp calls',
        areaServed: 'ID',
        provider: { '@type': 'Organization', name: 'Voice Now', url: origin },
        url: `${origin}/use-case/${slug}`,
      },
      {
        '@type': 'BreadcrumbList',
        itemListElement: [
          { '@type': 'ListItem', position: 1, name: 'Voice Now', item: origin },
          { '@type': 'ListItem', position: 2, name: dict.useCase.eyebrow, item: `${origin}/use-case` },
          { '@type': 'ListItem', position: 3, name: page.title, item: `${origin}/use-case/${slug}` },
        ],
      },
    ],
  };

  return (
    <>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }} />
      <UseCaseDetail slug={slug} />
    </>
  );
}

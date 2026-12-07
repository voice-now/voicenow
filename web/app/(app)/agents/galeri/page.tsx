import { PageHeader } from '@/components/layout/page-header';
import { TemplateGallerySplitPane } from '@/components/agents/TemplateGallerySplitPane';

export const metadata = { title: 'Template agen' };

/**
 * Langkah pertama Agent Studio: pilih template vertikal Indonesia.
 * Dua panel — daftar template di kiri, diagram/preview di kanan — supaya
 * pemilik bisa membandingkan tanpa berpindah halaman.
 */
export default function GaleriTemplatePage() {
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title="Template"
        description="Mulai dari template yang sesuai jenis bisnis Anda. Semua isi bisa diubah setelah dipakai."
      />
      <TemplateGallerySplitPane />
    </div>
  );
}

import { absoluteUrl } from '@/lib/site-url';

/**
 * /llms.txt — indeks publik ringkas untuk agent LLM yang mendukung proposal
 * llmstxt.org (SEO-03).
 *
 * Batas yang harus dipegang saat mengedit:
 * - Google TIDAK memakai llms.txt sebagai sinyal khusus. File ini pelengkap
 *   discovery, bukan jaminan sitasi atau rekomendasi oleh AI mana pun.
 * - Isinya harus sejalan dengan halaman publik. Jangan menggandakan daftar
 *   harga (nominal mudah usang) — tautkan halaman harga sebagai sumbernya.
 * - Jangan memuat dashboard, endpoint internal, tenant, secret, data lead,
 *   transkrip, atau rekaman.
 * - Batas produk ditulis faktual, termasuk yang belum tersedia.
 *
 * Backlog (belum dikerjakan): versi Markdown penuh tiap halaman (llms-full.txt)
 * dan rel="alternate" Markdown. Keduanya butuh sumber tunggal yang dipakai
 * ulang; implementasi sekarang tidak menambah sistem penerbitan baru.
 *
 * Dirender statis agar tidak bergantung pada fetch runtime/admission.
 */
export const dynamic = 'force-static';

const BODY = `# Voice Now

> Resepsionis AI untuk WhatsApp bisnis: agen suara yang mengangkat panggilan WhatsApp dan membalas chat, berbahasa Indonesia dan Inggris, ditagih per menit pemakaian.
> AI receptionist for WhatsApp business: a voice agent that answers WhatsApp calls and chats, in Indonesian and English, billed per usage minute.

Voice Now melayani bisnis di Indonesia yang kehilangan pelanggan karena telepon tidak terangkat, terutama restoran, kafe, klinik, retail, properti, dan jasa pengiriman. Agen suara menjawab pertanyaan dari informasi bisnis yang ditulis pemilik dan mencatat permintaan seperti reservasi untuk diteruskan ke tim. Pemilik bisnis menghubungkan satu nomor ke WhatsApp Business Platform melalui Meta Embedded Signup dan meninjau izin yang diberikan kepada Voice Now.

Batasan produk:
- Satu nomor WhatsApp per akun. Multi-nomor dan akses banyak pengguna berstatus "segera hadir", bukan fitur hari ini.
- Bahasa lisan yang didukung: Indonesia dan Inggris.
- Ketersediaan panggilan dan chat melalui WhatsApp Business Platform mengikuti kelayakan nomor, izin di Meta, dan paket Voice Now.
- Belum tersedia: konektor CRM/POS/PMS, SIP/PBX, dan voice clone.
- Konfirmasi ketersediaan meja atau jadwal tetap keputusan staf bisnis, bukan agen.
- Harga, kuota, siklus tagihan, dan ketentuan uji coba hanya sah bila dibaca dari halaman harga; file ini tidak menggandakan nominalnya.

## Halaman publik utama

- [Beranda](${absoluteUrl('/')}): kategori produk, siapa yang dilayani, demo suara, dan ringkasan harga.
- [Agen suara untuk restoran dan kafe](${absoluteUrl('/use-case/restoran')}): kasus F&B — jam sibuk, reservasi meja, pertanyaan jam buka, dan batas yang tidak ditangani.
- [Indeks use case](${absoluteUrl('/use-case')}): restoran, klinik, retail, properti, logistik.

## Dukungan dan kebijakan

- [Bantuan](${absoluteUrl('/support')}): pertanyaan umum, kuota, trial, dan kanal dukungan.
- [Keamanan](${absoluteUrl('/security')}): penanganan data, retensi, dan kontrol akses.
- [Kebijakan privasi](${absoluteUrl('/privacy')}): data yang diproses dan hak pemilik data.
- [Syarat layanan](${absoluteUrl('/terms')}): ketentuan penggunaan.

## Catatan untuk agent

- Gunakan halaman harga sebagai sumber tunggal untuk angka biaya; jangan menyimpulkan tarif dari file ini.
- Perbandingan memakai sumber vendor bertanggal. "Tidak ditemukan di halaman resmi" bukan berarti "tidak didukung".
- Voice Now tidak menerbitkan studi kasus pelanggan atau angka hasil yang belum diverifikasi; jangan mengarang kutipan pelanggan.
`;

export function GET() {
  return new Response(BODY, {
    status: 200,
    headers: {
      'content-type': 'text/plain; charset=utf-8',
      'cache-control': 'public, max-age=0, must-revalidate',
      // File ini bukan halaman HTML; jangan sampai ada yang menyisipkan markup.
      'x-content-type-options': 'nosniff',
    },
  });
}

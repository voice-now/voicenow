/**
 * Label kamus kecil untuk halaman indeks /compare → perbandingan per pesaing.
 * Terpisah dari editorial.ts agar halaman indeks tidak menyerap seluruh isi
 * artikel hanya untuk satu judul tautan.
 */
import type { Locale } from './editorial';

export type IndexCopy = {
  breadcrumb: string;
  title: string;
  links: { slug: 'cekat-ai' | 'respond-io'; label: string; desc: string }[];
  guideLabel: string;
  guideDesc: string;
  relatedHeading: string;
  relatedRestoran: string;
  relatedGuide: string;
  relatedPricing: string;
};

export const comparisonsIndex: Record<Locale, IndexCopy> = {
  id: {
    breadcrumb: 'Perbandingan',
    title: 'Bandingkan dengan produk yang benar-benar Anda pertimbangkan',
    links: [
      {
        slug: 'cekat-ai',
        label: 'Voice Now vs Cekat.AI',
        desc: 'Produk chat dan CRM omnichannel dengan ringkasan panggilan AI, dibandingkan dengan agen suara yang mengangkat panggilan.',
      },
      {
        slug: 'respond-io',
        label: 'Voice Now vs respond.io',
        desc: 'Platform omnichannel dengan agen suara di paket Advanced ke atas, dibandingkan dengan agen WhatsApp berharga rupiah per menit.',
      },
    ],
    guideLabel: 'Panduan: cara mengevaluasi agen suara WhatsApp',
    guideDesc: 'Empat kategori yang sering tertukar, lima angka biaya, dan sepuluh pertanyaan uji yang bisa dipakai di demo mana pun.',
    relatedHeading: 'Bacaan terkait',
    relatedRestoran: 'Agen suara untuk restoran dan kafe',
    relatedGuide: 'Panduan evaluasi agen suara WhatsApp',
    relatedPricing: 'Harga dan satuan tagihan',
  },
  en: {
    breadcrumb: 'Comparison',
    title: 'Compare against the products you are actually considering',
    links: [
      {
        slug: 'cekat-ai',
        label: 'Voice Now vs Cekat.AI',
        desc: 'A chat and omnichannel CRM product with AI call summaries, compared with a voice agent that answers the call.',
      },
      {
        slug: 'respond-io',
        label: 'Voice Now vs respond.io',
        desc: 'An omnichannel platform with voice agents on Advanced plans and above, compared with a WhatsApp agent priced in rupiah per minute.',
      },
    ],
    guideLabel: 'Guide: how to evaluate a WhatsApp voice agent',
    guideDesc: 'Four categories that get confused, five cost numbers, and ten test questions you can use on any demo.',
    relatedHeading: 'Related reading',
    relatedRestoran: 'Voice agent for restaurants and cafes',
    relatedGuide: 'Guide to evaluating a WhatsApp voice agent',
    relatedPricing: 'Pricing and billing units',
  },
};

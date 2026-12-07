import type { Metadata } from 'next';
import { pageMeta } from '@/lib/seo';
import { LegalHeader } from '@/components/marketing/legal-header';
import Link from 'next/link';
import { DemoStartButton } from '@/components/marketing/demo-start-button';
import { PrelaunchLegalNotice } from '@/components/marketing/prelaunch-legal-notice';
import { Fold } from '@/components/marketing/fold';
import { CompanyIdentity } from '@/components/marketing/company-identity';
import { LEGAL_ENTITY } from '@/lib/legal-entity';

// CS-1: halaman publik selalu tampil penuh — gate admission hanya via notice
// klien (usePrelaunch), sama seperti /support, sehingga toggle OFF memulihkan.
export const metadata: Metadata = pageMeta({
  title: 'Security · Voice Now',
  description: 'How Voice Now handles data and business permissions on the WhatsApp Business Platform.',
  path: '/security',
});

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="mt-10">
      <h2 className="text-lg font-semibold tracking-tight mb-3">{title}</h2>
      <div className="text-sm leading-relaxed text-muted-foreground space-y-3">{children}</div>
    </section>
  );
}

const EMBEDDED_SIGNUP_DOCS = 'https://developers.facebook.com/documentation/business-messaging/whatsapp/embedded-signup/overview';

export default function SecurityPage() {
  return (
    <div className="max-w-3xl mx-auto px-4 py-10 md:py-16">
      <LegalHeader />
      <PrelaunchLegalNotice />
      <h1 className="text-3xl md:text-[32px] font-bold tracking-tight">Keamanan dan kontrol akses</h1>
      <p className="mt-4 text-base leading-relaxed text-muted-foreground">
        Voice Now menangani panggilan dan pesan masuk melalui WhatsApp Business Platform sesuai fitur yang Anda aktifkan.
        Akses ke nomor bisnis diberikan oleh pemilik melalui Meta Embedded Signup. Pesan massal tidak termasuk layanan.
      </p>

      <Section title="Data dan kendali di tangan Anda">
        <ul className="list-disc pl-5 space-y-1.5">
          <li>
            Penelepon yang memulai. Anda tetap wajib memberi tahu penelepon tentang agen AI dan datanya
            (<Link href="/privacy#pasal-9" className="underline">Kebijakan Privasi Pasal 9</Link>).
          </li>
          <li>Audio tidak direkam dan transkrip lengkap pelanggan WhatsApp tidak disimpan.</li>
          <li>
            Catatan panggilan milik Anda: ekspor sebagai CSV dari dashboard, atau minta penghapusan
            (<Link href="/privacy#pasal-5" className="underline">Kebijakan Privasi Pasal 5</Link>).
          </li>
          <li>
            Teks uji internal disimpan dengan persetujuan, dengan retensi bawaan 30 hari. Masa simpan lainnya di{' '}
            <Link href="/privacy#pasal-6" className="underline">Kebijakan Privasi Pasal 6</Link>.
          </li>
        </ul>
      </Section>

      <Section title="Kalau nomor ditinjau WhatsApp">
        <ul className="list-disc pl-5 space-y-1.5">
          <li>Tinjau status akun dan nomor Anda di WhatsApp Manager. Tim kami bisa membantu.</li>
          <li>Bila Meta mengizinkan pergantian, gunakan nomor bisnis pengganti yang memenuhi syarat.</li>
          <li>Info bisnis, persona, catatan panggilan, dan tiket Voice Now tetap ada di akun Anda.</li>
          <li>Ada panduan untuk mengumumkan nomor baru ke pelanggan.</li>
        </ul>
        <p className="text-xs">
          Rincian di <Link href="/terms#status" className="underline">Syarat &amp; Ketentuan Pasal 6</Link>. Kami tidak menjanjikan lama
          peninjauan atau waktu pemulihan.
        </p>
      </Section>

      <Section title="Yang tidak kami janjikan">
        <ul className="list-disc pl-5 space-y-1.5 rounded-xl border border-amber-200 bg-amber-50/70 py-4 pr-4 pl-9 dark:border-amber-900/40 dark:bg-amber-950/20">
          <li>Kebal blokir atau bebas peninjauan WhatsApp.</li>
          <li>SLA uptime kontraktual.</li>
          <li>Refund atas pemblokiran oleh WhatsApp atau Meta.</li>
          <li>Tanggal rilis fitur yang ditandai &ldquo;Segera hadir&rdquo;.</li>
        </ul>
      </Section>

      <Section title="Cara kerja koneksi WhatsApp">
        <p>
          Di alur Meta Embedded Signup, Anda memilih akun dan nomor WhatsApp bisnis, meninjau izin, dan menentukan akses
          yang diberikan kepada Voice Now. Anda tetap mengelola nomor di Meta dan dapat mencabut akses melalui pengaturan
          bisnis Meta.
        </p>
        <p>
          Fitur pesan dan panggilan bergantung pada kelayakan nomor di Meta dan opsi koneksi yang dipilih. Biaya Voice Now
          mengikuti paket Starter / Pro / Bisnis. Cakupan Enterprise dibahas bersama tim.
        </p>
        <a href={EMBEDDED_SIGNUP_DOCS} className="inline-block underline">Dokumentasi Meta Embedded Signup</a>
      </Section>

      <p className="mt-10 text-sm text-muted-foreground">
        Pertanyaan keamanan? Hubungi <a href={'mailto:' + LEGAL_ENTITY.privacyEmail} className="underline">{LEGAL_ENTITY.privacyEmail}</a>.
      </p>
      <div className="mt-3"><CompanyIdentity /></div>

      {/* LANDING-V3-T3: pengunjung yang ragu tidak berhenti di dokumen: dengar sendiri atau coba. */}
      <section id="cta" className="mt-12 rounded-2xl border border-border p-6 md:p-8">
        <h2 className="text-xl font-semibold tracking-tight text-foreground">Masih ragu? Dengar sendiri.</h2>
        <div className="mt-5 flex flex-wrap items-center gap-4">
          <DemoStartButton />
          <Link href="/signup?plan=trial" className="inline-flex min-h-11 items-center rounded-md font-semibold text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">Coba gratis 7 hari</Link>
        </div>
      </section>

      <div className="mt-12">
        <Fold title="English version" lang="en">
          <p className="font-semibold text-foreground">Security and access controls</p>
          <p>
            Voice Now handles incoming calls and messages through the WhatsApp Business Platform according to the features
            you enable. The service does not send bulk messages. Meta may review or restrict your number under its policies.
            We can help you check account status
            and, where Meta permits, connect an eligible replacement number while keeping your Voice Now settings and records.
          </p>
          <p>
            Starting a call does not replace your responsibility to inform callers about the AI agent and their data,
            as described in <Link href="/privacy#pasal-9" className="underline">Privacy Policy Article 9</Link>.
            Voice Now does not record audio or store full WhatsApp customer transcripts. Internal test text is saved with
            consent (30 days by default). Retention for every data category is in{' '}
            <Link href="/privacy#pasal-6" className="underline">Privacy Policy Article 6</Link>.
          </p>
          <p>
            In Meta Embedded Signup, you choose your business account and number, review the requested permissions,
            and decide what access to grant. You can revoke access in your Meta business settings. Messaging and calling
            depend on number eligibility and the available connection options. Pricing follows the Starter / Pro / Business
            plans, with Enterprise scope agreed with our team.{' '}
            <a href={EMBEDDED_SIGNUP_DOCS} className="underline">Meta Embedded Signup documentation</a>
          </p>
          <p className="text-xs">
            Indonesian is the governing language. For help, email{' '}
            <a href={'mailto:' + LEGAL_ENTITY.email} className="underline">{LEGAL_ENTITY.email}</a>. For privacy requests, email{' '}
            <a href={'mailto:' + LEGAL_ENTITY.privacyEmail} className="underline">{LEGAL_ENTITY.privacyEmail}</a>.
          </p>
        </Fold>
      </div>
    </div>
  );
}

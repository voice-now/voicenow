import type { Metadata } from 'next';
import { pageMeta } from '@/lib/seo';
import { LegalHeader } from '@/components/marketing/legal-header';
import { PolicyEffectiveLine, PolicyStatusBadge } from '@/components/marketing/policy-status';
import Link from 'next/link';
import { LEGAL_ENTITY } from '@/lib/legal-entity';

export const metadata: Metadata = pageMeta({
  title: 'Terms & Conditions · Voice Now',
  description: `Terms and conditions for using Voice Now, operated by ${LEGAL_ENTITY.name}.`,
  path: '/terms',
});

// Status dan tanggal berlaku mengikuti GET /api/policy untuk versi ini.
const version = 'v1.9';
const draftedDate = '24 November 2026';
const draftedDateEn = '24 November 2026';
const previousVersion = 'v1.8 (11 November 2026)';
const salesUrl = 'https://wa.me/6289676949700';

function Section({ id, title, children }: { id: string; title: string; children: React.ReactNode }) {
  return (
    <section id={id} className="scroll-mt-8">
      <h2 className="text-lg font-semibold tracking-tight mt-10 mb-3">{title}</h2>
      <div className="text-sm leading-relaxed text-muted-foreground space-y-3">{children}</div>
    </section>
  );
}

export default function TermsPage() {
  return (
    <div className="max-w-3xl mx-auto px-4 py-10 md:py-16">
        <LegalHeader />
      {/* Header */}
      <div className="mb-8">
        <div className="flex flex-wrap items-center gap-2 mb-4">
          <PolicyStatusBadge doc="terms" version={version} drafted={draftedDate} draftedEn={draftedDateEn} lang="id" />
        </div>
        <h1 className="text-3xl md:text-[32px] font-bold tracking-tight">Syarat &amp; Ketentuan</h1>
        <p className="mt-3 text-sm leading-relaxed text-muted-foreground">
          Syarat dan ketentuan ini mengatur penggunaan layanan Voice Now yang dikelola oleh{' '}
          <strong className="font-semibold text-foreground">{LEGAL_ENTITY.name}</strong> (selanjutnya disebut
          &ldquo;Kami&rdquo;). Dengan mendaftar, mengaktifkan trial, atau menggunakan layanan, Anda
          (&ldquo;Pelanggan&rdquo;) dianggap telah membaca, memahami, dan menyetujui seluruh ketentuan di bawah ini.
        </p>
        <div className="mt-3 space-y-1 border-l-2 border-primary/30 pl-3 text-xs leading-relaxed text-muted-foreground">
          <p>{LEGAL_ENTITY.address}</p>
          <p>
            {LEGAL_ENTITY.phone}{' · '}
            <a href={`mailto:${LEGAL_ENTITY.email}`} className="underline">{LEGAL_ENTITY.email}</a>{' · '}
            <a href={`mailto:${LEGAL_ENTITY.privacyEmail}`} className="underline">{LEGAL_ENTITY.privacyEmail}</a>
          </p>
          <a href={LEGAL_ENTITY.website} className="underline">{LEGAL_ENTITY.website}</a>
        </div>
      </div>

      {/* D-24 (28 November 2026): katalog kredit terpadu menggantikan D-15 untuk invoice baru.
          Catatan ini juga menandai bagian harga/kuota di bawah agar dibaca bersama katalog D-24. */}
      <section
        aria-labelledby="oss-note-title"
        data-testid="terms-oss-note"
        className="mb-8 rounded-xl border border-primary/30 bg-primary/5 px-4 py-4 text-sm leading-relaxed"
      >
        <h2 id="oss-note-title" className="text-base font-semibold text-foreground">
          Open-source deployment note
        </h2>
        <p className="mt-2 text-muted-foreground">
          Voice Now is distributed under the Apache-2.0 license. The project does not sell plans, credits, or top-ups.
          Every deployment is owned by the operator, who is responsible for the infrastructure, the AI and speech
          provider accounts, and the Meta Business credentials used with it.
        </p>
      </section>

      {/* Daftar isi singkat */}
      <nav className="rounded-xl border border-border/60 bg-card/50 p-4 mb-8">
        <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground mb-2">Daftar isi</p>
        <ol className="grid gap-1 text-sm sm:grid-cols-2">
          <li><a href="#definisi" className="text-primary hover:underline">1. Definisi &amp; ruang lingkup</a></li>
          <li><a href="#paket" className="text-primary hover:underline">2. Paket &amp; kuota</a></li>
          <li><a href="#trial" className="text-primary hover:underline">3. Trial 7 hari</a></li>
          <li><a href="#topup" className="text-primary hover:underline">4. Top-up</a></li>
          <li><a href="#pembayaran" className="text-primary hover:underline">5. Pembayaran</a></li>
          <li><a href="#status" className="text-primary hover:underline">6. Status layanan &amp; Komitmen Pemulihan</a></li>
          <li><a href="#penghentian" className="text-primary hover:underline">7. Penghentian &amp; penghapusan data</a></li>
          <li><a href="#larangan" className="text-primary hover:underline">8. Penggunaan yang dilarang</a></li>
          <li><a href="#perubahan" className="text-primary hover:underline">9. Perubahan ketentuan</a></li>
        </ol>
      </nav>

      <Section id="definisi" title="1. Definisi & ruang lingkup layanan">
        <p>
          Voice Now adalah agen suara berbasis AI yang <strong className="text-foreground">menjawab panggilan masuk</strong> pada
          nomor WhatsApp bisnis Pelanggan yang memenuhi syarat. Pelanggan menghubungkan nomor melalui{' '}
          <strong className="text-foreground">Meta Embedded Signup</strong> untuk memilih akun dan nomor bisnis, meninjau izin,
          serta memberikan akses yang diperlukan melalui <strong className="text-foreground">WhatsApp Business Platform</strong>.
          Voice Now menggunakan informasi bisnis yang diberikan Pelanggan untuk menjawab pertanyaan, mencatat hasil,
          dan meneruskan ke staf bila diperlukan.
        </p>
        <ul className="list-disc pl-5 space-y-1">
          <li><strong className="text-foreground">Pelanggan</strong> adalah pemilik akun yang mendaftarkan nomor WhatsApp Business.</li>
          <li><strong className="text-foreground">Penelepon</strong> adalah pelanggan dari Pelanggan yang menelepon nomor tersebut.</li>
          <li><strong className="text-foreground">Menit</strong> dihitung per menit panggilan yang dijawab agen, dibulatkan sesuai metering sistem.</li>
        </ul>
        <p>
          Layanan ini <strong className="text-foreground">tidak mengirim pesan massal</strong>, tidak melakukan blast, dan tidak
          menghubungi nomor yang belum pernah berinteraksi dengan bisnis Pelanggan.
        </p>
      </Section>

      <Section id="paket" title="2. Open source & deployment">
        <p>
          Voice Now adalah perangkat lunak open source berlisensi Apache-2.0. Tidak ada biaya langganan, kredit,
          atau tagihan per menit dari proyek ini. Anda menjalankan Voice Now di infrastruktur sendiri dan membayar
          langsung penyedia AI, suara, dan layanan Meta yang Anda pilih.
        </p>
        <p>
          Ketersediaan panggilan dan chat bergantung pada akun WhatsApp Business Platform milik Anda, izin yang
          diberikan melalui aplikasi Meta Anda sendiri, serta konfigurasi server yang Anda kelola.
        </p>
      </Section>

      <Section id="topup" title="3. No top-ups or plan quotas">
        <p>
          Voice Now tidak menjual kredit atau top-up. Kuota dan biaya pemakaian sepenuhnya ditentukan oleh penyedia
          model bahasa, penyedia suara, dan layanan Meta yang Anda hubungkan sendiri. Periksa kebijakan dan harga
          masing-masing penyedia sebelum mengaktifkan agen untuk pelanggan.
        </p>
      </Section>
      <Section id="pembayaran" title="5. Payments and refunds">
        <p>
          Voice Now does not process payments, invoices, or refunds. The operator pays the AI, speech, and Meta
          providers they connect directly, under those providers&rsquo; own billing terms. Any refund, cancellation, or
          dispute about a provider charge is handled with that provider.
        </p>
        <p>
          Because the project is free and open source, there is no plan to cancel, no prepaid period, and no
          automatic renewal created by Voice Now. Contact the maintainers at{' '}
          <a href="mailto:support@voicenow.id" className="underline">support@voicenow.id</a> for questions about this
          document.
        </p>
      </Section>

      <Section id="status" title="6. Status layanan & Komitmen Pemulihan">
        <p>
          {LEGAL_ENTITY.name} menyediakan integrasi Voice Now melalui <strong className="text-foreground">WhatsApp Business Platform</strong>.
          Pelanggan tetap mengelola nomor bisnis dan aksesnya di Meta. Ketersediaan panggilan dan pesan mengikuti
          kelayakan nomor, status akun, izin yang diberikan di Meta, dan fitur paket Pelanggan.
          Penggunaan WhatsApp tetap tunduk pada ketentuan dan kebijakan Meta yang berlaku.
        </p>
        <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-4 dark:border-amber-900/40 dark:bg-amber-950/20">
          <p className="text-sm font-semibold text-foreground">Tanpa SLA dan tanpa garansi anti-pemblokiran</p>
          <p className="mt-1.5 text-sm leading-relaxed">
            Karena kebijakan penegakan WhatsApp berada di luar kendali Kami, Kami{' '}
            <strong className="text-foreground">tidak memberikan SLA uptime kontraktual dan tidak memberikan jaminan
            bahwa nomor tidak akan pernah ditinjau atau dibatasi oleh WhatsApp</strong>. Kondisi ini berlaku untuk
            seluruh paket, termasuk trial.
          </p>
          <p className="mt-2 text-sm leading-relaxed">
            Konsekuensinya, <strong className="text-foreground">tidak ada refund atas pemblokiran, peninjauan, atau
            pembatasan yang dilakukan oleh WhatsApp/Meta</strong>. Pengembalian
            dana untuk alasan di luar pembatasan WhatsApp mengikuti Pasal 5 (Pembayaran, pembatalan &amp; pengembalian
            dana) dan <Link href="/refund" className="underline">Kebijakan Pengembalian Dana</Link>.
          </p>
        </div>
        <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-4 dark:border-emerald-900/40 dark:bg-emerald-950/20 mt-4">
          <p className="text-sm font-semibold text-foreground">Komitmen Pemulihan - yang Kami siapkan bila terjadi peninjauan</p>
          <p className="mt-1.5 text-sm leading-relaxed">
            Kami membantu Pelanggan meninjau status akun di Meta dan menentukan langkah pemulihan.
          </p>
          <ul className="list-disc pl-5 mt-2 space-y-1 text-sm">
            <li><strong className="text-foreground">Nomor bisnis terpisah</strong> untuk memisahkan operasional bisnis dari percakapan pribadi pemilik.</li>
            <li><strong className="text-foreground">Pergantian nomor</strong> dapat dibantu jika nomor pengganti memenuhi syarat Meta dan pergantian tersebut diizinkan.</li>
            <li><strong className="text-foreground">Data Voice Now tetap tersedia</strong> di akun Pelanggan, termasuk pengaturan bisnis, persona agen, basis pengetahuan, catatan panggilan, pesanan, dan tiket.</li>
            <li><strong className="text-foreground">Panduan pengumuman ulang nomor</strong> - template dan checklist untuk memperbarui bio, Google Business Profile, link wa.me, dan kanal pelanggan.</li>
          </ul>
          <p className="mt-2 text-xs leading-relaxed">
            Rincian pemulihan ada di <Link href="/security" className="underline">Keamanan</Link>.
            Waktu peninjauan dan keputusan pemulihan di Meta mengikuti proses Meta.
          </p>
        </div>
      </Section>

      <Section id="penghentian" title="7. Penghentian, penangguhan, dan penghapusan">
        <ul className="list-disc pl-5 space-y-1">
          <li>Pelanggan dapat berhenti berlangganan kapan saja dari dashboard. Akses paket tetap aktif sampai akhir periode yang sudah dibayar.</li>
          <li>Kami dapat menangguhkan layanan bila mendeteksi penyalahgunaan, pelanggaran hukum, atau risiko keamanan yang membahayakan platform.</li>
          <li>Akun trial yang tidak beralih ke paket berbayar akan dihentikan sesuai Pasal 3. Akun berbayar yang menunggak akan ditangguhkan setelah periode tenggang penagihan, lalu dihapus mengikuti retensi yang sama bila tidak ada pelunasan.</li>
          <li>Saat penghapusan, salinan data di server layanan akan dihapus. Permintaan penghapusan yang terverifikasi diselesaikan paling lambat 30 hari, dan catatan tagihan serta bukti persetujuan dikecualikan dari penghapusan umum. Data lain dan salinannya mengikuti Kebijakan Privasi Pasal 6. Data yang masih dalam masa retensi 30 hari dapat dipulihkan atas permintaan ke <a href="mailto:support@voicenow.id" className="underline">support@voicenow.id</a>.</li>
        </ul>
        <p>
          Nomor WhatsApp admin yang Pelanggan isi saat onboarding bersifat opsional dan dipakai{' '}
          <strong className="text-foreground">hanya untuk notifikasi layanan</strong> — pengingat trial dan pemberitahuan
          gangguan — serta bantuan; nomor tersebut{' '}
          <strong className="text-foreground">tidak dipakai untuk pemasaran pihak ketiga</strong> dan tidak dijual atau
          dibagikan kepada pengiklan.
        </p>
      </Section>

      <Section id="larangan" title="8. Penggunaan yang dilarang">
        <p>Pelanggan dilarang menggunakan Voice Now untuk:</p>
        <ul className="list-disc pl-5 space-y-1">
          <li>Mengirim pesan massal, spam, atau menghubungi nomor yang belum pernah berinteraksi dengan bisnis Pelanggan.</li>
          <li>Penipuan, pengelabuan, impersonasi, atau pelanggaran hukum dan hak pihak ketiga.</li>
          <li>Upaya membobol, membebani berlebihan, atau mengganggu infrastruktur Voice Now maupun WhatsApp.</li>
          <li>Mengunggah konten yang melanggar hukum, mengandung ujaran kebencian, atau materi yang dilarang peraturan perundang-undangan Indonesia.</li>
        </ul>
        <p>Pelanggaran dapat berujung pada penangguhan atau penghentian akun tanpa kewajiban refund untuk periode yang sudah berjalan.</p>
      </Section>

      <Section id="perubahan" title="9. Perubahan ketentuan, versi, dan tanggal berlaku">
        <p>
          Kami dapat memperbarui Syarat &amp; Ketentuan ini dari waktu ke waktu untuk menyesuaikan perubahan produk,
          regulasi, atau operasional. Perubahan material akan diumumkan melalui dashboard atau email akun, dan versi
          terbaru akan selalu tersedia di halaman ini.
        </p>
        <div className="rounded-lg border border-border/60 bg-card px-4 py-3 text-sm flex flex-wrap gap-x-6 gap-y-1">
          <span><span className="text-muted-foreground">Versi:</span> <strong className="text-foreground">{version}</strong></span>
          <PolicyEffectiveLine doc="terms" version={version} drafted={draftedDate} lang="id" />
          <span><span className="text-muted-foreground">Versi sebelumnya:</span>{' '}
            <Link href="/terms/v1.8" className="underline">{previousVersion}</Link>
          </span>
        </div>
        <div className="mt-3 rounded-lg border border-border/60 bg-card px-4 py-3 text-sm">
          <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Riwayat versi</p>
          <p className="mt-1.5 text-xs"><strong className="text-foreground">v1.9 — kandidat {draftedDate}</strong> — koneksi melalui WhatsApp Business Platform dan pembaruan identitas badan usaha.</p>
          <p className="mt-1 text-xs"><strong className="text-foreground">v1.8 — kandidat 11 November 2026</strong> — AI Inbox untuk Pro/Bisnis berbayar (menggantikan pernyataan balasan AI chat belum tersedia); trial berisi fitur Pro kecuali AI Inbox.</p>
          <p className="mt-1 text-xs"><Link href="/terms/v1.7" className="font-semibold text-foreground underline">v1.7 — kandidat 28 Oktober 2026</Link> — koreksi identitas badan usaha; substansi v1.6 tidak berubah.</p>
          <p className="mt-1 text-xs"><Link href="/terms/v1.6" className="font-semibold text-foreground underline">v1.6 — kandidat 21 Oktober 2026</Link> — katalog D-15 (Starter/Pro/Bisnis), paket tahunan 365 hari dalam 12 siklus kuota, kode diskon untuk N pembayaran pertama; menggantikan kandidat v1.5.</p>
          <p className="mt-1 text-xs"><strong className="text-foreground">v1.5 — kandidat 14 Oktober 2026, tidak pernah berlaku</strong> — akhir trial: yang dihapus setelah 30 hari adalah container dan volume data layanan; data lain mengikuti Kebijakan Privasi.</p>
          <p className="mt-1 text-xs"><strong className="text-foreground">v1.4 — 28 September 2026</strong> — pasal Pembayaran, pembatalan &amp; pengembalian dana; rujukan ke Kebijakan Pengembalian Dana.</p>
          <p className="mt-1 text-xs"><strong className="text-foreground">v1.3 — 23 September 2026</strong> — penghapusan klaim rekaman &amp; transkrip yang tidak dilakukan produk.</p>
        </div>
        <p className="text-xs">
          Dengan melanjutkan penggunaan layanan setelah tanggal berlaku versi baru, Pelanggan dianggap menyetujui
          perubahan tersebut. Bila tidak setuju, Pelanggan dapat menghentikan langganan sebelum perubahan berlaku.
        </p>
      </Section>

      <div className="mt-12 rounded-xl border border-border/60 bg-secondary/20 p-5">
        <h3 className="text-sm font-semibold">Pertanyaan tentang ketentuan ini?</h3>
        <p className="mt-1.5 text-sm leading-relaxed text-muted-foreground">
          Hubungi tim Voice Now melalui <a href={`mailto:${LEGAL_ENTITY.email}`} className="underline">{LEGAL_ENTITY.email}</a> atau surat ke {LEGAL_ENTITY.address}. Kami akan
          membantu menjelaskan pasal yang relevan dengan kasus Anda.
        </p>
      </div>

      {/* English version */}
      <div className="mt-16 border-t border-border pt-10" lang="en">
        <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">English version - for reference</p>
        <h2 className="mt-2 text-2xl font-bold tracking-tight">Terms &amp; Conditions</h2>
        <div className="mt-2 space-y-3 text-sm leading-relaxed text-muted-foreground">
          <p>The Indonesian Terms govern. This English summary is provided for reference.</p>
          <p>
            Voice Now is operated by <strong className="text-foreground">{LEGAL_ENTITY.name}</strong> at {LEGAL_ENTITY.address}.
            Business phone {LEGAL_ENTITY.phone}. For help, email{' '}
            <a href={'mailto:' + LEGAL_ENTITY.email} className="underline">{LEGAL_ENTITY.email}</a>. For privacy requests, email{' '}
            <a href={'mailto:' + LEGAL_ENTITY.privacyEmail} className="underline">{LEGAL_ENTITY.privacyEmail}</a>.
            Website <a href={LEGAL_ENTITY.website} className="underline">{LEGAL_ENTITY.website}</a>.
          </p>
          <p>
            Business owners connect a number to the WhatsApp Business Platform through Meta Embedded Signup.
            They select their business account and number, review the requested permissions, and decide what access to grant.
            Call and messaging features depend on Meta account status, number eligibility, granted permissions, and the plan.
            Meta may review or restrict a number under its policies. There is no contractual uptime SLA or refund for reviews
            or restrictions imposed by WhatsApp or Meta. Voice Now can help review the account status, retain the Voice Now
            setup and service records, and assist with a replacement number and customer announcement where Meta allows it.
          </p>
          <p>
            The 7-calendar-day trial starts when the business number connects and includes AI Voice + AI Inbox, with
            300 credits (once per WhatsApp number) and no credit card. The agent keeps answering within the remaining trial quota during a 3-day grace
            period. The trial ends without an automatic invoice. You can choose a plan in Billing at any time. With no paid
            plan after the grace period, service stops and
            the service-server copies are kept for 30 days for restoration on request, then deleted. Other data and copies follow{' '}
            <Link href="/privacy#pasal-6" className="underline">Privacy Policy Article 6</Link>. Verified deletion requests are
            completed within 30 days. Billing records and consent proofs are excluded from general deletion. The optional
            admin WhatsApp number is used for service notices and support.
          </p>
          <p>
            The operator pays provider invoices directly. Voice Now does not process payments or issue refunds. Cancelling keeps access through the paid period. Refunds for the remaining period follow the{' '}
            <Link href="/refund" className="underline">Refund Policy</Link>, which forms part of these Terms.
          </p>
          <p>
            Voice Now is Apache-2.0 open source. The project does not charge for plans, credits, or top-ups. The operator
            pays the AI, speech, and Meta services they connect directly, and owns the deployment, data, and provider
            accounts. No automatic billing, renewal, or overage charge is created by Voice Now.
          </p>
          <p>
            Paid Pro and Business subscribers can enable AI Inbox after accepting its notice and connecting the business
            account. AI Inbox replies to incoming one-to-one chats started by customers. Groups, status, channels, and
            broadcasts are excluded. Attachments and voice notes are handed to staff. The owner can pause replies and
            Voice Now may pause them to protect the number. Team inbox, multiple users, multiple numbers, and PMS, POS, or
            CRM connectors are not currently available. Features marked &ldquo;Coming soon&rdquo; are excluded until released.
          </p>
          <p>
            Version {version}. <PolicyEffectiveLine doc="terms" version={version} drafted={draftedDateEn} lang="en" />.{' '}
            <Link href="/terms/v1.8" className="underline">Previous version v1.8</Link>
          </p>
        </div>
      </div>
    </div>
  );
}

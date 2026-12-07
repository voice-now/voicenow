import type { Metadata } from 'next';
import { pageMeta } from '@/lib/seo';
import { LegalHeader } from '@/components/marketing/legal-header';
import { PolicyEffectiveLine, PolicyStatusBadge } from '@/components/marketing/policy-status';
import Link from 'next/link';
import { prelaunch } from '@/lib/prelaunch';
import { PrelaunchLegalNotice } from '@/components/marketing/prelaunch-legal-notice';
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
      {prelaunch && <PrelaunchLegalNotice />}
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
        aria-labelledby="d24-note-title"
        data-testid="terms-d24-note"
        className="mb-8 rounded-xl border border-primary/30 bg-primary/5 px-4 py-4 text-sm leading-relaxed"
      >
        <h2 id="d24-note-title" className="text-base font-semibold text-foreground">
          Pembaruan katalog D-24 — 28 November 2026
        </h2>
        <p className="mt-2 text-muted-foreground">
          Mulai 28 November 2026, penagihan baru memakai <strong className="text-foreground">Kredit Terpadu</strong>:
          <strong className="text-foreground"> 1 menit telepon AI = 20 kredit</strong> (dihitung per 3 detik, minimum 1
          kredit untuk panggilan yang terjawab, 0 kredit untuk panggilan yang tidak terjawab) dan
          <strong className="text-foreground"> 1 balasan chat AI = 1 kredit</strong>. Kredit dapat dipakai bebas campur
          untuk telepon maupun chat dalam satu saldo.
        </p>
        <ul className="mt-2 list-disc space-y-1 pl-5 text-muted-foreground">
          <li><strong className="text-foreground">Starter Rp399.000/bulan (Rp3.990.000/tahun):</strong> 1.500 kredit (hingga 75 menit telepon atau 1.500 balasan chat), 1 nomor WhatsApp, <strong className="text-foreground">AI Voice + AI Inbox</strong>, 5 dokumen/URL knowledge base, 2 panggilan serentak. Tidak berlaku kode <em>FOUNDING</em>.</li>
          <li><strong className="text-foreground">Pro Rp999.000/bulan (Rp9.990.000/tahun):</strong> 5.500 kredit (hingga 275 menit atau 5.500 balasan chat), hingga 2 channel, VoiceNow Booking, 20 dokumen/URL, Analisis &amp; Data Collection, 3 panggilan serentak.</li>
          <li><strong className="text-foreground">Bisnis Rp2.999.000/bulan (Rp29.990.000/tahun):</strong> 20.000 kredit (hingga 1.000 menit atau 20.000 balasan chat), hingga 5 channel, Booking + multi-cabang, Instant Voice Cloning, Webhook/API/CRM, 5 panggilan serentak.</li>
          <li><strong className="text-foreground">Top-up</strong> (berlaku 90 hari, tanpa FOUNDING): Rp150.000 → 800 kredit · Rp500.000 → 3.000 kredit · Rp1.000.000 → 6.500 kredit.</li>
          <li><strong className="text-foreground">FOUNDING −50%</strong> hanya untuk Pro dan Bisnis, 10 bisnis pertama, hanya pembayaran pertama, dan tidak digabung dengan promo tahunan (non-stacking): Pro Rp499.500 (bulan pertama) / Rp5.994.000 (tahun pertama), Bisnis Rp1.499.500 / Rp17.994.000.</li>
          <li>Kredit habis (0): AI berhenti otomatis (<em>ai_paused_quota</em>) dan telepon masuk tidak dijawab AI; pesan chat tetap tersimpan di Inbox untuk dibalas staf. Peringatan dikirim pada 80% dan 100% pemakaian.</li>
          <li><strong className="text-foreground">Starter kini mencakup AI Inbox.</strong> Voice Now tidak menyimpan rekaman audio panggilan maupun transkrip lengkap; hal ini ditegakkan melalui API ElevenLabs (<em>record_voice: false</em>, <em>delete_audio: true</em>, <em>delete_transcript_and_pii: true</em>).</li>
        </ul>
        <p className="mt-2 text-xs text-muted-foreground">
          Invoice dan periode D-15 yang sudah terbit tetap memakai harga, kuota, dan hak yang tercatat saat diterbitkan
          (snapshot BILL-FIX). Rincian katalog: halaman Harga dan Kebijakan Komersial.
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

      <Section id="paket" title="2. Paket & kuota bulanan">
        <p>
          Voice Now tersedia dalam tiga paket berlangganan (Starter, Pro, dan Bisnis) yang dapat dibayar bulanan
          atau tahunan, serta paket Enterprise dengan penawaran khusus. Kuota menit berlaku per siklus 30 hari:
        </p>
        <div className="overflow-x-auto rounded-xl border border-border/60 mt-3">
          <table className="w-full min-w-[640px] border-collapse text-sm">
            <thead>
              <tr className="border-b border-border/60 bg-secondary/40 text-left">
                <th className="px-4 py-2.5 font-semibold">Paket</th>
                <th className="px-4 py-2.5 font-semibold">Harga / bulan</th>
                <th className="px-4 py-2.5 font-semibold">Harga / tahun</th>
                <th className="px-4 py-2.5 font-semibold">Kredit per siklus 30 hari</th>
                <th className="px-4 py-2.5 font-semibold">Channel</th>
              </tr>
            </thead>
            <tbody className="text-muted-foreground">
              <tr className="border-b border-border/40">
                <td className="px-4 py-2.5 font-medium text-foreground">Starter</td>
                <td className="px-4 py-2.5">Rp 399.000</td>
                <td className="px-4 py-2.5">Rp 3.990.000</td>
                <td className="px-4 py-2.5">1.500 kredit</td>
                <td className="px-4 py-2.5">1 nomor WhatsApp · 1 akun pemilik</td>
              </tr>
              <tr className="border-b border-border/40">
                <td className="px-4 py-2.5 font-medium text-foreground">Pro</td>
                <td className="px-4 py-2.5">Rp 999.000</td>
                <td className="px-4 py-2.5">Rp 9.990.000</td>
                <td className="px-4 py-2.5">5.500 kredit</td>
                <td className="px-4 py-2.5">Hingga 2 channel · 1 akun pemilik</td>
              </tr>
              <tr className="border-b border-border/40">
                <td className="px-4 py-2.5 font-medium text-foreground">Bisnis</td>
                <td className="px-4 py-2.5">Rp 2.999.000</td>
                <td className="px-4 py-2.5">Rp 29.990.000</td>
                <td className="px-4 py-2.5">20.000 kredit</td>
                <td className="px-4 py-2.5">Hingga 5 channel · 1 akun pemilik</td>
              </tr>
              <tr>
                <td className="px-4 py-2.5 font-medium text-foreground">Enterprise</td>
                <td className="px-4 py-2.5">Hubungi tim</td>
                <td className="px-4 py-2.5">Hubungi tim</td>
                <td className="px-4 py-2.5">Sesuai kebutuhan</td>
                <td className="px-4 py-2.5">Disepakati · dukungan prioritas; konektor belum tersedia</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p className="text-xs">
          <strong className="text-foreground">AI Inbox</strong> (balasan AI untuk chat WhatsApp 1:1 yang masuk ke
          nomor bisnis) termasuk seluruh langganan berbayar — <strong className="text-foreground">termasuk Starter</strong> — dan juga aktif selama trial. AI Inbox aktif
          setelah pemilik menyetujui pemberitahuan AI Inbox dan menautkan akun WhatsApp bisnisnya; AI hanya membalas
          percakapan yang dimulai pelanggan dan tidak membalas grup, status, saluran, atau siaran. Pemilik dapat
          menjeda agen atau menandai percakapan agar tidak dibalas AI, lampiran dan pesan suara dialihkan ke staf,
          dan Kami dapat menghentikan AI Inbox untuk satu bisnis demi keamanan akun. Channel tambahan (Messenger,
          Instagram DM, TikTok) dan konektor CRM/PMS berstatus &ldquo;segera hadir&rdquo; dan belum termasuk layanan saat ini. Paket tahunan dibayar di muka sebesar harga 10 bulan dan
          berlaku 365 hari dalam 12 siklus kuota: siklus 1–11 masing-masing 30 hari, siklus ke-12 35 hari; kuota
          tiap siklus tidak digulirkan ke siklus berikutnya. Kode diskon dan promo (misalnya Founding Partner)
          berlaku untuk sejumlah pembayaran langganan pertama yang tercantum pada kodenya (misalnya satu
          pembayaran: satu bulan untuk paket bulanan, satu tahun untuk paket tahunan), tidak dapat digabung dengan kode lain, dan tidak berlaku untuk top-up. Invoice yang sudah
          diterbitkan dan periode aktif mempertahankan harga serta kuota yang tercatat; invoice baru,
          termasuk perpanjangan, memakai katalog saat diterbitkan. Harga, kuota, dan cakupan Enterprise disepakati bersama tim — hubungi Kami lewat{' '}
          <a href={salesUrl} target="_blank" rel="noopener noreferrer" className="underline">WhatsApp</a>. Fitur yang
          ditandai &ldquo;Segera hadir&rdquo; di halaman harga (misalnya WhatsApp Calling API resmi) belum termasuk
          layanan saat ini dan tidak dijanjikan tanggal rilisnya.
        </p>
        <p className="text-xs">
          Harga tercantum belum termasuk biaya gateway pembayaran bila ada. Kuota bulanan yang tidak terpakai tidak
          digulirkan ke siklus berikutnya. Paket dapat dinaikkan atau diturunkan dengan membayar paket baru: periode
          baru dimulai saat pembayaran diterima, dan sisa periode sebelumnya tidak diprorata atau digulirkan.
          Selama periode yang sedang berjalan masih lebih dari 31 hari (paket tahunan), perubahan paket dilakukan
          bersama tim.
        </p>
      </Section>

      <Section id="trial" title="3. Trial 7 hari - 300 kredit, AI Voice + AI Inbox, tanpa kartu kredit">
        <p>
          Setiap akun baru mendapatkan <strong className="text-foreground">trial 7 hari kalender</strong> terhitung sejak{' '}
          <strong className="text-foreground">nomor WhatsApp berhasil tersambung</strong>. Selama trial, Pelanggan menikmati <strong className="text-foreground">AI Voice + AI Inbox</strong> (tanpa watermark)
          dengan <strong className="text-foreground">300 kredit</strong> — setara hingga 15 menit telepon atau 300 balasan chat AI, bebas campur — dan <strong className="text-foreground">1× per nomor WhatsApp</strong>. Tidak ada kartu kredit yang diminta di depan.
        </p>
        <ul className="list-disc pl-5 space-y-1">
          <li>Trial memakai metering yang sama dengan paket berbayar. Pemakaian dapat dipantau di dashboard.</li>
          <li>Watermark suara tidak aktif selama trial.</li>
          <li>Satu entitas bisnis berhak atas satu trial. Kami dapat menolak trial ganda yang terindikasi penyalahgunaan.</li>
        </ul>
        <p>
          <strong className="text-foreground">Akhir trial:</strong> setelah 7 hari berjalan, trial berakhir dan Pelanggan
          mendapat <strong className="text-foreground">masa tenggang 3 hari</strong> — agen tetap menjawab panggilan dalam
          sisa kuota trial.{' '}
          <strong className="text-foreground">Kami tidak menerbitkan tagihan otomatis</strong>: Pelanggan sendiri yang
          memilih paket, kapan pun, dari halaman Tagihan di dashboard. Bila sampai akhir tenggang belum ada paket yang
          dipilih dan dibayar, agen dihentikan dan salinan data di server layanan dijadwalkan untuk dihapus. Data Pelanggan (pengaturan
          bisnis, persona agen, basis pengetahuan, catatan panggilan, pesanan, dan tiket) disimpan selama{' '}
          <strong className="text-foreground">30 hari</strong> sejak
          penghentian, sehingga masih dapat dipulihkan bila Pelanggan memutuskan berlangganan dalam periode tersebut.
          Permintaan penghapusan yang terverifikasi diselesaikan paling lambat 30 hari; catatan tagihan dan bukti persetujuan dikecualikan dari penghapusan umum.
          Lewat dari 30 hari, salinan tersebut dihapus. Data lain, salinannya, dan cara meminta
          penghapusan akun mengikuti <Link href="/privacy#pasal-6" className="underline">Kebijakan Privasi Pasal 6</Link>.
        </p>
      </Section>

      <Section id="topup" title="4. Top-up - berlaku 90 hari">
        <p>
          Bila kuota bulanan habis sebelum siklus berakhir, Pelanggan dapat membeli top-up. Kredit top-up{' '}
          <strong className="text-foreground">berlaku 90 hari sejak pembelian</strong> dan tidak hangus bersamaan dengan
          reset kuota bulanan. Top-up yang tidak terpakai setelah 90 hari akan kedaluwarsa.
        </p>
        <div className="rounded-lg border border-border/60 bg-secondary/30 px-4 py-3 text-sm">
          <p className="font-medium text-foreground">Pilihan top-up saat ini</p>
          <p className="mt-1">Rp 150.000 → 800 kredit (40 menit telepon) · Rp 500.000 → 3.000 kredit (150 menit) · Rp 1.000.000 → 6.500 kredit (325 menit)</p>
          <p className="mt-1 text-xs text-muted-foreground">Kredit top-up tidak dapat digabung dengan kode FOUNDING.</p>
        </div>
        <p className="text-xs">
          Kuota bulanan dipakai terlebih dahulu sebelum kredit top-up. Sistem akan memberi notifikasi saat pemakaian
          mendekati batas kuota.
        </p>
      </Section>

      <Section id="pembayaran" title="5. Pembayaran - via DOKU">
        <p>
          Seluruh pembayaran diproses melalui <strong className="text-foreground">DOKU</strong> sebagai payment gateway.
          Metode yang tersedia meliputi QRIS, virtual account bank, dan e-wallet sesuai ketersediaan yang
          ditampilkan di halaman checkout. Harga yang dibayarkan adalah harga paket atau top-up ditambah biaya
          gateway bila ada, yang akan dirinci sebelum konfirmasi.
        </p>
        <ul className="list-disc pl-5 space-y-1">
          <li>Pembayaran bersifat prabayar. Akses paket aktif setelah pembayaran terkonfirmasi.</li>
          <li>Invoice dan status pembayaran dapat dilihat di dashboard.</li>
          <li>Untuk kebutuhan faktur atau rekonsiliasi, hubungi <a href="mailto:support@voicenow.id" className="underline">support@voicenow.id</a>.</li>
        </ul>
        <div className="mt-4 rounded-xl border border-border/60 bg-card/60 p-4">
          <p className="text-sm font-semibold text-foreground">Pembayaran, pembatalan &amp; pengembalian dana</p>
          <ul className="list-disc pl-5 mt-2 space-y-1 text-sm">
            <li>
              <strong className="text-foreground">Pembayaran ganda</strong> — bila Anda tertagih lebih dari satu kali
              untuk paket atau top-up yang sama pada satu akun, kelebihan tagihan{' '}
              <strong className="text-foreground">dikembalikan</strong> sesuai{' '}
              <Link href="/refund" className="underline">Kebijakan Pengembalian Dana</Link>.
            </li>
            <li>
              <strong className="text-foreground">Pembatalan</strong> — langganan dapat dihentikan kapan saja; akses
              paket tetap aktif sampai akhir periode yang sudah dibayar (Pasal 7), dan pengembalian dana untuk sisa
              periode dapat diajukan untuk ditinjau sesuai{' '}
              <Link href="/refund" className="underline">Kebijakan Pengembalian Dana</Link>.
            </li>
            <li>
              <strong className="text-foreground">Pengembalian dana</strong> — kondisi yang dapat dikembalikan, batas
              waktu pengajuan, dan jangka waktu proses seluruhnya mengikuti{' '}
              <Link href="/refund" className="underline">Kebijakan Pengembalian Dana</Link>, yang merupakan bagian dari
              ketentuan ini.
            </li>
          </ul>
        </div>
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
            Top-up credit is valid for 90 days. Payments are processed via DOKU. Duplicate charges for the same plan or top-up
            are refunded. Cancelling keeps access through the paid period. Refunds for the remaining period follow the{' '}
            <Link href="/refund" className="underline">Refund Policy</Link>, which forms part of these Terms.
          </p>
          <p>
            Starter costs Rp399,000 per month for 1,500 credits, Pro Rp999,000 for 5,500 credits, and Business Rp2,999,000
            for 20,000 credits. One call minute is 20 credits and one AI chat reply is 1 credit, mixed freely. Each includes
            AI Voice + AI Inbox and one owner account. Annual plans are prepaid at the price of 10 months:
            Rp3,990,000, Rp9,990,000, and Rp29,990,000 respectively for 365 days in 12 quota cycles: 11 cycles of 30 days
            and cycle 12 of 35 days.
            Unused minutes do not roll over. Changing plans begins a new period when payment is received, with no proration
            or carryover. If more than 31 days remain, contact the team to change plans. Enterprise quota, numbers, and support
            are arranged with the team. Discount codes apply to the initial payments stated on the code, cannot be combined,
            and do not apply to top-ups. Existing invoices and active periods keep their recorded price and quota. New
            invoices, including renewals, use the catalogue in effect when issued.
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

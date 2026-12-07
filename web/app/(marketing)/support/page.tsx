import type { Metadata } from 'next';
import { pageMeta } from '@/lib/seo';
import { LegalHeader } from '@/components/marketing/legal-header';
import Link from 'next/link';
import { DemoStartButton } from '@/components/marketing/demo-start-button';
import { PrelaunchLegalNotice } from '@/components/marketing/prelaunch-legal-notice';
import { Fold } from '@/components/marketing/fold';
import { LEGAL_ENTITY } from '@/lib/legal-entity';

export const metadata: Metadata = pageMeta({
  title: 'Help Center · Voice Now',
  description: 'Voice Now help center: answers, guides, billing help, and how to reach our team.',
  path: '/support',
});

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="mt-10">
      <h2 className="text-lg font-semibold tracking-tight mb-3">{title}</h2>
      <div className="space-y-2">{children}</div>
    </section>
  );
}

const WA = `https://wa.me/${LEGAL_ENTITY.phone.replace(/\D/g, '')}`;

// LANDING-V3-T6 (D-20): layar pertama = kontak + daftar judul. Isi panduan dan FAQ tidak
// dipangkas (harga, kuota, retensi, refund dijaga tes nonpay-marketing-copy), hanya dilipat
// dengan <details> native sehingga tetap ada di HTML tanpa JS.
export default function SupportPage() {
  return (
    <div className="max-w-3xl mx-auto px-4 py-10 md:py-16">
      <LegalHeader />
      <PrelaunchLegalNotice />
      <h1 className="text-3xl md:text-[32px] font-bold tracking-tight">Bantuan</h1>
      <p className="mt-4 text-base leading-relaxed text-muted-foreground">Hubungi kami, atau buka panduan di bawah.</p>

      <Section title="Hubungi kami">
        <ul className="rounded-xl border border-border/60 bg-card p-4 md:p-5 space-y-2 text-sm text-muted-foreground">
          <li>
            <span className="font-medium text-foreground">WhatsApp:</span>{' '}
            <a href={WA} target="_blank" rel="noopener noreferrer" className="underline">{LEGAL_ENTITY.phone}</a>
          </li>
          <li>
            <span className="font-medium text-foreground">Email dukungan:</span>{' '}
            <a href={'mailto:' + LEGAL_ENTITY.email} className="underline">{LEGAL_ENTITY.email}</a>
          </li>
          <li>
            <span className="font-medium text-foreground">Email privasi &amp; data:</span>{' '}
            <a href={'mailto:' + LEGAL_ENTITY.privacyEmail} className="underline">{LEGAL_ENTITY.privacyEmail}</a>
          </li>
          <li>
            <span className="font-medium text-foreground">Jam layanan:</span> Senin hingga Jumat, 09.00 hingga 17.00 WITA. Di luar jam itu,
            dibalas pada hari kerja berikutnya.
          </li>
        </ul>
      </Section>

      <Section title="Panduan">
        <Fold title="Hubungkan nomor WhatsApp bisnis">
          <p>
            Buka Meta Embedded Signup dari dashboard, masuk di jendela Meta, lalu pilih akun WhatsApp dan nomor bisnis.
            Tinjau izin dan selesaikan langkah verifikasi yang diminta Meta. Periksa status koneksi di dashboard.
            Ketersediaan panggilan dan pesan mengikuti kelayakan nomor di Meta dan paket Voice Now Anda.
          </p>
        </Fold>

        <Fold title="Masalah pembayaran & refund">
          <p>
            Seluruh pembayaran Voice Now diproses melalui DOKU. Bila Anda tertagih dua kali untuk paket atau top-up yang
            sama, atau layanan tidak dapat diaktifkan setelah pembayaran terkonfirmasi, kirim bukti ke{' '}
            <a href="mailto:support@voicenow.id" className="underline">support@voicenow.id</a> beserta ID transaksi yang
            tercantum di halaman <Link href="/billing" className="underline">Tagihan</Link>.
          </p>
          <p>
            Permintaan pengembalian dana mengikuti{' '}
            <Link href="/refund" className="underline">Kebijakan Pengembalian Dana</Link>: diajukan paling lambat 30
            hari sejak transaksi dan diproses kembali ke metode pembayaran asli melalui DOKU. Ketentuan pembayaran dan
            penghentian langganan ada di <Link href="/terms" className="underline">Syarat &amp; Ketentuan</Link> §5 dan §7.
          </p>
        </Fold>

        <Fold title="Cara berlangganan">
          <p>
            Tidak ada pemilihan paket saat pendaftaran. Trial 7 hari dimulai saat nomor WhatsApp berhasil tersambung,
            dengan 300 kredit (hingga 15 menit telepon atau 300 balasan chat AI) dan AI Voice + AI Inbox.
          </p>
          <ol className="list-decimal pl-5 space-y-2">
            <li>
              Buka dashboard {' → '} <Link href="/billing" className="underline">Tagihan</Link> untuk melihat sisa kredit dan pemakaian trial.
            </li>
            <li>
              Pilih paket: Starter Rp399.000 untuk 1.500 kredit, Pro Rp999.000 untuk 5.500 kredit, atau Bisnis Rp2.999.000
              untuk 20.000 kredit per siklus 30 hari; bayar tahunan cukup 10 bulan. Kode diskon dimasukkan di ringkasan pembayaran.
              Butuh kuota atau cakupan nomor khusus? Konektor belum tersedia. Tanyakan paket Enterprise lewat{' '}
              <a href={WA} target="_blank" rel="noopener noreferrer" className="underline">WhatsApp</a>.
            </li>
            <li>Bayar lewat DOKU. Begitu pembayaran terkonfirmasi, kuota paket berlaku.</li>
          </ol>
          <p className="text-xs">Kami tidak menerbitkan tagihan otomatis di akhir trial. Anda sendiri yang memilih paket, kapan pun.</p>
        </Fold>

        <Fold title="Cara berhenti">
          <ol className="list-decimal pl-5 space-y-2">
            <li>
              Untuk menghentikan akses Voice Now ke nomor WhatsApp bisnis, cabut izin integrasi di pengaturan bisnis Meta.
              Untuk menyambung kembali, jalankan Meta Embedded Signup saat opsi tersedia untuk akun Anda.
            </li>
            <li>
              Tidak memperpanjang paket: tidak ada autodebit atau perpanjangan otomatis. Akses aktif sampai akhir periode
              yang sudah dibayar; setelah masa tenggang 3 hari, layanan dihentikan bila paket berikutnya belum dibayar.
              Untuk pembatalan lebih awal, hubungi tim dukungan.
            </li>
          </ol>
          <p className="text-xs">
            Akun trial tidak menerima tagihan otomatis. Setelah hari ke-7 agen tetap menjawab dalam sisa kuota trial selama
            masa tenggang 3 hari; bila sampai hari ke-10 belum ada paket yang dipilih dan dibayar, layanan dihentikan dan
            salinan di server layanan disimpan 30 hari untuk pemulihan atas permintaan sebelum dihapus; data lain dan salinannya
            mengikuti Kebijakan Privasi (lihat <Link href="/terms#trial" className="underline">Syarat &amp; Ketentuan §3</Link>).
          </p>
        </Fold>

        <Fold title="Ekspor & hapus data">
          <ul className="list-disc pl-5 space-y-2">
            <li>
              Ekspor riwayat panggilan sebagai CSV dari dashboard. Voice Now tidak menyimpan rekaman suara atau transkrip,
              jadi tidak ada berkas itu untuk diunduh.
            </li>
            <li>
              Untuk ekspor lengkap atau hapus akun, kirim email ke{' '}
              <a href="mailto:privacy@voicenow.id" className="underline">privacy@voicenow.id</a>, misalnya dengan subjek
              <em> Permintaan Hapus Akun</em>. Kami verifikasi identitas Anda dulu.
            </li>
          </ul>
          <p className="text-xs">
            Tiket dan metadata panggilan disimpan selama akun aktif, lalu dihapus paling lambat 30 hari setelah permintaan penghapusan terverifikasi.
            Salinan di server layanan yang berhenti disimpan 30 hari untuk pemulihan atas permintaan. Snapshot disimpan 30 hari sejak dibuat;
            catatan penghapusan minimal 37 hari dan lebih lama bila cadangan atau pemutaran ulang masih membutuhkannya; log teknis 14 hari.
            Catatan tagihan dan bukti persetujuan dikecualikan dari penghapusan umum.
            Kredit top-up berlaku 90 hari sejak pembelian. Rincian lengkap di{' '}
            <Link href="/privacy#pasal-6" className="underline">Kebijakan Privasi Pasal 6</Link>.
          </p>
        </Fold>

        <Fold title="Lapor panggilan tak terjawab atau kuota habis">
          <ul className="list-disc pl-5 space-y-2">
            <li>
              Panggilan tak terjawab: sertakan nomor WhatsApp bisnis, tanggal, jam dan zona waktu panggilan, nomor penelepon
              bila ada, dan status koneksi yang ditampilkan dashboard. Laporan <em>panggilan tidak terjawab</em> di dashboard
              tersedia di paket Starter, Pro, Bisnis, dan Enterprise.
            </li>
            <li>
              Kuota habis: cek sisa kredit di <Link href="/billing" className="underline">Tagihan</Link>. Saat kredit habis (0),
              AI berhenti otomatis dan panggilan masuk tidak diangkat AI; pesan chat yang masuk tetap tersimpan di Inbox untuk
              dibalas staf tanpa biaya AI hingga Anda top-up, naik paket, atau siklus berikutnya dimulai.
            </li>
            <li>
              Kirim ke <a href="mailto:support@voicenow.id" className="underline">support@voicenow.id</a> dengan subjek
              <em> Laporan panggilan / kuota: [nama bisnis]</em>.
            </li>
          </ul>
          <p className="text-xs">
            Aturan kuota dan top-up ada di <Link href="/terms#paket" className="underline">Syarat &amp; Ketentuan §2 &amp; §4</Link>.
          </p>
        </Fold>
      </Section>

      <Section title="Menghubungkan WhatsApp: dua cara">
        <p>
          Voice Now bisa menghubungkan nomor WhatsApp dengan dua cara. Nomor khusus API tidak bisa dibuka di aplikasi
          WhatsApp di HP; coexistence tetap memakai aplikasi WhatsApp Business di HP, tetapi panggilan telepon AI tidak
          aktif untuk nomor itu. Bandingkan keduanya di{' '}
          <Link href="/guide/menghubungkan-whatsapp" className="underline">panduan menghubungkan WhatsApp</Link>, atau
          baca <Link href="/help" className="underline">FAQ di halaman Bantuan</Link>.
        </p>
      </Section>

      <Section title="Pertanyaan ringkas">
        <Fold title="Trial berakhir, apa yang terjadi?">
          <p>
            Trial 7 hari berisi AI Voice + AI Inbox dengan 300 kredit, tanpa kartu kredit, dan mulai
            dihitung sejak nomor WhatsApp Anda tersambung. Tidak ada tagihan otomatis di hari ke-7: agen tetap menjawab dalam
            sisa kredit trial selama masa tenggang 3 hari, dan Anda sendiri yang memilih paket di halaman{' '}
            <Link href="/billing" className="underline">Tagihan</Link>:
            Starter Rp399.000/1.500 kredit, Pro Rp999.000/5.500 kredit, atau Bisnis Rp2.999.000/20.000 kredit per siklus 30 hari.
            Bila sampai hari ke-10 belum ada paket yang dibayar,
            layanan dihentikan dan salinan di server layanan disimpan 30 hari untuk pemulihan atas permintaan sebelum dihapus.
          </p>
        </Fold>
        <Fold title="Kuota habis di tengah bulan, ada tagihan kejutan?">
          <p>
            Tidak. Saat kredit habis, AI berhenti otomatis dan chat yang masuk tetap tersimpan di Inbox untuk dibalas staf
            tanpa biaya AI sampai Anda top-up, mengaktifkan paket baru, atau siklus berikutnya dimulai. Kami tidak menagih
            kelebihan tanpa persetujuan Anda. Top-up berlaku 90 hari (atau selama langganan aktif): 800 kredit Rp 150.000,
            3.000 kredit Rp 500.000, 6.500 kredit Rp 1.000.000.
          </p>
        </Fold>
        <Fold title="Bisakah ganti nomor WhatsApp?">
          <p>
            Hubungi dukungan untuk mengganti nomor. Bila nomor pengganti memenuhi syarat dan Meta mengizinkan
            pergantian, cabut akses nomor lama lalu hubungkan nomor pengganti melalui Meta Embedded Signup.
            Info bisnis, persona, catatan panggilan, dan tiket Voice Now tetap ada di akun Anda.
          </p>
        </Fold>
        <Fold title="Bagaimana bila nomor ditinjau WhatsApp?">
          <p>
            Kami membantu meninjau status akun di WhatsApp Manager dan menentukan langkah pemulihan yang diizinkan
            Meta. Rinciannya ada di{' '}
            <Link href="/security" className="underline">Keamanan</Link> dan{' '}
            <Link href="/terms#status" className="underline">Syarat &amp; Ketentuan §6</Link>.
          </p>
        </Fold>
        <Fold title="Apa yang menentukan ketersediaan panggilan dan pesan?">
          <p>
            WhatsApp Business Platform menyediakan fitur sesuai kelayakan nomor, opsi koneksi, dan izin di Meta.
            Fitur yang bisa Anda gunakan juga mengikuti paket Voice Now. Lihat{' '}
            <Link href="/security" className="underline">Keamanan</Link> untuk rincian akses dan kontrol.
          </p>
        </Fold>
      </Section>

      <div className="mt-10 flex flex-wrap gap-2">
        <Link href="/terms" className="inline-flex min-h-11 items-center rounded-lg border border-border bg-card px-4 text-sm font-medium hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">Syarat &amp; Ketentuan</Link>
        <Link href="/privacy" className="inline-flex min-h-11 items-center rounded-lg border border-border bg-card px-4 text-sm font-medium hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">Kebijakan Privasi</Link>
        <Link href="/security" className="inline-flex min-h-11 items-center rounded-lg border border-border bg-card px-4 text-sm font-medium hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">Keamanan</Link>
      </div>

      <p className="mt-6 text-xs leading-relaxed text-muted-foreground">
        Bila ringkasan ini berbeda dengan dokumen hukum, <Link href="/terms" className="underline">Syarat &amp; Ketentuan</Link>{' '}
        dan <Link href="/privacy" className="underline">Kebijakan Privasi</Link> yang berlaku.
      </p>
      <p className="mt-2 text-xs leading-relaxed text-muted-foreground">{LEGAL_ENTITY.name} · {LEGAL_ENTITY.address}</p>

      {/* LANDING-V3-T3: pengunjung yang ragu tidak berhenti di dokumen: dengar sendiri atau coba. */}
      <section id="cta" className="mt-12 rounded-2xl border border-border p-6 md:p-8">
        <h2 className="text-xl font-semibold tracking-tight text-foreground">Masih ragu? Dengar sendiri.</h2>
        <div className="mt-5 flex flex-wrap items-center gap-4">
          <DemoStartButton />
          <Link href="/signup?plan=trial" className="inline-flex min-h-11 items-center rounded-md font-semibold text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">Coba gratis 7 hari</Link>
        </div>
      </section>

      <div className="mt-12">
        <Fold title="English summary" lang="en">
          <p>
            Contact <a href={'mailto:' + LEGAL_ENTITY.email} className="underline">{LEGAL_ENTITY.email}</a> for service and billing help,
            or <a href={'mailto:' + LEGAL_ENTITY.privacyEmail} className="underline">{LEGAL_ENTITY.privacyEmail}</a> for verified export or deletion requests.
            WhatsApp <a href={WA} target="_blank" rel="noopener noreferrer" className="underline">{LEGAL_ENTITY.phone}</a>.
            Service hours: Monday–Friday, 09:00–17:00 WITA; messages outside those hours are handled on the next business day.
            Voice Now is operated by {LEGAL_ENTITY.name} at {LEGAL_ENTITY.address}.
          </p>
          <p>
            Open Meta Embedded Signup from the dashboard, choose your WhatsApp account and business number, and review
            the permissions you grant. Messaging and calling through the WhatsApp Business Platform depend on number
            eligibility, your Meta permissions, and your plan. To disconnect, revoke access in your Meta business settings.
            Contact support to connect an eligible replacement number while keeping your Voice Now settings and records.
          </p>
          <p>
            The 7-day trial starts when your WhatsApp number connects: 300 credits, AI Voice + AI Inbox, no card and no automatic invoice.
            The agent continues within the remaining trial credits for a 3-day grace period. Without a paid plan, service then stops.
            Choose in <Link href="/billing" className="underline">Billing</Link>: Starter Rp399,000 for 1,500 credits,
            Pro Rp999,000 for 5,500 credits, or Business Rp2,999,000 for 20,000 credits per 30-day cycle.
            Yearly billing costs 10 months for 365 days in 12 quota cycles; contact our team for Enterprise.
            Connectors and multiple users are not available today.
          </p>
          <p>
            When credits reach zero, the AI pauses automatically and incoming chat messages stay in the Inbox for your staff
            to reply at no AI cost until you top up, activate a new plan, or the next cycle starts. Top-ups last 90 days
            (or while your subscription is active): 800 credits Rp 150,000; 3,000 credits Rp 500,000; 6,500 credits Rp 1,000,000.
            We do not charge overage without your agreement. There is no automatic debit or renewal. Paid access lasts to the
            end of the paid period; service stops after a 3-day grace period without the next payment. Contact support for early cancellation.
          </p>
          <p>
            Voice Now does not store call audio or conversation transcripts. Tickets and call metadata are retained while your
            account is active and deleted within 30 days after a verified deletion request. Stopped service-server copies
            are kept for 30 days for restoration on request, then deleted. Snapshots: 30 days from creation.
            Deletion records: at least 37 days, and longer when backups or replay still need them. Technical logs: 14 days.
            Billing records and consent proofs are excluded from general deletion. You can export call history as CSV.
            See <Link href="/privacy#pasal-6" className="underline">Privacy Policy Article 6</Link> for all retention categories.
          </p>
          <p>
            Report missed calls with your business number, call date, time and time zone, caller number if available, and connection status.
            Missed-call reports are included in Starter, Pro, Business and Enterprise.
            For duplicate charges or activation failures, email your account email, transaction ID and payment evidence.
            Refund requests must be submitted within 30 days of the transaction and follow the{' '}
            <Link href="/refund" className="underline">Refund Policy</Link>; refunds are not automatic for every cancellation.
            The <Link href="/terms" className="underline">Terms</Link> and{' '}
            <Link href="/privacy" className="underline">Privacy Policy</Link> govern if this operational summary differs.
          </p>
        </Fold>
      </div>
    </div>
  );
}

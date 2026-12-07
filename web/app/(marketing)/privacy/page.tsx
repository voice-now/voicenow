import type { Metadata } from 'next';
import { pageMeta } from '@/lib/seo';
import { LegalHeader } from '@/components/marketing/legal-header';
import { PolicyEffectiveLine, PolicyStatusBadge } from '@/components/marketing/policy-status';
import Link from 'next/link';
import { LEGAL_ENTITY } from '@/lib/legal-entity';

export const metadata: Metadata = pageMeta({
  title: 'Privacy Policy · Voice Now',
  description: `How ${LEGAL_ENTITY.name}, the operator of Voice Now, handles customer data.`,
  path: '/privacy',
});

// Status dan tanggal berlaku mengikuti GET /api/policy untuk versi ini.
const DRAFTED_DATE = '24 November 2026';
const DRAFTED_DATE_EN = '24 November 2026';
const VERSION = 'v1.7';
const PREVIOUS_VERSION = 'v1.6 (11 November 2026)';

export default function PrivacyPage() {
  return (
    <div className="max-w-3xl mx-auto px-4 py-16">
        <LegalHeader />
      <p className="text-sm font-medium tracking-widest text-muted-foreground uppercase">Kebijakan Privasi</p>
      <h1 className="mt-2 text-3xl font-bold tracking-tight">Kebijakan Privasi</h1>
      <p className="mt-3 text-sm text-muted-foreground flex flex-wrap items-center gap-2">
        <PolicyStatusBadge doc="privacy" version={VERSION} drafted={DRAFTED_DATE} draftedEn={DRAFTED_DATE_EN} lang="id" />
        <span>Pengendali: {LEGAL_ENTITY.name}</span>
      </p>
      <p className="mt-6 leading-relaxed text-muted-foreground">
        Kebijakan ini menjelaskan data apa yang kami kumpulkan, untuk apa, atas dasar apa, berapa lama disimpan,
        bagaimana kami menjaganya, dan hak Anda menurut Undang-Undang No. 27 Tahun 2022 tentang Pelindungan Data
        Pribadi. Kami menuliskannya dengan bahasa yang tenang dan jelas, tanpa janji berlebihan.
      </p>

      {/* D-24 (28 November 2026): catatan pemrosesan pasca-pivot ke ElevenLabs ElevenAgents.
          Halaman versi lama (privacy/v1.x) sengaja tidak diubah karena merupakan arsip. */}
      <section
        aria-labelledby="d24-privacy-title"
        data-testid="privacy-d24-note"
        className="mt-8 rounded-xl border border-primary/30 bg-primary/5 px-4 py-4 text-sm leading-relaxed"
      >
        <h2 id="d24-privacy-title" className="text-base font-semibold text-foreground">
          Pembaruan D-24 — 28 November 2026
        </h2>
        <ul className="mt-2 list-disc space-y-1 pl-5 text-muted-foreground">
          <li>
            Pemrosesan suara dan chat kini dijalankan oleh <strong className="text-foreground">ElevenLabs ElevenAgents</strong>.
            Pada setiap agent tenant, privasi ditegakkan lewat API: <em>record_voice: false</em>, <em>delete_audio: true</em>,
            <em> delete_transcript_and_pii: true</em>. Voice Now tidak menyimpan rekaman audio panggilan maupun transkrip lengkap.
          </li>
          <li>
            Yang disimpan hanya metadata (nomor, waktu, durasi), metering kredit, tiket/booking, dan field
            <em> data_collection</em> yang disetujui untuk paket Anda (Pro ke atas). Rekaman dan transkrip tidak pernah
            ditampilkan di dashboard dan tidak dapat diunduh.
          </li>
          <li>
            <strong className="text-foreground">Starter kini mencakup AI Inbox</strong> (balasan chat AI), sehingga pemrosesan
            isi chat berlaku juga pada paket Starter sebatas menjawab pelanggan yang menghubungi bisnis Anda.
          </li>
          <li>
            Penautan nomor memakai <strong className="text-foreground">Meta Embedded Signup</strong> (WhatsApp Business
            Platform). Kredensial penautan disimpan terenkripsi di server kami dan tidak pernah ditampilkan di antarmuka.
          </li>
          <li>
            Kredit habis menghentikan AI (<em>ai_paused_quota</em>); pesan chat yang masuk tetap tersimpan di Inbox agar
            dapat dibalas staf. Riwayat dan retensi lain tidak berubah dari kebijakan di bawah ini.
          </li>
        </ul>
      </section>

      {/* Daftar isi */}
      <nav aria-label="Daftar isi" className="mt-8 rounded-lg border bg-muted/30 p-4">
        <p className="text-sm font-semibold">Daftar isi</p>
        <ol className="mt-2 list-decimal list-inside space-y-1 text-sm text-muted-foreground">
          <li><a href="#pasal-1" className="underline hover:text-foreground">Pengendali data</a></li>
          <li><a href="#pasal-2" className="underline hover:text-foreground">Data yang kami kumpulkan</a></li>
          <li><a href="#pasal-3" className="underline hover:text-foreground">Tujuan dan dasar hukum</a></li>
          <li><a href="#pasal-4" className="underline hover:text-foreground">Hak Anda sebagai subjek data</a></li>
          <li><a href="#pasal-5" className="underline hover:text-foreground">Cara mengajukan permintaan hak</a></li>
          <li><a href="#pasal-6" className="underline hover:text-foreground">Masa penyimpanan dan penghapusan</a></li>
          <li><a href="#pasal-7" className="underline hover:text-foreground">Keamanan</a></li>
          <li><a href="#pasal-8" className="underline hover:text-foreground">Pihak ketiga yang menerima data</a></li>
          <li><a href="#pasal-9" className="underline hover:text-foreground">Transparansi panggilan dan apa yang tersimpan</a></li>
          <li><a href="#pasal-10" className="underline hover:text-foreground">Kontak, pengaduan, dan perubahan kebijakan</a></li>
        </ol>
      </nav>

      {/* Pasal 1 */}
      <section id="pasal-1" className="mt-10 scroll-mt-20">
        <h2 className="text-xl font-semibold tracking-tight">Pasal 1 — Pengendali data</h2>
        <p className="mt-3 leading-relaxed text-muted-foreground">
          Penyelenggara layanan Voice Now, agen suara AI untuk WhatsApp bisnis, adalah{' '}
          <strong className="font-semibold text-foreground">{LEGAL_ENTITY.name}</strong>.
        </p>
        <p className="mt-3 leading-relaxed text-muted-foreground">
          Peran kami berbeda untuk dua jenis data. Untuk <strong className="font-semibold text-foreground">data akun dan data
          bisnis Anda</strong> sebagai pelanggan Voice Now, {LEGAL_ENTITY.name} adalah pengendali data. Untuk{' '}
          <strong className="font-semibold text-foreground">data penelepon dan pengirim pesan</strong> yang masuk ke nomor bisnis Anda,{' '}
          <strong className="font-semibold text-foreground">Anda</strong> yang menentukan tujuan dan cara pemrosesannya, sehingga
          Anda adalah pengendali data dan Voice Now bertindak sebagai pemroses yang menjalankan layanan atas instruksi Anda.
        </p>
        <div className="mt-4 rounded-lg border p-4 text-sm leading-relaxed">
          <p className="font-medium">Identitas pengendali</p>
          <ul className="mt-2 space-y-1 text-muted-foreground">
            <li>Nama badan hukum: {LEGAL_ENTITY.name}</li>
            <li>Alamat kantor: {LEGAL_ENTITY.address}</li>
            <li>Telepon bisnis: {LEGAL_ENTITY.phone}</li>
            <li>Email pengendali: <a href={`mailto:${LEGAL_ENTITY.email}`} className="underline">{LEGAL_ENTITY.email}</a></li>
            <li>Kontak pelindungan data: lihat <a href="#pasal-10" className="underline">Pasal 10</a></li>
            <li>Situs: <a href={LEGAL_ENTITY.website} className="underline">{LEGAL_ENTITY.website}</a></li>
          </ul>
        </div>
      </section>

      {/* Pasal 2 */}
      <section id="pasal-2" className="mt-10 scroll-mt-20">
        <h2 className="text-xl font-semibold tracking-tight">Pasal 2 — Data yang kami kumpulkan</h2>
        <p className="mt-3 leading-relaxed text-muted-foreground">
          Kami hanya mengumpulkan data yang dibutuhkan untuk menjalankan layanan agen suara. Semua kategori di bawah ini
          dikumpulkan langsung dari Anda, dari penggunaan layanan, atau dari panggilan yang masuk ke nomor bisnis Anda.
        </p>
        <div className="mt-4 space-y-4">
          <div className="rounded-lg border p-4">
            <h3 className="text-sm font-semibold">2.1 Data akun</h3>
            <p className="mt-1 text-sm leading-relaxed text-muted-foreground">
              Nama, alamat email, nomor WhatsApp bisnis yang Anda hubungkan, dan kredensial login. Data ini mengidentifikasi
              pemilik akun dan mengelola akses dashboard.
            </p>
            <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
              Saat Anda menghubungkan nomor melalui <strong>Meta Embedded Signup</strong>, Anda masuk dan meninjau izin
              di antarmuka Meta. Voice Now menerima pengenal akun dan nomor bisnis, informasi izin dan status koneksi,
              serta kode otorisasi yang ditukar dengan kredensial integrasi untuk mengakses
              WhatsApp Business Platform sesuai izin Anda.
            </p>
          </div>
          <div className="rounded-lg border p-4">
            <h3 className="text-sm font-semibold">2.2 Data bisnis</h3>
            <p className="mt-1 text-sm leading-relaxed text-muted-foreground">
              Informasi yang Anda isi di dashboard untuk mengajari agen: nama usaha, alamat usaha, jam operasional,
              daftar produk atau layanan, harga, kebijakan internal, serta teks knowledge base dan FAQ. Termasuk instruksi,
              persona, dan preferensi suara yang Anda atur. Data ini hanya dipakai untuk menjawab pelanggan Anda sendiri.
            </p>
          </div>
          <div className="rounded-lg border p-4">
            <h3 className="text-sm font-semibold">2.3 Data panggilan</h3>
            <p className="mt-1 text-sm leading-relaxed text-muted-foreground">
              Nomor atau nama penelepon yang tampil di WhatsApp, waktu mulai dan selesai panggilan, durasi, jumlah giliran
              bicara, metrik teknis per giliran (misalnya latensi dan alat yang dipanggil agen, tanpa isi percakapan), serta
              hasil panggilan (terjawab, tercatat sebagai reservasi, atau tidak terjawab). Bila penelepon menyebutkannya
              sendiri, detail itu tersimpan sebagai pesanan (nama, tanggal, jumlah orang) atau sebagai tiket dan keluhan
              beserta catatannya. Untuk panggilan pelanggan WhatsApp, Voice Now tidak merekam suara atau menyimpan transkrip percakapan —
              rinciannya di <a href="#pasal-9" className="underline">Pasal 9</a>.
            </p>
          </div>
          <div className="rounded-lg border p-4">
            <h3 className="text-sm font-semibold">2.4 Data teknis dan penggunaan</h3>
            <p className="mt-1 text-sm leading-relaxed text-muted-foreground">
              Log penggunaan layanan, status koneksi WhatsApp, kuota menit dan sisa pemakaian, alamat IP, jenis perangkat
              dan browser saat membuka dashboard, serta log error untuk menjaga keandalan layanan. Saat Anda membuka situs
              atau dashboard, kami juga mencatat statistik penggunaan: halaman yang dibuka, jenis perangkat dan browser,
              sumber kampanye, perkiraan negara atau wilayah, serta langkah seperti mencoba demo, mendaftar, mengaktifkan
              agen, dan membayar. Statistik ini memakai kode acak per tab browser tanpa cookie, ditautkan ke ID akun setelah
              Anda masuk, dan tidak memuat email, nomor telepon, isi percakapan, audio, atau data pembayaran; alamat IP
              tidak disimpan oleh penyedia statistik. Kami tidak mengumpulkan data lokasi presisi atau data biometrik.
            </p>
          </div>
          <div className="rounded-lg border p-4">
            <h3 className="text-sm font-semibold">2.5 Data chat WhatsApp</h3>
            <p className="mt-1 text-sm leading-relaxed text-muted-foreground">
              Bila Anda mengaktifkan kotak masuk chat, pesan yang diterima melalui WhatsApp Business Platform diproses
              untuk menampilkan dan menangani percakapan yang masuk. Data kotak masuk mencakup nama kontak atau pengirim,
              cuplikan pesan terakhir (paling banyak 500 karakter), kategori, dan status tindak lanjut.
            </p>
          </div>
          <div className="rounded-lg border p-4">
            <h3 className="text-sm font-semibold">2.6 Data pengunjung demo di situs</h3>
            <p className="mt-1 text-sm leading-relaxed text-muted-foreground">
              Saat Anda mencoba demo suara di situs Voice Now, kami mencatat waktu sesi, halaman asal, bahasa, jenis
              perangkat, jumlah giliran, serta alamat IP dan identitas browser dalam bentuk kode acak yang berganti setiap
              hari. Kode ini bukan data anonim sepenuhnya. Audio tidak direkam. Demo publik tidak menyimpan transkrip; kandidat uji internal terpisah dijelaskan di bawah.
            </p>
          </div>
        </div>
        <p className="mt-4 text-sm leading-relaxed text-muted-foreground">
          Kami tidak meminta data keuangan sensitif seperti nomor kartu kredit di dalam produk. Pembayaran dikelola oleh
          penyedia pembayaran pihak ketiga yang disebut di <a href="#pasal-8" className="underline">Pasal 8</a>.
        </p>
      </section>

      {/* Pasal 3 */}
      <section id="pasal-3" className="mt-10 scroll-mt-20">
        <h2 className="text-xl font-semibold tracking-tight">Pasal 3 — Tujuan dan dasar hukum</h2>
        <p className="mt-3 leading-relaxed text-muted-foreground">
          Setiap kategori data di atas dipakai untuk tujuan yang spesifik. Dasar hukumnya kami tulis dengan bahasa awam
          agar mudah dipahami.
        </p>
        <div className="mt-4 overflow-x-auto rounded-lg border">
          <table className="w-full text-left text-sm">
            <thead className="bg-muted/50 text-xs uppercase tracking-wider text-muted-foreground">
              <tr>
                <th className="px-4 py-3 font-medium">Kategori data</th>
                <th className="px-4 py-3 font-medium">Tujuan</th>
                <th className="px-4 py-3 font-medium">Dasar hukum</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              <tr>
                <td className="px-4 py-3 font-medium">Data akun</td>
                <td className="px-4 py-3 text-muted-foreground">Membuat dan mengamankan akun, menghubungkan dan mengelola izin nomor di WhatsApp Business Platform, mengirim notifikasi layanan, dan memulihkan akses.</td>
                <td className="px-4 py-3 text-muted-foreground">Pelaksanaan kontrak, persetujuan Anda saat mendaftar.</td>
              </tr>
              <tr>
                <td className="px-4 py-3 font-medium">Data bisnis</td>
                <td className="px-4 py-3 text-muted-foreground">Mengisi jawaban agen agar sesuai bisnis Anda, mencatat reservasi atau permintaan, dan memungkinkan Anda mengubah informasi kapan saja.</td>
                <td className="px-4 py-3 text-muted-foreground">Pelaksanaan kontrak, persetujuan Anda saat mengisi dashboard, kepentingan sah untuk menjalankan layanan yang Anda minta.</td>
              </tr>
              <tr>
                <td className="px-4 py-3 font-medium">Data panggilan dan chat</td>
                <td className="px-4 py-3 text-muted-foreground">Menjalankan panggilan, mencatat riwayat dan hasilnya sebagai pesanan atau tiket, menampilkan kotak masuk chat bila diaktifkan, meneruskan ke staf bila perlu, dan membuat laporan ringkas.</td>
                <td className="px-4 py-3 text-muted-foreground">Pelaksanaan kontrak, kepentingan sah untuk dokumentasi layanan. Pemberitahuan kepada penelepon adalah tanggung jawab Anda selaku pengendali — lihat <a href="#pasal-9" className="underline">Pasal 9</a>.</td>
              </tr>
              <tr>
                <td className="px-4 py-3 font-medium">Data teknis</td>
                <td className="px-4 py-3 text-muted-foreground">Menjaga layanan tetap berjalan, menghitung kuota, mencegah penyalahgunaan, memperbaiki error, serta mengukur kunjungan situs dan langkah pendaftaran hingga pembayaran untuk memperbaiki layanan.</td>
                <td className="px-4 py-3 text-muted-foreground">Pelaksanaan kontrak, kepentingan sah untuk keamanan, keandalan, dan peningkatan layanan.</td>
              </tr>
              <tr>
                <td className="px-4 py-3 font-medium">Data pengunjung demo</td>
                <td className="px-4 py-3 text-muted-foreground">Mengukur pemakaian demo di situs dan mencegah penyalahgunaan.</td>
                <td className="px-4 py-3 text-muted-foreground">Kepentingan sah untuk keamanan dan peningkatan layanan.</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p className="mt-3 text-sm leading-relaxed text-muted-foreground">
          Bila tujuan pemrosesan berubah dari yang tertulis di sini, kami akan meminta persetujuan Anda terlebih dahulu
          atau memberi pemberitahuan sesuai ketentuan UU PDP.
        </p>
      </section>

      {/* Pasal 4 */}
      <section id="pasal-4" className="mt-10 scroll-mt-20">
        <h2 className="text-xl font-semibold tracking-tight">Pasal 4 — Hak Anda sebagai subjek data</h2>
        <p className="mt-3 leading-relaxed text-muted-foreground">
          Sebagai subjek data, Anda memiliki hak yang dijamin UU PDP. Berikut hak Anda dan apa artinya dalam layanan Voice Now.
        </p>
        <ul className="mt-4 space-y-3 text-sm leading-relaxed">
          <li className="rounded-lg border p-4">
            <span className="font-semibold">Akses.</span>{' '}
            <span className="text-muted-foreground">Melihat data pribadi Anda yang kami simpan, termasuk data akun, data bisnis, dan catatan panggilan pada akun Anda.</span>
          </li>
          <li className="rounded-lg border p-4">
            <span className="font-semibold">Koreksi.</span>{' '}
            <span className="text-muted-foreground">Memperbaiki data yang tidak akurat atau tidak lengkap, misalnya informasi bisnis atau data akun.</span>
          </li>
          <li className="rounded-lg border p-4">
            <span className="font-semibold">Penghapusan.</span>{' '}
            <span className="text-muted-foreground">Meminta penghapusan data pribadi Anda ketika tidak lagi diperlukan atau ketika Anda menarik persetujuan, dengan batasan kewajiban hukum dan retensi di Pasal 6.</span>
          </li>
          <li className="rounded-lg border p-4">
            <span className="font-semibold">Menarik persetujuan.</span>{' '}
            <span className="text-muted-foreground">Menarik kembali persetujuan yang pernah Anda berikan, misalnya untuk informasi bisnis yang Anda titipkan ke agen. Penarikan tidak berlaku surut untuk pemrosesan yang sudah terjadi secara sah.</span>
          </li>
          <li className="rounded-lg border p-4">
            <span className="font-semibold">Portabilitas.</span>{' '}
            <span className="text-muted-foreground">Meminta salinan data Anda dalam format yang umum digunakan. Riwayat panggilan dapat Anda ekspor sendiri sebagai berkas CSV dari dashboard; untuk salinan data lainnya, ajukan lewat kanal di <a href="#pasal-5" className="underline">Pasal 5</a>.</span>
          </li>
          <li className="rounded-lg border p-4">
            <span className="font-semibold">Keberatan dan pembatasan.</span>{' '}
            <span className="text-muted-foreground">Mengajukan keberatan atas pemrosesan berdasarkan kepentingan sah, atau meminta pembatasan pemrosesan sementara selama permintaan Anda ditinjau.</span>
          </li>
        </ul>
        <p className="mt-4 text-sm leading-relaxed text-muted-foreground">
          Hak di atas juga berlaku bagi penelepon yang datanya tercatat dari panggilan ke bisnis Anda. Karena Anda adalah
          pengendali data untuk panggilan tersebut (<a href="#pasal-1" className="underline">Pasal 1</a>), permintaan penelepon
          ditujukan kepada Anda lebih dulu. Kami membantu memenuhinya sebagai pemroses bila Anda meneruskannya kepada kami.
        </p>
      </section>

      {/* Pasal 5 */}
      <section id="pasal-5" className="mt-10 scroll-mt-20">
        <h2 className="text-xl font-semibold tracking-tight">Pasal 5 — Cara mengajukan permintaan hak</h2>
        <p className="mt-3 leading-relaxed text-muted-foreground">
          Kami menyediakan tiga kanal yang setara. Pilih yang paling nyaman bagi Anda.
        </p>
        <div className="mt-4 grid gap-3 sm:grid-cols-3">
          <div className="rounded-lg border p-4">
            <p className="text-sm font-semibold">1. Mandiri di dashboard</p>
            <p className="mt-1 text-sm leading-relaxed text-muted-foreground">
              Di dashboard Anda dapat melihat riwayat panggilan, mengekspornya sebagai berkas CSV, serta mengubah data akun dan informasi bisnis kapan saja. Ini cara tercepat untuk akses, koreksi, dan portabilitas. Untuk penghapusan, gunakan kanal email di poin 2.
            </p>
          </div>
          <div className="rounded-lg border p-4">
            <p className="text-sm font-semibold">2. Email pelindungan data</p>
            <p className="mt-1 text-sm leading-relaxed text-muted-foreground">
              Kirim permintaan ke{' '}
              <a href="mailto:privacy@voicenow.id" className="underline">privacy@voicenow.id</a>
              {' '}dengan subjek yang jelas, misalnya Permintaan Akses Data atau Permintaan Hapus Akun. Kami akan memverifikasi identitas Anda terlebih dahulu.
            </p>
          </div>
          <div className="rounded-lg border p-4">
            <p className="text-sm font-semibold">3. Halaman Bantuan</p>
            <p className="mt-1 text-sm leading-relaxed text-muted-foreground">
              Ajukan melalui <Link href="/support" className="underline">/support</Link>. Tim kami akan mencatat dan meneruskan permintaan Anda ke penanggung jawab data.
            </p>
          </div>
        </div>
        <div className="mt-4 rounded-lg border bg-muted/30 p-4 text-sm leading-relaxed text-muted-foreground">
          <p className="font-medium text-foreground">Waktu tanggapan</p>
          <p className="mt-1">
            Kami menanggapi permintaan hak tanpa biaya dan tanpa penundaan yang tidak wajar, paling lambat dalam jangka
            waktu yang diatur UU PDP dan peraturan pelaksananya. Bila permintaan Anda kompleks atau melibatkan data pihak
            ketiga, kami akan memberi tahu perkembangannya dan perkiraan waktu penyelesaian.
          </p>
        </div>
      </section>

      {/* Pasal 6 */}
      <section id="pasal-6" className="mt-10 scroll-mt-20">
        <h2 className="text-xl font-semibold tracking-tight">Pasal 6 — Masa penyimpanan dan penghapusan</h2>
        <div className="mt-4 overflow-x-auto rounded-lg border">
          <table className="w-full text-left text-sm">
            <thead className="bg-muted/50 text-xs uppercase tracking-wider text-muted-foreground">
              <tr>
                <th className="px-4 py-3 font-medium">Kategori</th>
                <th className="px-4 py-3 font-medium">Masa simpan</th>
                <th className="px-4 py-3 font-medium">Setelah itu</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              <tr>
                <td className="px-4 py-3 font-medium">Data akun dan data bisnis</td>
                <td className="px-4 py-3 text-muted-foreground">Selama akun aktif, termasuk masa trial.</td>
                <td className="px-4 py-3 text-muted-foreground">Dihapus paling lambat 30 hari setelah permintaan penghapusan akun terverifikasi lewat <a href="#pasal-5" className="underline">Pasal 5</a>. Catatan tagihan dan bukti persetujuan dikecualikan dari penghapusan umum dan disimpan sesuai kewajiban hukum.</td>
              </tr>
              <tr>
                <td className="px-4 py-3 font-medium">Catatan panggilan, pesanan, tiket, dan chat</td>
                <td className="px-4 py-3 text-muted-foreground">Selama akun aktif. Riwayat panggilan dapat Anda ekspor sebagai CSV dari dashboard; penghapusan lebih awal diajukan lewat <a href="#pasal-5" className="underline">Pasal 5</a>.</td>
                <td className="px-4 py-3 text-muted-foreground">Dihapus paling lambat 30 hari setelah permintaan penghapusan terverifikasi; bila layanan berhenti karena tidak berlanjut ke paket berbayar, data di server layanan disimpan 30 hari agar dapat dipulihkan atas permintaan, lalu dihapus. Salinan snapshot dibuat untuk pemulihan dan disimpan 30 hari sejak dibuat. Catatan penghapusan disimpan minimal 37 hari. Salinan catatan tiket di dashboard pusat dihapus saat Anda mengajukan penghapusan.</td>
              </tr>
              <tr>
                <td className="px-4 py-3 font-medium">Metrik dan log teknis, kuota</td>
                <td className="px-4 py-3 text-muted-foreground">Log teknis disimpan 14 hari. Metrik dan kuota disimpan selama diperlukan untuk keandalan, keamanan, dan penagihan, serta untuk memenuhi kewajiban hukum. Log tidak memuat isi percakapan.</td>
                <td className="px-4 py-3 text-muted-foreground">Dihapus setelah tidak lagi diperlukan.</td>
              </tr>
              <tr>
                <td className="px-4 py-3 font-medium">Cadangan sistem</td>
                <td className="px-4 py-3 text-muted-foreground">Salinan cadangan data layanan untuk pemulihan bila terjadi kerusakan, dirotasi sesuai jadwal cadangan.</td>
                <td className="px-4 py-3 text-muted-foreground">Data yang dihapus tetap ada di cadangan sampai rotasi cadangan menggantikannya; catatan penghapusan disimpan lebih lama bila cadangan atau pemutaran ulang masih membutuhkannya. Penghapusan individual tidak menghapus salinan cadangan satu per satu.</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p className="mt-3 text-sm leading-relaxed text-muted-foreground">
          Masa 30 hari setelah layanan berhenti memberi kesempatan bagi Anda untuk berubah pikiran dan mengambil kembali
          data Anda. Permintaan penghapusan yang terverifikasi diselesaikan paling lambat 30 hari; catatan tagihan dan bukti persetujuan dikecualikan dari penghapusan umum.
          Setelah itu data dihapus dari server layanan dan tidak lagi dapat diakses melalui Voice Now.
          Penghapusan di sistem kami tidak menghapus salinan yang disimpan penyedia pihak ketiga sesuai kebijakannya
          sendiri (<a href="#pasal-8" className="underline">Pasal 8</a>). Bila peraturan mewajibkan penyimpanan lebih
          lama, misalnya untuk keperluan pajak atau penegakan hukum, kami akan menyimpannya sesuai kewajiban tersebut dan
          membatasi aksesnya.
        </p>
      </section>

      {/* Pasal 7 */}
      <section id="pasal-7" className="mt-10 scroll-mt-20">
        <h2 className="text-xl font-semibold tracking-tight">Pasal 7 — Keamanan</h2>
        <p className="mt-3 leading-relaxed text-muted-foreground">
          Kami menjaga data Anda dengan lapisan yang saling melengkapi. Berikut yang kami lakukan saat ini.
        </p>
        <ul className="mt-4 list-disc space-y-2 pl-5 text-sm leading-relaxed text-muted-foreground">
          <li>
            <span className="font-medium text-foreground">Isolasi data per tenant dengan Row Level Security.</span> Baris data di basis data hanya dapat diakses oleh pemilik akun yang berhak. Kebijakan RLS diaktifkan di tabel profil, tenant, langganan, kuota, kredit, dan data terkait, dengan penjaga kolom yang membatasi perubahan status sensitif hanya untuk peran layanan.
          </li>
          <li>
            <span className="font-medium text-foreground">Kredensial dan token milik tenant.</span> Kunci ingest dan kredensial integrasi disimpan terpisah per tenant dan tidak dibagikan antar akun.
          </li>
          <li>
            <span className="font-medium text-foreground">Lokasi pemrosesan.</span> Server layanan panggilan berada di Jakarta, Indonesia. Basis data akun dan pemrosesan oleh penyedia pihak ketiga di <a href="#pasal-8" className="underline">Pasal 8</a> dapat berlangsung di luar Indonesia.
          </li>
          <li>
            <span className="font-medium text-foreground">Akses dan pemeliharaan.</span> Akses internal dibatasi sesuai kebutuhan, perubahan status akun yang sensitif hanya dapat dilakukan oleh peran layanan, dan kami mencatat kejadian keamanan yang relevan untuk ditindaklanjuti.
          </li>
        </ul>
        <p className="mt-3 text-sm leading-relaxed text-muted-foreground">
          Tidak ada sistem yang sepenuhnya kebal. Bila terjadi kegagalan pelindungan data pribadi yang berdampak pada Anda,
          kami akan memberitahu Anda dan pihak berwenang sesuai kewajiban UU PDP.
        </p>
      </section>

      {/* Pasal 8 */}
      <section id="pasal-8" className="mt-10 scroll-mt-20">
        <h2 className="text-xl font-semibold tracking-tight">Pasal 8 — Pihak ketiga yang menerima data</h2>
        <p className="mt-3 leading-relaxed text-muted-foreground">
          Kami tidak menjual data Anda. Data hanya dibagikan kepada pihak ketiga yang diperlukan untuk menjalankan layanan,
          dan hanya sebatas yang dibutuhkan untuk tujuan tersebut.
        </p>
        <div className="mt-4 overflow-x-auto rounded-lg border">
          <table className="w-full text-left text-sm">
            <thead className="bg-muted/50 text-xs uppercase tracking-wider text-muted-foreground">
              <tr>
                <th className="px-4 py-3 font-medium">Pihak ketiga</th>
                <th className="px-4 py-3 font-medium">Peran</th>
                <th className="px-4 py-3 font-medium">Data yang dibagikan</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              <tr>
                <td className="px-4 py-3 font-medium">Meta (WhatsApp Business Platform)</td>
                <td className="px-4 py-3 text-muted-foreground">Otorisasi akun dan nomor melalui Meta Embedded Signup, serta pemrosesan pesan dan panggilan untuk fitur yang diaktifkan.</td>
                <td className="px-4 py-3 text-muted-foreground">Pengenal akun dan nomor bisnis, izin dan status koneksi, serta metadata dan isi pesan atau panggilan yang diperlukan untuk menyediakan fitur.</td>
              </tr>
              <tr>
                <td className="px-4 py-3 font-medium">DOKU</td>
                <td className="px-4 py-3 text-muted-foreground">Pemrosesan pembayaran langganan dan top-up.</td>
                <td className="px-4 py-3 text-muted-foreground">Data penagihan yang Anda isi saat membayar. Data kartu atau rekening diproses langsung oleh DOKU.</td>
              </tr>
              <tr>
                <td className="px-4 py-3 font-medium">Supabase</td>
                <td className="px-4 py-3 text-muted-foreground">Penyimpanan basis data, berkas, dan autentikasi.</td>
                <td className="px-4 py-3 text-muted-foreground">Data akun, data bisnis termasuk dokumen pengetahuan, serta data tagihan dan pemakaian.</td>
              </tr>
              <tr>
                <td className="px-4 py-3 font-medium">Alibaba Cloud (Model Studio)</td>
                <td className="px-4 py-3 text-muted-foreground">Model AI yang mendengar dan menjawab penelepon secara langsung, mencatat detail permintaan, serta mengolah dokumen pengetahuan yang Anda unggah.</td>
                <td className="px-4 py-3 text-muted-foreground">Audio panggilan, teks yang dikenali, konteks jawaban, dan isi dokumen pengetahuan. Untuk panggilan pelanggan WhatsApp, Voice Now tidak menyimpan audio atau transkrip setelah panggilan; uji internal yang disetujui mengikuti bagian teks uji internal. Namun, menurut kebijakan penyedia, permintaan dan respons model dapat disimpan penyedia hingga 30 hari dan tidak dipakai melatih model tanpa persetujuan terpisah.</td>
              </tr>
              <tr>
                <td className="px-4 py-3 font-medium">Vercel</td>
                <td className="px-4 py-3 text-muted-foreground">Hosting situs dan dashboard.</td>
                <td className="px-4 py-3 text-muted-foreground">Data teknis permintaan seperti halaman, perangkat, dan alamat IP yang melewati jaringannya.</td>
              </tr>
              <tr>
                <td className="px-4 py-3 font-medium">PostHog (Amerika Serikat)</td>
                <td className="px-4 py-3 text-muted-foreground">Statistik kunjungan situs dan langkah demo, pendaftaran, aktivasi, dan pembayaran.</td>
                <td className="px-4 py-3 text-muted-foreground">Halaman yang dibuka, jenis perangkat dan browser, sumber kampanye, perkiraan negara atau wilayah, dan kode acak atau ID akun. Tanpa email, nomor telepon, isi percakapan, audio, atau data pembayaran; alamat IP tidak disimpan.</td>
              </tr>
              <tr>
                <td className="px-4 py-3 font-medium">Cloudflare</td>
                <td className="px-4 py-3 text-muted-foreground">Perlindungan lalu lintas layanan dan pemeriksaan anti-bot pada demo situs.</td>
                <td className="px-4 py-3 text-muted-foreground">Alamat IP dan data teknis permintaan yang melewati jaringannya.</td>
              </tr>
              <tr>
                <td className="px-4 py-3 font-medium">Resend</td>
                <td className="px-4 py-3 text-muted-foreground">Pengiriman email layanan, seperti konfirmasi akun dan pengingat trial.</td>
                <td className="px-4 py-3 text-muted-foreground">Alamat email, nama bisnis, dan isi email layanan.</td>
              </tr>
              <tr>
                <td className="px-4 py-3 font-medium">Google Calendar (bila Anda hubungkan)</td>
                <td className="px-4 py-3 text-muted-foreground">Memeriksa jadwal sibuk kalender bisnis Anda.</td>
                <td className="px-4 py-3 text-muted-foreground">Rentang waktu yang diperiksa. Tidak ada data penelepon yang dikirim.</td>
              </tr>
              <tr>
                <td className="px-4 py-3 font-medium">Penyedia server di Jakarta</td>
                <td className="px-4 py-3 text-muted-foreground">Infrastruktur server tempat layanan panggilan berjalan.</td>
                <td className="px-4 py-3 text-muted-foreground">Data layanan yang tersimpan di server, termasuk catatan panggilan dan tiket.</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p className="mt-3 text-sm leading-relaxed text-muted-foreground">
          Bila kami menambah atau mengganti penyedia pihak ketiga yang memproses data pribadi, kami akan memperbarui
          tabel di atas dan memberi tahu Anda melalui pembaruan kebijakan ini.
        </p>
      </section>

      <section id="demo-text" className="mt-10 scroll-mt-20 rounded-xl border p-4">
        <p className="mb-3 text-sm leading-relaxed text-muted-foreground">
          Demo publik dapat dimulai tanpa persetujuan penyimpanan teks. Audio diproses untuk menjawab Anda;
          Voice Now tidak menyimpan rekaman audio atau transkrip demo publik secara permanen di server.
          Caption hanya tersedia selama sesi. Hindari membagikan data sensitif. Metadata operasional
          minimum tetap dicatat untuk koneksi, kuota, dan pencegahan penyalahgunaan.
        </p>
        <h2 className="text-xl font-semibold">Demo publik dan teks uji internal</h2>
        <p className="mt-3 text-sm leading-relaxed text-muted-foreground">
          Bagian ini adalah kandidat untuk uji internal dan belum diaktifkan untuk pengunjung publik.
          Khusus demo baru yang diizinkan, tindakan Setuju dan mulai demo mengizinkan penyimpanan teks pengunjung dan agen
          untuk evaluasi kualitas. Hanya admin Voice Now dapat membacanya dan mengekspornya secara eksplisit.
          Retensi bawaan 30 hari; konfigurasi yang berlaku ditampilkan sebelum mulai. Teks kedaluwarsa tidak dapat dibaca dan
          dihapus otomatis paling lambat satu jam sesudah batas retensi. Audio tidak direkam.
          Versi pemberitahuan dan waktu persetujuan dicatat per sesi. Riwayat yang terputus diberi label parsial;
          teks agen yang dihasilkan tidak membuktikan seluruhnya terdengar. Percakapan lama yang tidak disimpan tidak tersedia.
          Cadangan terenkripsi disimpan 30 hari sejak dibuat; bila dibuat menjelang akhir retensi sesi, salinan teks
          dapat bertahan hingga 60 hari sejak sesi. Sebelum hasil pemulihan dapat dibuka, teks kedaluwarsa dibersihkan
          dan catatan penghapusan terbaru diterapkan ulang. Catatan penghapusan disimpan minimal 37 hari dan lebih lama
          selama salinan cadangan atau pemulihan masih membutuhkannya. Bukti persetujuan tidak ikut dihapus dengan teks.
          Ekspor unduhan admin adalah salinan terpisah yang harus dikelola sesuai masa simpan yang sama.
          Sprint ini tidak mengaktifkan penyimpanan transkrip panggilan pelanggan WhatsApp.
        </p>
      </section>

      {/* Pasal 9 */}
      <section id="pasal-9" className="mt-10 scroll-mt-20">
        <h2 className="text-xl font-semibold tracking-tight">Pasal 9 — Transparansi panggilan dan apa yang tersimpan</h2>
        <p className="mt-3 leading-relaxed text-muted-foreground">
          <strong className="font-semibold text-foreground">Pada panggilan pelanggan WhatsApp, Voice Now tidak merekam audio atau menyimpan
          transkrip lengkap. Uji internal terpisah yang disetujui mengikuti aturan teks demo di atas.</strong> Suara penelepon diproses sesaat selama panggilan berlangsung untuk menghasilkan
          jawaban agen, lalu tidak disimpan. Transkrip langsung yang tampil di dashboard hanya ada di memori selama
          panggilan berjalan dan hilang setelah panggilan berakhir.
        </p>
        <ul className="mt-3 list-disc space-y-2 pl-5 text-sm leading-relaxed text-muted-foreground">
          <li>Yang tersimpan dari setiap panggilan: nomor atau nama penelepon, waktu mulai dan selesai, durasi, jumlah giliran bicara, metrik teknis tanpa isi percakapan, dan hasil panggilan.</li>
          <li>Bila penelepon menyebutkannya sendiri, detail itu tersimpan sebagai pesanan (nama, tanggal, jumlah orang) atau sebagai tiket dan keluhan beserta catatannya. Agar staf Anda dapat menindaklanjuti, tiket dapat memuat ringkasan atau kutipan singkat kebutuhan penelepon, bukan transkrip lengkap.</li>
          <li>Log teknis yang kami simpan tidak memuat isi percakapan, audio, atau teks yang diucapkan penelepon.</li>
          <li>Audio dan teks panggilan diproses oleh penyedia AI di <a href="#pasal-8" className="underline">Pasal 8</a>, yang dapat menyimpannya sementara sesuai kebijakannya sendiri.</li>
          <li>Di dashboard, Anda dapat melihat daftar panggilan dan mengekspor catatannya sebagai berkas CSV. Tidak ada unduhan audio atau transkrip lengkap pelanggan WhatsApp. Ekspor teks demo hanya untuk admin melalui akses terpisah.</li>
          <li>
            <strong className="font-medium text-foreground">Memberi tahu penelepon bahwa mereka berbicara dengan asisten
            otomatis adalah tanggung jawab Anda</strong> selaku pengendali data atas panggilan ke nomor bisnis Anda. Voice Now
            menyediakan kolom sapaan pembuka yang dapat Anda ubah kapan saja di dashboard untuk menyampaikan pemberitahuan itu;
            sistem tidak menambahkannya secara otomatis.
          </li>
          <li>Informasi bisnis yang Anda isi hanya dipakai untuk menjawab pelanggan Anda sendiri dan tidak dipakai untuk melatih model umum di luar keperluan layanan Anda.</li>
          <li>Agen hanya berinteraksi dengan pelanggan yang menelepon bisnis Anda dan tidak pernah mengirim pesan massal.</li>
        </ul>
      </section>

      {/* Pasal 10 */}
      <section id="pasal-10" className="mt-10 scroll-mt-20">
        <h2 className="text-xl font-semibold tracking-tight">Pasal 10 — Kontak, pengaduan, dan perubahan kebijakan</h2>
        <div className="rounded-lg border p-4 text-sm leading-relaxed">
          <p className="font-medium">Kontak pelindungan data</p>
          <ul className="mt-2 space-y-1 text-muted-foreground">
            <li>Email privasi: <a href={`mailto:${LEGAL_ENTITY.privacyEmail}`} className="underline">{LEGAL_ENTITY.privacyEmail}</a></li>
            <li>Email umum: <a href={`mailto:${LEGAL_ENTITY.email}`} className="underline">{LEGAL_ENTITY.email}</a></li>
            <li>Halaman bantuan: <Link href="/support" className="underline">/support</Link></li>
            <li>Alamat surat: {LEGAL_ENTITY.address}</li>
          </ul>
        </div>
        <p className="mt-4 leading-relaxed text-muted-foreground text-sm">
          Bila Anda merasa hak Anda belum ditangani dengan baik, Anda dapat mengajukan pengaduan kepada otoritas
          pelindungan data pribadi sesuai peraturan perundang-undangan yang berlaku, setelah terlebih dahulu
          menghubungi kami melalui kanal di atas.
        </p>
        <div className="mt-6 rounded-lg border bg-muted/30 p-4 text-sm leading-relaxed">
          <p className="font-medium">Versi dan tanggal berlaku</p>
          <p className="mt-1 text-muted-foreground">
            Kebijakan ini adalah <strong className="font-semibold text-foreground">{VERSION}</strong>
            {', '}
            <PolicyEffectiveLine doc="privacy" version={VERSION} drafted={DRAFTED_DATE} lang="id" />
            {'. '}Versi sebelumnya <Link href="/privacy/v1.6" className="underline">{PREVIOUS_VERSION}</Link>. Bila ada perubahan materiil,
            kami akan memberi tahu Anda melalui dashboard atau email akun, dan memperbarui nomor versi serta tanggal
            berlaku di halaman ini. Penggunaan layanan setelah tanggal berlaku yang baru berarti Anda menyetujui
            kebijakan yang diperbarui.
          </p>
        </div>
        <p className="mt-6 text-sm leading-relaxed text-muted-foreground">
          Bila ada pertentangan antara ringkasan di halaman lain dan kebijakan ini, kebijakan ini yang berlaku.
          Untuk pertanyaan umum, kunjungi <Link href="/support" className="underline">Bantuan</Link> atau lihat{' '}
          <Link href="/terms" className="underline">Syarat dan Ketentuan</Link>.
        </p>
      </section>

      <section lang="en" className="mt-16 border-t border-border pt-10">
        <h2 className="text-2xl font-bold tracking-tight">Privacy Policy</h2>
        <div className="mt-2 space-y-3 text-sm leading-relaxed text-muted-foreground">
          <p>The Indonesian Privacy Policy governs. This English summary is provided for reference.</p>
          <p>
            Voice Now is operated by {LEGAL_ENTITY.name}, registered at {LEGAL_ENTITY.address}. It controls account and
            business data. Your business controls caller and sender data, which Voice Now processes on your instructions.
          </p>
          <p>
            You sign in to Meta and review access in Meta Embedded Signup. Voice Now receives your business account
            and number identifiers, permissions, and connection status. It exchanges the authorization code for credentials
            to use the WhatsApp Business Platform within the access you granted. Meta processes the call and message
            data needed for the features you enable.
          </p>
          <p>
            Voice Now does not record WhatsApp customer calls or retain full call transcripts. See{' '}
            <a href="#pasal-6" className="underline">Article 6</a> for retention periods and{' '}
            <a href="#pasal-5" className="underline">Article 5</a> for requesting access, correction, export, or deletion.
          </p>
          <p>
            Send privacy requests to <a href={'mailto:' + LEGAL_ENTITY.privacyEmail} className="underline">{LEGAL_ENTITY.privacyEmail}</a>.
            For support, email <a href={'mailto:' + LEGAL_ENTITY.email} className="underline">{LEGAL_ENTITY.email}</a> or call{' '}
            {LEGAL_ENTITY.phone}. Website <a href={LEGAL_ENTITY.website} className="underline">{LEGAL_ENTITY.website}</a>.
          </p>
          <p>
            Version {VERSION}. <PolicyEffectiveLine doc="privacy" version={VERSION} drafted={DRAFTED_DATE_EN} lang="en" />.{' '}
            <Link href="/privacy/v1.6" className="underline">Previous version v1.6</Link>
          </p>
        </div>
      </section>

      <p className="mt-10 border-t pt-6 text-xs leading-relaxed text-muted-foreground">
        Dokumen ini disusun untuk memenuhi ketentuan UU No. 27 Tahun 2022 tentang Pelindungan Data Pribadi. Bukan nasihat hukum.
        Untuk kebutuhan kepatuhan spesifik, konsultasikan dengan penasihat hukum Anda.
      </p>
    </div>
  );
}

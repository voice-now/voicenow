/** Inbox Chat (AI Inbox) — ID adalah sumber copy; chats.en.ts menjaga parity lewat `satisfies`. */
type Mode = 'ai' | 'needs_human' | 'human';
type Dispatch = 'pending' | 'sent' | 'unknown' | 'failed' | 'cancelled';

export type ChatsDict = {
  title: string;
  loading: string;
  retry: string;
  error: string;
  unavailable: string;
  /** Dipilih dari /api/inbox/status: paket dulu, lalu persetujuan; selain itu default. */
  unavailableReason: { consent: string; plan: string; default: string };
  manage: string;
  viewPlans: string;
  /** {t} = waktu terakhir pemantau chat merespons. */
  health: { ok: string; paused: string; staleTitle: string; stale: string; staleUnknown: string; staleStep: string; waOff: string; waQr: string; reconnect: string; identityTitle: string; identityBody: string };
  binding: { title: string; connected: string; disconnect: string; connect: string; body: string; codeTitle: string; codeBody: string; codeLabel: string; confirm: string; cancel: string; verifying: string; failed: string; revoked: string; error: string; sent: string };
  unknownQueue: { title: string; body: string; sent: string; cancelled: string; error: string; more: string };
  media: { note: string };
  /** {p} = kode paket. */
  plan: string;
  consentOk: string;
  consentMissing: string;
  planMissing: string;
  /** Pengaturan agent_paused: AI diam, tim tetap memakai Inbox. */
  agentPaused: string;
  search: string;
  filters: Record<Mode | 'all', string>;
  filterLabel: string;
  noData: string;
  noMatch: string;
  clear: string;
  noNeeds: string;
  /** complete=false: server hanya mengirim yang terbaru; {n} = jumlah yang ditampilkan. */
  partialList: string;
  partialThread: string;
  notInList: string;
  select: string;
  back: string;
  listError: string;
  historyError: string;
  emptyHistory: string;
  sender: Record<'customer' | 'ai' | 'human', string>;
  kind: Record<string, string>;
  echo: string;
  echoShort: string;
  dispatch: Record<Dispatch, string>;
  providerReceipt: Record<'accepted' | 'delivered' | 'read', string>;
  reviewSend: string;
  mode: Record<Mode, string>;
  modeHint: Record<Mode, string>;
  /** Percakapan yang tidak dijawab AI walau modenya mengizinkan (sakelar, STOP, kontak tak terbukti, jeda, cakupan balasan). */
  aiOff: { disabled: string; saved: string; other: string };
  flags: { optOut: string; ambiguous: string };
  aiSwitch: { label: string; on: string; off: string; failed: string; unavailable: string };
  takeover: string;
  resume: string;
  changing: string;
  tookOver: string;
  resumed: string;
  failed: string;
  noControl: string;
  handoffTitle: string;
  /** {t} = waktu pengalihan. */
  since: string;
  reasons: Record<string, string>;
  reasonOther: string;
  handoffStep: string;
  related: string;
  composer: {
    label: string;
    placeholder: string;
    send: string;
    sending: string;
    takeover: string;
    note: string;
    promiseRecorded: string;
    /** Dua tab komposer: balasan pelanggan vs catatan internal. */
    tabReply: string;
    tabNote: string;
    noteLabel: string;
    notePlaceholder: string;
    noteUnavailable: string;
    noteOpenRequest: string;
    errors: { alreadyQueued: string; notVerified: string; empty: string; unavailable: string; notAvailable: string; other: string };
  };
  rec: { sent: string; cancelled: string; confirmSent: string; confirmCancel: string; success: string; error: string };
  /** Ekspor CSV daftar percakapan Inbox — tanpa isi pesan (lihat inbox/page.tsx). */
  csv: { hint: string; number: string; name: string; lastActivity: string; status: string };
};

export const chatsId: ChatsDict = {
  title: 'Inbox',
  loading: 'Memuat inbox…',
  retry: 'Coba lagi',
  error: 'Inbox tidak dapat dimuat. Periksa koneksi internet Anda lalu coba lagi.',
  unavailable: 'Inbox chat belum tersedia untuk bisnis ini',
  unavailableReason: {
    consent: 'Persetujuan AI Inbox belum tercatat. Buka persetujuan di sini untuk membaca dan menyetujui agar agen boleh membaca serta menjawab chat.',
    plan: 'AI Inbox tersedia di paket Pro/Bisnis. Pilih paket di Tagihan untuk memakainya.',
    default: 'Inbox chat sedang tidak aktif untuk bisnis ini. Coba lagi nanti, atau hubungi dukungan bila berlanjut.',
  },
  manage: 'Setujui sekarang',
  viewPlans: 'Lihat paket',
  health: {
    identityTitle: 'Pengiriman ditahan',
    identityBody: 'Akun WhatsApp belum diverifikasi untuk bisnis ini. Hubungi dukungan untuk memeriksanya sebelum mengirim pesan. Riwayat dan pengambilalihan tetap tersedia.',
    ok: 'WhatsApp terhubung · pesan masuk dipantau',
    paused: 'Sedang ada panggilan, chat diproses setelah panggilan selesai.',
    staleTitle: 'Pesan baru mungkin tidak masuk',
    stale: 'Pemantau chat tidak merespons sejak {t}, walau WhatsApp tampak terhubung. Percakapan di bawah mungkin belum lengkap.',
    staleUnknown: 'Status pemantau chat tidak diketahui. Percakapan di bawah mungkin belum lengkap.',
    staleStep: 'Periksa Koneksi WhatsApp. Bila tetap, mulai ulang layanan agen (hubungi dukungan), panggilan tidak terpengaruh.',
    waOff: 'WhatsApp terputus, chat tidak masuk atau terkirim sampai tersambung lagi.',
    waQr: 'Kanal WhatsApp menunggu aktivasi dari Meta',
    reconnect: 'Buka Koneksi WhatsApp',
  },
  plan: 'Paket {p}',
  binding: {
    title: 'Akun WhatsApp',
    connected: 'Akun terhubung',
    disconnect: 'Putuskan',
    connect: 'Hubungkan akun WhatsApp',
    body: 'Kode verifikasi dikirim ke chat WhatsApp nomor bisnis. Buka WhatsApp di HP untuk membacanya, lalu masukkan kodenya di sini.',
    codeTitle: 'Masukkan kode verifikasi',
    codeBody: 'Buka chat "Message yourself" nomor bisnis di HP dan masukkan kode 8 digit yang diterima.',
    codeLabel: 'Kode 8 digit',
    confirm: 'Verifikasi',
    cancel: 'Batal',
    verifying: 'Kode diterima, memverifikasi akun…',
    failed: 'Verifikasi gagal. Periksa kode lalu coba lagi.',
    revoked: 'Akun WhatsApp diputuskan. AI tidak mengirim sampai dihubungkan lagi.',
    error: 'Tidak dapat memulai verifikasi akun.',
    sent: 'Kode dikirim ke WhatsApp nomor bisnis. Buka HP untuk membacanya.',
  },
  unknownQueue: {
    title: '{n} balasan belum pasti',
    body: 'Balasan ini sempat dikirim tetapi WhatsApp tidak memberi konfirmasi. Tandai "Terkirim" hanya bila pelanggan benar-benar menerimanya.',
    sent: 'Terkirim',
    cancelled: 'Batal',
    error: 'Gagal menyimpan keputusan.',
    more: '+{n} lainnya',
  },
  media: {
    note: 'Lampiran dan pesan suara tidak dibaca otomatis; percakapan dengan media dialihkan ke staf.',
  },
  consentOk: 'persetujuan tercatat',
  consentMissing: 'Persetujuan belum tercatat',
  planMissing: 'Paket {p}, AI Inbox tersedia di Pro/Bisnis',
  agentPaused: 'Agen sedang dijeda, AI tidak membalas chat. Tim tetap dapat membaca dan membalas di sini.',
  search: 'Cari nama, nomor, atau pesan terakhir',
  filters: { needs_human: 'Perlu tim', human: 'Ditangani tim', ai: 'AI', all: 'Semua' },
  filterLabel: 'Saring percakapan',
  noData: 'Belum ada percakapan. Chat WhatsApp pelanggan yang masuk akan muncul di sini.',
  noMatch: 'Tidak ada percakapan yang cocok.',
  clear: 'Hapus pencarian & filter',
  noNeeds: 'Tidak ada percakapan yang menunggu tim.',
  partialList: 'Menampilkan {n} percakapan terbaru. Pencarian, filter, dan CSV hanya mencakup daftar ini.',
  partialThread: 'Menampilkan {n} pesan terbaru. Pesan yang lebih lama tidak ditampilkan.',
  notInList: 'Percakapan ini tidak termasuk {n} percakapan terbaru yang ditampilkan.',
  select: 'Pilih percakapan untuk melihat riwayat.',
  back: 'Kembali ke daftar',
  listError: 'Daftar percakapan tidak dapat dimuat.',
  historyError: 'Riwayat pesan tidak dapat dimuat.',
  emptyHistory: 'Belum ada pesan.',
  sender: { customer: 'Pelanggan', ai: 'AI', human: 'Tim' },
  kind: { handoff: 'Pemberitahuan pengalihan', confirm: 'Konfirmasi reservasi', clarify: 'Permintaan klarifikasi', propose_change: 'Usulan perubahan', promise_answer: 'Jawaban janji kabar' },
  echo: 'Teks ini sama persis dengan pesan bisnis sebelumnya, kemungkinan pesan keluar yang terbaca ulang. Arah belum terverifikasi.',
  echoShort: 'Sama dengan pesan bisnis sebelumnya, arah belum terverifikasi',
  providerReceipt: {accepted: 'Diterima Meta', delivered: 'Terkirim ke pelanggan', read: 'Dibaca pelanggan'},
  dispatch: {
    pending: 'Menunggu dikirim',
    sent: 'Terkirim',
    unknown: 'Status belum pasti, cek di HP',
    failed: 'Gagal terkirim, kirim manual dari HP',
    cancelled: 'Tidak dikirim',
  },
  reviewSend: 'Tinjau',
  mode: { ai: 'Ditangani AI', needs_human: 'Perlu tim', human: 'Ditangani tim' },
  modeHint: {
    ai: 'AI menjawab pesan baru secara otomatis.',
    needs_human: 'AI berhenti menjawab. Tim perlu menindaklanjuti pelanggan ini.',
    human: 'Tim Anda menangani percakapan ini. AI tidak menjawab sampai dikembalikan.',
  },
  aiOff: {
    disabled: 'AI dimatikan untuk percakapan ini. Tim tetap dapat membalas.',
    saved: 'Kontak tersimpan: sesuai Pengaturan, AI hanya melayani nomor yang belum disimpan. Pesan baru dari kontak ini tidak masuk ke Inbox.',
    other: 'AI tidak membalas percakapan ini. Tim tetap dapat membalas.',
  },
  flags: {
    optOut: 'Pelanggan meminta berhenti (STOP), AI tidak membalas',
    ambiguous: 'Bukan satu kontak yang terbukti (grup/nama sama), tidak dibalas otomatis',
  },
  aiSwitch: {
    label: 'Izinkan balasan AI',
    on: 'AI boleh membalas percakapan ini lagi.',
    off: 'AI tidak akan membalas percakapan ini. Tim tetap dapat membalas.',
    failed: 'Pengaturan AI belum tersimpan. Coba lagi.',
    unavailable: 'Pengaturan AI belum tersedia untuk percakapan ini.',
  },
  takeover: 'Ambil alih',
  resume: 'Kembalikan ke AI',
  changing: 'Memperbarui…',
  tookOver: 'Anda menangani percakapan ini. AI tidak akan menjawab pesan baru.',
  resumed: 'Percakapan dikembalikan ke AI. Pesan sebelumnya tidak dijawab ulang.',
  failed: 'Penangan tidak dapat diperbarui, mungkin baru berubah di tempat lain. Daftar dimuat ulang; coba lagi.',
  noControl: 'Kontrol penangan belum tersedia untuk bisnis ini.',
  handoffTitle: 'Perlu tindakan tim',
  since: 'sejak {t}',
  reasons: {
    media_received: 'Lampiran atau pesan suara belum dapat dibaca dengan aman.',
    needs_staff_decision: 'Permintaan pelanggan telah dicatat dan membutuhkan keputusan staf.',
    escalated: 'Permintaan membutuhkan tindak lanjut staf.',
    published_voice_knowledge_unavailable: 'Informasi bisnis yang diterbitkan belum dapat diverifikasi.',
    ai_unavailable: 'AI belum dapat memproses pesan ini dengan aman.',
    identity_unverified: 'Identitas akun, penerima, atau pesan belum dapat dipastikan.',
    message_identity_conflict: 'Isi atau identitas pesan berubah. Periksa percakapan sebelum membalas.',
    identity_changed_before_send: 'Identitas percakapan berubah sebelum kirim. Balasan ditahan.',
    delivery_uncertain: 'Hasil pengiriman belum pasti. Periksa WhatsApp sebelum menindaklanjuti; pesan tidak dikirim ulang otomatis.',
    knowledge_changed_before_send: 'Knowledge base berubah sebelum kirim. Jawaban perlu diperiksa kembali.',
    human_requested: 'Pelanggan meminta berbicara dengan staf.',
    context_unresolved: 'AI tidak menemukan jawaban pasti untuk pertanyaan lanjutan pelanggan.',
    knowledge_unavailable: 'Jawabannya tidak ada di informasi bisnis yang diterbitkan.',
  },
  reasonOther: 'AI meneruskan percakapan ini ke tim.',
  handoffStep: 'Balas di bawah atau dari HP, atau kembalikan ke AI bila AI boleh melanjutkan. AI hanya menjawab pesan baru, pesan yang masuk selama menunggu tim tidak dijawab ulang.',
  related: 'Permintaan reservasi terkait',
  composer: {
    label: 'Balasan untuk pelanggan',
    placeholder: 'Tulis balasan…',
    send: 'Kirim',
    sending: 'Mengirim…',
    takeover: 'Membalas di sini mengambil alih percakapan dari AI, AI berhenti menjawab sampai Anda mengembalikannya.',
    note: 'Balasan yang dikirim langsung dari HP tidak tercatat di riwayat ini.',
    promiseRecorded: 'Janji kabar tersimpan. Tekan Kirim untuk membalas pelanggan.',
    tabReply: 'Balas pelanggan',
    tabNote: 'Catatan internal',
    noteLabel: 'Catatan untuk tim',
    notePlaceholder: 'Tulis catatan untuk tim Anda…',
    noteUnavailable: 'Catatan internal belum tersedia sebagai pesan Inbox. Catatan tersimpan pada permintaan pelanggan; buka permintaan dari panel detail untuk menambah atau membacanya.',
    noteOpenRequest: 'Buka permintaan',
    errors: {
      alreadyQueued: 'Balasan untuk janji ini sudah diproses. Periksa riwayat chat.',
      notVerified: 'Chat ini belum terverifikasi untuk dibalas dari sini. Balas langsung dari WhatsApp di HP.',
      empty: 'Tulis pesan terlebih dahulu (maksimal 4.000 karakter).',
      unavailable: 'Inbox sedang tidak tersedia. Periksa riwayat di atas, lalu coba lagi sebentar lagi.',
      notAvailable: 'Membalas dari sini belum tersedia untuk percakapan ini. Balas langsung dari WhatsApp di HP.',
      other: 'Balasan belum dapat dikirim. Periksa koneksi dan riwayat di atas sebelum mencoba lagi.',
    },
  },
  rec: {
    sent: 'Terlihat terkirim',
    cancelled: 'Tutup tanpa kirim ulang',
    confirmSent: 'Anda sudah melihat pesan ini terkirim di WhatsApp bisnis? Ini tidak memastikan diterima di HP pelanggan.',
    confirmCancel: 'Tutup pesan yang belum pasti ini tanpa mengirim ulang?',
    success: 'Hasil peninjauan disimpan.',
    error: 'Peninjauan belum dapat disimpan. Muat ulang lalu coba lagi.',
  },
  csv: {
    hint: 'CSV memuat daftar percakapan sesuai filter dan pencarian ({n}), tanpa isi pesan.',
    number: 'Nomor WhatsApp',
    name: 'Nama kontak',
    lastActivity: 'Aktivitas terakhir',
    status: 'Status',
  },
};

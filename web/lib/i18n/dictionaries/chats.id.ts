/** Inbox Chat (AI Inbox) — ID adalah sumber copy; chats.en.ts menjaga parity lewat `satisfies`. */
type Mode = 'ai' | 'needs_human' | 'human';
type Dispatch = 'pending' | 'sent' | 'unknown' | 'failed' | 'cancelled';

export type ChatsDict = {
  title: string;
  loading: string;
  retry: string;
  error: string;
  unavailable: string;
  /** Dipilih dari /api/inbox/status: akses; selain itu default. */
  unavailableReason: { notEntitled: string; default: string };
  manage: string;
  /** {t} = waktu terakhir pemantau chat merespons. */
  health: { ok: string; paused: string; staleTitle: string; stale: string; staleUnknown: string; staleStep: string; waOff: string; waQr: string; reconnect: string; identityTitle: string; identityBody: string };
  binding: { title: string; connected: string; disconnect: string; connect: string; body: string; codeTitle: string; codeBody: string; codeLabel: string; confirm: string; cancel: string; verifying: string; failed: string; revoked: string; error: string; sent: string };
  unknownQueue: { title: string; body: string; sent: string; cancelled: string; error: string; more: string };
  media: { note: string };
  notEntitled: string;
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
  error: 'Gagal memuat inbox.',
  unavailable: 'Inbox chat tidak tersedia',
  unavailableReason: {
    notEntitled: 'Belum aktif. Hubungi operator.',
    default: 'Inbox nonaktif. Cek penyiapan kanal.',
  },
  manage: 'Buka sekarang',
  health: {
    identityTitle: 'Pengiriman ditahan',
    identityBody: 'WhatsApp belum diverifikasi.',
    ok: 'WhatsApp terhubung · pesan masuk dipantau',
    paused: 'Ada panggilan; chat lanjut setelahnya.',
    staleTitle: 'Pesan baru mungkin tidak masuk',
    stale: 'Pemantau diam sejak {t}.',
    staleUnknown: 'Status pemantau tidak diketahui.',
    staleStep: 'Cek WhatsApp atau restart API.',
    waOff: 'WhatsApp terputus.',
    waQr: 'Kanal WhatsApp menunggu aktivasi dari Meta',
    reconnect: 'Buka Koneksi WhatsApp',
  },
  binding: {
    title: 'Akun WhatsApp',
    connected: 'Akun terhubung',
    disconnect: 'Putuskan',
    connect: 'Hubungkan akun WhatsApp',
    body: 'Masukkan kode dari chat WhatsApp bisnis.',
    codeTitle: 'Masukkan kode verifikasi',
    codeBody: 'Cek chat "Message yourself" untuk kode 8 digit.',
    codeLabel: 'Kode 8 digit',
    confirm: 'Verifikasi',
    cancel: 'Batal',
    verifying: 'Kode diterima, memverifikasi akun…',
    failed: 'Verifikasi gagal. Periksa kode lalu coba lagi.',
    revoked: 'WhatsApp terputus. AI dijeda.',
    error: 'Gagal memulai verifikasi.',
    sent: 'Kode dikirim ke WhatsApp bisnis.',
  },
  unknownQueue: {
    title: '{n} balasan belum pasti',
    body: 'Tandai "Terkirim" jika pelanggan menerima.',
    sent: 'Terkirim',
    cancelled: 'Batal',
    error: 'Gagal menyimpan keputusan.',
    more: '+{n} lainnya',
  },
  media: {
    note: 'Chat media dialihkan ke staf.',
  },
  notEntitled: 'Inbox belum aktif',
  agentPaused: 'Agen dijeda. Tim tetap bisa membalas.',
  search: 'Cari nama, nomor, atau pesan terakhir',
  filters: { needs_human: 'Perlu tim', human: 'Ditangani tim', ai: 'AI', all: 'Semua' },
  filterLabel: 'Saring percakapan',
  noData: 'Belum ada percakapan.',
  noMatch: 'Tidak ada percakapan cocok.',
  clear: 'Hapus pencarian & filter',
  noNeeds: 'Tidak ada percakapan menunggu.',
  partialList: '{n} percakapan terbaru saja.',
  partialThread: '{n} pesan terbaru saja.',
  notInList: 'Di luar {n} percakapan terbaru.',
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
    ai: 'AI membalas otomatis.',
    needs_human: 'AI berhenti. Perlu balasan tim.',
    human: 'Ditangani tim. AI dijeda.',
  },
  aiOff: {
    disabled: 'AI nonaktif. Tim bisa membalas.',
    saved: 'Kontak tersimpan: dilewati AI.',
    other: 'AI nonaktif. Tim bisa membalas.',
  },
  flags: {
    optOut: 'Pelanggan berhenti (STOP)',
    ambiguous: 'Kontak ambigu; balasan otomatis mati',
  },
  aiSwitch: {
    label: 'Izinkan balasan AI',
    on: 'Balasan AI aktif.',
    off: 'Balasan AI dijeda.',
    failed: 'Gagal menyimpan. Coba lagi.',
    unavailable: 'Pengaturan AI tidak tersedia.',
  },
  takeover: 'Ambil alih',
  resume: 'Kembalikan ke AI',
  changing: 'Memperbarui…',
  tookOver: 'Anda menangani chat. AI dijeda.',
  resumed: 'Dikembalikan ke AI.',
  failed: 'Gagal memperbarui. Daftar dimuat ulang.',
  noControl: 'Kontrol penangan tidak tersedia.',
  handoffTitle: 'Perlu tindakan tim',
  since: 'sejak {t}',
  reasons: {
    media_received: 'Media tidak terbaca.',
    needs_staff_decision: 'Perlu keputusan staf.',
    escalated: 'Perlu tindak lanjut staf.',
    published_voice_knowledge_unavailable: 'Info terbit belum terverifikasi.',
    ai_unavailable: 'AI tidak tersedia.',
    identity_unverified: 'Identitas belum terverifikasi.',
    message_identity_conflict: 'Konflik identitas. Tinjau dulu.',
    identity_changed_before_send: 'Identitas berubah; balasan ditahan.',
    delivery_uncertain: 'Pengiriman belum pasti. Cek WhatsApp.',
    knowledge_changed_before_send: 'Pengetahuan berubah; tinjau jawaban.',
    human_requested: 'Pelanggan minta staf.',
    context_unresolved: 'AI ragu pada lanjutan.',
    knowledge_unavailable: 'Tidak ada di info terbit.',
  },
  reasonOther: 'Diteruskan ke tim.',
  handoffStep: 'Balas atau kembalikan ke AI.',
  related: 'Permintaan reservasi terkait',
  composer: {
    label: 'Balasan untuk pelanggan',
    placeholder: 'Tulis balasan…',
    send: 'Kirim',
    sending: 'Mengirim…',
    takeover: 'Membalas menjeda AI.',
    note: 'Balasan HP tidak tersinkron.',
    promiseRecorded: 'Janji tersimpan. Tekan Kirim.',
    tabReply: 'Balas pelanggan',
    tabNote: 'Catatan internal',
    noteLabel: 'Catatan untuk tim',
    notePlaceholder: 'Tulis catatan untuk tim Anda…',
    noteUnavailable: 'Catatan ada di permintaan terkait.',
    noteOpenRequest: 'Buka permintaan',
    errors: {
      alreadyQueued: 'Balasan sudah diproses.',
      notVerified: 'Chat belum terverifikasi. Balas di HP.',
      empty: 'Tulis pesan (maks 4.000 karakter).',
      unavailable: 'Inbox tidak tersedia. Coba lagi.',
      notAvailable: 'Balas di HP untuk chat ini.',
      other: 'Gagal mengirim. Cek koneksi.',
    },
  },
  rec: {
    sent: 'Terlihat terkirim',
    cancelled: 'Tutup tanpa kirim ulang',
    confirmSent: 'Terlihat terkirim di WhatsApp Bisnis?',
    confirmCancel: 'Tutup tanpa kirim ulang?',
    success: 'Peninjauan disimpan.',
    error: 'Gagal menyimpan. Muat ulang.',
  },
  csv: {
    hint: 'Percakapan cocok ({n}), tanpa isi pesan.',
    number: 'Nomor WhatsApp',
    name: 'Nama kontak',
    lastActivity: 'Aktivitas terakhir',
    status: 'Status',
  },
};

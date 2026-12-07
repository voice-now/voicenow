/** Kamus activity — ID adalah sumber copy; tipe di file ini dijaga parity-nya oleh activity.en.ts. */

/** Kunci aksi stabil dari src/audit.py (ROUTES, CLIENT_ACTIONS, DELETION_ACTION). */
export type ActivityActionKey =
  | 'ticket.create'
  | 'ticket.update'
  | 'ticket.delete'
  | 'ticket.call_logged'
  | 'ticket.message_queued'
  | 'ticket.message_edited'
  | 'ticket.message_resolved'
  | 'reservation.create'
  | 'reservation.update'
  | 'reservation.delete'
  | 'inbox.consent_accept'
  | 'inbox.consent_revoke'
  | 'inbox.takeover'
  | 'inbox.resume'
  | 'inbox.staff_reply'
  | 'inbox.ai_switch'
  | 'inbox.mode'
  | 'inbox.reconcile'
  | 'agent.save'
  | 'agent.publish'
  | 'kb.add'
  | 'kb.delete'
  | 'kb.reindex'
  | 'settings.update'
  | 'template.create'
  | 'template.update'
  | 'template.delete'
  | 'billing.invoice_create'
  | 'billing.checkout'
  | 'export.calls'
  | 'export.tickets'
  | 'export.inbox'
  | 'account.password_changed'
  | 'account.signed_out_all'
  | 'account.deletion_requested';

export type ActivityDict = {
  title: string;
  subtitle: string;
  listTitle: string;
  listSub: string;
  filterLabel: string;
  categories: Record<'all' | 'reservations' | 'inbox' | 'agent' | 'knowledge' | 'settings' | 'billing' | 'account', string>;
  loadingLabel: string;
  emptyTitle: string;
  emptyBody: string;
  emptyFilteredTitle: string;
  emptyFilteredBody: string;
  showAll: string;
  loadMore: string;
  allShown: string;
  /** {count} = jumlah aktivitas yang sedang tampil (diumumkan pembaca layar). */
  countShown: string;
  /** Penulis hanya pemilik bisnis (server menolak aktor lain), jadi fallback ini benar. */
  ownerFallback: string;
  actionFallback: string;
  actions: Record<ActivityActionKey, string>;
  target: { reservation: string; template: string };
  detail: {
    status: string;
    fields: string;
    rows: string;
    plan: string;
    unreadable: string;
    outcome: Record<'sent' | 'failed' | 'cancelled' | 'connected' | 'no_answer' | 'other', string>;
    messageKind: Record<'confirm' | 'follow_up', string>;
    billingKind: Record<'subscription' | 'topup', string>;
    billingCycle: Record<'monthly' | 'annual', string>;
    planNames: Record<'starter' | 'pro' | 'business' | 'enterprise', string>;
    fieldNames: Record<
      | 'persona_id'
      | 'persona'
      | 'language'
      | 'address_register'
      | 'greeting'
      | 'voice'
      | 'rules'
      | 'workflow'
      | 'calendar'
      | 'exemplars'
      | 'name'
      | 'vertical'
      | 'address'
      | 'business_hours'
      | 'notify_prefs',
      string
    >;
  };
};

export const activityId: ActivityDict = {
  title: 'Log Aktivitas',
  subtitle: 'Catatan perubahan yang dilakukan di akun bisnis Anda.',
  listTitle: 'Riwayat perubahan',
  listSub: 'Terbaru di atas. Waktu mengikuti zona waktu perangkat Anda.',
  filterLabel: 'Saring menurut kategori',
  categories: {
    all: 'Semua',
    reservations: 'Reservasi',
    inbox: 'Inbox',
    agent: 'Agen',
    knowledge: 'Pengetahuan',
    settings: 'Pengaturan',
    billing: 'Tagihan',
    account: 'Akun',
  },
  loadingLabel: 'Memuat log aktivitas…',
  emptyTitle: 'Belum ada aktivitas tercatat',
  emptyBody: 'Log ini mencatat perubahan sejak fitur Log Aktivitas aktif. Perubahan sebelum itu tidak tercatat di sini.',
  emptyFilteredTitle: 'Tidak ada aktivitas di kategori ini',
  emptyFilteredBody: 'Pilih kategori lain atau tampilkan semua aktivitas.',
  showAll: 'Tampilkan semua',
  loadMore: 'Muat lebih banyak',
  allShown: 'Semua aktivitas yang tercatat sudah ditampilkan.',
  countShown: '{count} aktivitas ditampilkan',
  ownerFallback: 'Pemilik akun',
  actionFallback: 'Aktivitas lain',
  actions: {
    'ticket.create': 'Membuat reservasi',
    'ticket.update': 'Mengubah reservasi',
    'ticket.delete': 'Menghapus reservasi',
    'ticket.call_logged': 'Mencatat hasil telepon ke pelanggan',
    'ticket.message_queued': 'Menyiapkan pesan WhatsApp untuk dikirim',
    'ticket.message_edited': 'Mengubah pesan WhatsApp yang belum terkirim',
    'ticket.message_resolved': 'Mencatat hasil pengiriman pesan WhatsApp',
    'reservation.create': 'Membuat reservasi',
    'reservation.update': 'Mengubah reservasi',
    'reservation.delete': 'Menghapus reservasi',
    'inbox.consent_accept': 'Menyetujui AI Inbox',
    'inbox.consent_revoke': 'Mencabut persetujuan AI Inbox',
    'inbox.takeover': 'Mengambil alih percakapan dari agen',
    'inbox.resume': 'Mengembalikan percakapan ke agen',
    'inbox.staff_reply': 'Membalas chat pelanggan dari dashboard',
    'inbox.ai_switch': 'Mengubah balasan AI untuk satu percakapan',
    'inbox.mode': 'Mengubah penanganan percakapan',
    'inbox.reconcile': 'Memastikan status pesan Inbox',
    'agent.save': 'Menyimpan draf agen',
    'agent.publish': 'Menerbitkan perubahan agen',
    'kb.add': 'Menambahkan dokumen pengetahuan',
    'kb.delete': 'Menghapus dokumen pengetahuan',
    'kb.reindex': 'Memproses ulang dokumen pengetahuan',
    'settings.update': 'Mengubah pengaturan bisnis',
    'template.create': 'Membuat template pesan',
    'template.update': 'Mengubah template pesan',
    'template.delete': 'Menghapus template pesan',
    'billing.invoice_create': 'Membuat tagihan',
    'billing.checkout': 'Membuka halaman pembayaran',
    'export.calls': 'Mengekspor riwayat panggilan',
    'export.tickets': 'Mengekspor reservasi',
    'export.inbox': 'Mengekspor percakapan Inbox',
    'account.password_changed': 'Mengganti kata sandi',
    'account.signed_out_all': 'Keluar dari semua perangkat',
    'account.deletion_requested': 'Meminta penghapusan akun',
  },
  target: { reservation: 'Reservasi #{id}', template: 'Template #{id}' },
  detail: {
    status: 'Status: {value}',
    fields: 'Bagian: {value}',
    rows: '{count} baris',
    plan: 'Paket {plan}',
    unreadable: 'Isi dokumen belum terbaca',
    outcome: {
      sent: 'Terkirim',
      failed: 'Gagal',
      cancelled: 'Dibatalkan',
      connected: 'Tersambung',
      no_answer: 'Tidak diangkat',
      other: 'Lainnya',
    },
    messageKind: { confirm: 'Konfirmasi', follow_up: 'Tindak lanjut' },
    billingKind: { subscription: 'Langganan', topup: 'Tambah kuota' },
    billingCycle: { monthly: 'Bulanan', annual: 'Tahunan' },
    planNames: { starter: 'Starter', pro: 'Pro', business: 'Bisnis', enterprise: 'Enterprise' },
    fieldNames: {
      persona_id: 'Persona',
      persona: 'Kepribadian',
      language: 'Bahasa agen',
      address_register: 'Sapaan pelanggan',
      greeting: 'Sapaan',
      voice: 'Suara',
      rules: 'Cara menangani',
      workflow: 'Alur kerja',
      calendar: 'Kalender',
      exemplars: 'Contoh jawaban',
      name: 'Nama bisnis',
      vertical: 'Kategori',
      address: 'Alamat',
      business_hours: 'Jam operasional',
      notify_prefs: 'Notifikasi email',
    },
  },
};

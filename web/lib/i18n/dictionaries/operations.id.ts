/**
 * Kamus halaman /operations (board, tabel, kalender, drawer, filter, bulk bar).
 * ID adalah sumber copy; operations.en.ts menjaga parity lewat tipe ini.
 * Label status & vertical TIDAK ada di sini — pakai t.common.ticketStatus / t.common.vertical.
 */
export type OperationsDict = {
  title: string;
  subtitle: string;
  views: { list: string; board: string; calendar: string };
  empty: { title: string; desc: string };
  bulkDone: string;
  filters: {
    all: string;
    searchPlaceholder: string;
    searchLabel: string;
    clearSearch: string;
    filter: string;
    service: string;
    allServices: string;
    dateRange: string;
    dateFrom: string;
    dateTo: string;
    clearFilters: string;
    countOf: string;
    clearAll: string;
  };
  table: {
    count: string;
    colName: string;
    colDate: string;
    colNights: string;
    colGuests: string;
    colService: string;
    colStatus: string;
    colActions: string;
    selectPage: string;
    select: string;
    save: string;
    confirm: string;
    view: string;
    options: string;
    edit: string;
    remove: string;
    editName: string;
    editNights: string;
    editGuests: string;
    updated: string;
    deleted: string;
    confirmed: string;
    pageInfo: string;
    prev: string;
    next: string;
    deleteTitle: string;
    deleteDesc: string;
  };
  board: {
    selectAll: string;
    helperOpen: string;
    helperConfirmed: string;
    helperEscalated: string;
    emptyOpen: string;
    emptyConfirmed: string;
    emptyEscalated: string;
    emptyHintFilter: string;
    emptyHint: string;
    guests: string;
    nights: string;
    view: string;
    stale: string;
  };
  calendar: {
    today: string;
    prevMonth: string;
    nextMonth: string;
    summary: string;
    more: string;
  };
  drawer: {
    title: string;
    createdAt: string;
    pick: string;
    notFound: string;
    tabDetails: string;
    tabReplay: string;
    tabActivity: string;
    noSlots: string;
    status: string;
    updatedAt: string;
    saved: string;
    escalated: string;
    callMeta: string;
    callMedian: string;
    noCallMeta: string;
    noTranscript: string;
    createdLabel: string;
    updatedLabel: string;
    notes: string;
    handoff: string;
    wa: {
      tab: string;
      title: string;
      recipient: string;
      recipientMissing: string;
      actionConfirm: string;
      actionFollowUp: string;
      awaitingCustomer: string;
      confirmedNotSent: string;
      messageLabel: string;
      messageHelper: string;
      clarification: string;
      send: string;
      sending: string;
      queued: string;
      queueConflict: string;
      senderDisabled: string;
      waStatus: string;
      statusPending: string;
      statusSent: string;
      statusFailed: string;
      statusUnknown: string;
      unknownHint: string;
      markSent: string;
      markFailed: string;
      resend: string;
      resolved: string;
      history: string;
      revision: string;
      incoming: string;
      incomingEmpty: string;
      empty: string;
    };
  };
  bulk: { selected: string; confirm: string; cancel: string; escalate: string; clear: string };
  activeCalls: { title: string; empty: string; meta: string };
  activity: { title: string; desc: string; empty: string };
  events: { operator: string };
};

export const operationsId: OperationsDict = {
  title: 'Booking',
  subtitle: 'Kelola konfirmasi dan jadwal pelanggan — update otomatis',
  views: { list: 'Tabel', board: 'Kartu', calendar: 'Kalender' },
  empty: { title: 'Tidak ada booking', desc: 'Booking akan muncul di sini' },
  bulkDone: '{n} booking diubah jadi {status}',
  filters: {
    all: 'Semua',
    searchPlaceholder: 'Cari nama pelanggan…',
    searchLabel: 'Cari nama pelanggan',
    clearSearch: 'Hapus pencarian',
    filter: 'Filter',
    service: 'Layanan',
    allServices: 'Semua layanan',
    dateRange: 'Rentang tanggal',
    dateFrom: 'Tanggal mulai',
    dateTo: 'Tanggal akhir',
    clearFilters: 'Hapus filter',
    countOf: '{n} dari {total}',
    clearAll: 'Hapus',
  },
  table: {
    count: '{n} booking',
    colName: 'Nama',
    colDate: 'Tanggal',
    colNights: 'Malam',
    colGuests: 'Orang',
    colService: 'Layanan',
    colStatus: 'Status',
    colActions: 'Aksi',
    selectPage: 'Pilih halaman',
    select: 'Pilih {id}',
    save: 'Simpan {id}',
    confirm: 'Konfirmasi {id}',
    view: 'Lihat {id}',
    options: 'Opsi {id}',
    edit: 'Edit {id}',
    remove: 'Hapus {id}',
    editName: 'Nama',
    editNights: 'M',
    editGuests: 'Jumlah orang',
    updated: 'Booking diperbarui',
    deleted: 'Booking dihapus',
    confirmed: 'Booking terkonfirmasi',
    pageInfo: 'Halaman {page} dari {pages} · {total} total',
    prev: 'Sebelumnya',
    next: 'Berikutnya',
    deleteTitle: 'Hapus booking #{id}?',
    deleteDesc: 'Tindakan ini tidak dapat dibatalkan.',
  },
  board: {
    selectAll: 'Pilih semua {col}',
    helperOpen: 'Cek detail, lalu konfirmasi ke pelanggan',
    helperConfirmed: 'Siapkan kamar sesuai jadwal check-in',
    helperEscalated: 'Tangani manual — agen menyerahkan ke Anda',
    emptyOpen: 'Tidak ada yang perlu konfirmasi',
    emptyConfirmed: 'Belum ada yang terkonfirmasi',
    emptyEscalated: 'Tidak ada yang perlu bantuan',
    emptyHintFilter: 'Coba ubah filter',
    emptyHint: 'Booking akan muncul di sini',
    guests: '{n} orang',
    nights: '{n} malam',
    view: 'Lihat',
    stale: 'Koneksi tertunda — tidak ada update 30 detik. Periksa server.',
  },
  calendar: {
    today: 'Hari ini',
    prevMonth: 'Bulan sebelumnya',
    nextMonth: 'Bulan berikutnya',
    summary: '{n} booking di tampilan ini · klik tanggal untuk memfilter daftar',
    more: '+{n} lagi',
  },
  drawer: {
    title: 'Booking #{id}',
    createdAt: 'dibuat {date}',
    pick: 'Pilih booking untuk melihat detail.',
    notFound: 'Booking tidak ditemukan.',
    tabDetails: 'Detail',
    tabReplay: 'Rekaman',
    tabActivity: 'Aktivitas',
    noSlots: 'Belum ada detail.',
    status: 'Status',
    updatedAt: 'diperbarui {date}',
    saved: 'Booking #{id} diperbarui',
    escalated: 'Booking #{id} perlu bantuan',
    callMeta: 'Panggilan {id} · {n} giliran',
    callMedian: ' · t_e2e median {ms}ms',
    noCallMeta: 'Tidak ada metadata panggilan',
    noTranscript: 'Belum ada riwayat transkrip untuk booking ini.',
    createdLabel: 'Dibuat',
    updatedLabel: 'Terakhir diperbarui',
    notes: 'Catatan',
    handoff: 'Paket handoff',
    wa: {
      tab: 'WhatsApp',
      title: 'Pesan WhatsApp',
      recipient: 'Penerima',
      recipientMissing: 'Panggilan ini tidak menyimpan nomor penelepon — pesan tidak bisa dikirim.',
      actionConfirm: 'Konfirmasi',
      actionFollowUp: 'Ajukan perubahan',
      awaitingCustomer: 'Menunggu respons pelanggan',
      confirmedNotSent: 'Reservasi dikonfirmasi oleh tim — pesan belum terkirim.',
      messageLabel: 'Isi pesan',
      messageHelper: 'Pesan disusun dari data booking — periksa dan sesuaikan sebelum mengirim.',
      clarification: 'Meminta klarifikasi — bukan konfirmasi final',
      send: 'Kirim ke antrean WhatsApp',
      sending: 'Mengirim…',
      queued: 'Pesan masuk antrean pengiriman WhatsApp',
      queueConflict: 'Masih ada pengiriman yang menunggu untuk tindakan ini.',
      senderDisabled: 'Pengirim WhatsApp belum aktif di server tenant — pesan menunggu di antrean.',
      waStatus: 'Status WhatsApp',
      statusPending: 'Menunggu',
      statusSent: 'Terkirim (di WhatsApp Web)',
      statusFailed: 'Gagal',
      statusUnknown: 'Tidak pasti',
      unknownHint: 'Hasil pengiriman tidak pasti. Periksa WhatsApp Web, lalu tandai hasilnya — sistem tidak mengirim ulang otomatis.',
      markSent: 'Tandai terkirim',
      markFailed: 'Tandai gagal',
      resend: 'Kirim ulang',
      resolved: 'Rekonsiliasi tersimpan',
      history: 'Riwayat pengiriman',
      revision: 'Pengiriman #{n}',
      incoming: 'Pesan masuk terakhir',
      incomingEmpty: 'Belum ada pesan masuk dari nomor ini.',
      empty: 'Belum ada pengiriman pesan untuk booking ini.',
    },
  },
  bulk: {
    selected: '{n} dipilih',
    confirm: 'Konfirmasi',
    cancel: 'Batalkan',
    escalate: 'Perlu Bantuan',
    clear: 'Bersihkan',
  },
  activeCalls: {
    title: 'Panggilan aktif',
    empty: 'Tidak ada panggilan aktif — menunggu',
    meta: 'mulai {time} · {n} giliran',
  },
  activity: {
    title: 'Aktivitas terbaru',
    desc: '{n} update · terbaru di atas',
    empty: 'Belum ada aktivitas',
  },
  events: { operator: 'operator' },
};

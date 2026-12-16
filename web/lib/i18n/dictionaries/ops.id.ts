/** Kamus ops — ID adalah sumber copy; tipe di file ini yang dijaga parity-nya oleh ops.en.ts. */
export type OpsDict = {
  /** Ekspor CSV bersama Panggilan, Reservasi, dan Inbox (web/lib/csv.ts). */
  csvExport: {
    button: string;
    busy: string;
    done: string;
    capped: string;
    empty: string;
    failed: string;
    retry: string;
  };
  realtime: {
    title: string;
    conn: { connected: string; lost: string; ready: string; connecting: string };
    testCall: {
      title: string;
      desc: string;
      startLabel: string;
      micPlaceholder: string;
      micDefault: string;
      micDetected: string;
      micNotDetected: string;
      unmute: string;
      mute: string;
      noCharge: string;
    };
    booking: {
      detected: string;
      fallbackName: string;
      guests: string;
      waitingConfirm: string;
      open: string;
      waiting: string;
    };
    status: { avgLabel: string; durationLabel: string; end: string };
  };
  transcript: {
    header: { title: string; download: string };
    empty: { title: string; desc: string };
    roles: { guest: string; agent: string };
    copied: string;
    newCount: string;
    tool: {
      guests: string;
      date: string;
      record: { pending: string; done: string; failed: string };
      forward: { pending: string; done: string; failed: string };
      search: { pending: string; done: string; none: string; failed: string };
    };
  };
  reservations: {
    title: string;
    subtitle: string;
    rulesLink: string;
    kpi: { today: string; total: string; guests: string; filtered: string };
    listTitle: string;
    searchPlaceholder: string;
    searchLabel: string;
    filterLabel: string;
    allStatus: string;
    loadingLabel: string;
    error: string;
    emptyTitle: string;
    emptyFiltered: string;
    emptyDesc: string;
    emptyAction: string;
    table: { guest: string; time: string; count: string; source: string; status: string; action: string };
    people: string;
    nights: string;
    sourceAi: string;
    sourceManual: string;
    waAction: string;
    exportHint: string;
    /** {n} = batas daftar dari API; tampil hanya bila masih ada permintaan yang lebih lama. */
    listCapped: string;
    /** Panel tinjauan: tautan menuju permintaan di luar {n} terbaru yang dimuat (bukan "tidak ditemukan"). */
    csv: {
      id: string;
      recordedAt: string;
      customer: string;
      date: string;
      time: string;
      said: string;
      pax: string;
      origin: string;
      status: string;
      notes: string;
      summary: string;
    };
  };
  analytics: {
    title: string;
    subtitle: string;
    rangeLabel: string;
    range7: string;
    range30: string;
    error: string;
    kpiAria: string;
    kpi: { total: string; answered: string; duration: string; reservations: string };
    chart: {
      title: string;
      sub: string;
      emptyTitle: string;
      emptyDesc: string;
      aria: string;
      peakCalls: string;
      barTitle: string;
      tableToggle: string;
      colDate: string;
      colCalls: string;
      colAnswered: string;
    };
    funnel: { title: string; sub: string; received: string; escalated: string; missed: string };
    mobilePanelAria: string;
    mobileVolume: string;
    mobileOutcome: string;
    insight: {
      title: string;
      empty: string;
      busiest: string;
      answerRate: string;
      answerRatePerfect: string;
      answerRateReview: string;
      conversion: string;
    };
    asideAria: string;
    detail: { title: string; sub: string; cta: string };
  };
  calls: {
    title: string;
    subtitle: string;
    kpi: { total: string; answered: string; reservations: string; escalated: string };
    kpiError: string;
    listTitle: string;
    listSub: string;
    searchPlaceholder: string;
    searchLabel: string;
    filterLabel: string;
    filterAll: string;
    loadingLabel: string;
    emptyTitle: string;
    emptyFiltered: string;
    emptyDesc: string;
    table: { time: string; caller: string; duration: string; turns: string; result: string; actions: string };
    view: string;
    exportHint: string;
    csv: { id: string; startedAt: string; caller: string; duration: string; turns: string; result: string };
    sync: string;
    syncing: string;
    historySource: string;
    currentHistory: string;
    archiveHistory: string;
    period30: string;
    showing: string;
    prev: string;
    next: string;
    detail: {
      title: string;
      loadingLabel: string;
      turnsCount: string;
      reservation: string;
      reservationYes: string;
      reservationNo: string;
      note: string;
      privacyTitle: string;
      privacyBody: string;
      summaryTitle: string;
      recordedTitle: string;
      placeholder: string;
      close: string;
      countSummary: string;
    };
  };
};

export const opsId: OpsDict = {
  csvExport: {
    button: 'Ekspor CSV',
    busy: 'Menyiapkan CSV…',
    done: 'CSV berisi {n} baris telah dibuat.',
    capped: 'Hanya {n} data terbaru yang disertakan, data yang lebih lama tidak ikut diekspor.',
    empty: 'Tidak ada data yang cocok untuk diekspor.',
    failed: 'CSV belum dapat dibuat.',
    retry: 'Coba lagi beberapa saat.',
  },
  realtime: {
    title: 'Uji agen',
    conn: {
      connected: 'Tersambung',
      lost: 'Terputus',
      ready: 'Siap',
      connecting: 'Menghubungkan',
    },
    testCall: {
      title: 'Uji suara browser',
      desc: 'Uji suara browser belum tersedia di build ini. Gunakan Uji agen untuk mencoba jawaban agen lewat teks.',
      startLabel: 'Uji suara belum tersedia',
      micPlaceholder: 'Pilih mikrofon',
      micDefault: 'Default',
      micDetected: 'Mikrofon terdeteksi',
      micNotDetected: 'Mikrofon belum terdeteksi',
      unmute: 'Aktifkan mic',
      mute: 'Senyapkan',
      noCharge: 'Belum ada panggilan suara langsung yang dilakukan dari halaman ini di build ini.',
    },
    booking: {
      detected: 'Permintaan dicatat untuk tim',
      fallbackName: 'Permintaan',
      guests: 'orang',
      waitingConfirm: 'menunggu konfirmasi tim',
      open: 'Lihat di Reservasi',
      waiting: 'menunggu',
    },
    status: { avgLabel: 'Respons rata-rata', durationLabel: 'Durasi', end: 'Akhiri' },
  },
  transcript: {
    header: { title: 'Percakapan', download: 'Unduh' },
    empty: { title: 'Belum ada percakapan', desc: 'Panggilan suara browser belum diimplementasikan di build ini.' },
    roles: { guest: 'Pelanggan', agent: 'Agen' },
    copied: 'Percakapan disalin',
    newCount: '{n} baru, lihat',
    tool: {
      guests: 'orang',
      date: 'tgl {v}',
      record: { pending: 'Mencatat permintaan', done: 'Permintaan dicatat untuk tim', failed: 'Permintaan belum tercatat' },
      forward: { pending: 'Meneruskan ke tim', done: 'Diteruskan ke tim', failed: 'Belum diteruskan ke tim' },
      search: { pending: 'Mencari info', done: 'Info ditemukan', none: 'Info tidak ditemukan', failed: 'Pencarian info gagal' },
    },
  },
  reservations: {
    title: 'Reservasi',
    subtitle: 'Reservasi yang tertangkap agen AI, sinkron dengan aturan booking Anda.',
    rulesLink: 'Aturan reservasi',
    kpi: {
      today: 'Reservasi hari ini',
      total: 'Total reservasi',
      guests: 'Total orang',
      filtered: 'Tampil sesuai filter',
    },
    listTitle: 'Daftar reservasi',
    searchPlaceholder: 'Cari nama pelanggan…',
    searchLabel: 'Cari reservasi',
    filterLabel: 'Filter status',
    allStatus: 'Semua status',
    loadingLabel: 'Memuat reservasi',
    error: 'Gagal memuat daftar reservasi.',
    emptyTitle: 'Belum ada reservasi',
    emptyFiltered: 'Tidak ada reservasi yang cocok dengan filter. Ubah kata kunci atau filter status.',
    emptyDesc: 'Permintaan yang dicatat agen AI dari panggilan dan chat pelanggan akan muncul di sini.',
    emptyAction: 'Atur aturan reservasi',
    table: { guest: 'Pelanggan', time: 'Waktu', count: 'Jumlah', source: 'Sumber', status: 'Status', action: 'Tindakan' },
    people: 'orang',
    nights: 'malam',
    sourceAi: 'Panggilan AI',
    sourceManual: 'Manual',
    waAction: 'Tindak lanjut WhatsApp',
    exportHint: 'CSV memuat permintaan sesuai pencarian dan status saat ini, bukan hanya halaman ini.',
    listCapped: 'Menampilkan {n} permintaan terbaru. Jumlah, pencarian, dan filter status hanya mencakup permintaan ini. Ekspor CSV dapat memuat permintaan yang lebih lama.',
    csv: {
      id: 'ID',
      recordedAt: 'Dicatat pada',
      customer: 'Pelanggan',
      date: 'Tanggal',
      time: 'Jam',
      said: 'Disebut pelanggan',
      pax: 'Jumlah orang',
      origin: 'Asal',
      status: 'Status',
      notes: 'Catatan pelanggan',
      summary: 'Ringkasan otomatis dari panggilan',
    },
  },
  analytics: {
    title: 'Analitik',
    subtitle: 'Pahami performa agen dan perilaku pelanggan Anda.',
    rangeLabel: 'Rentang waktu',
    range7: '7 hari terakhir',
    range30: '30 hari terakhir',
    error: 'Gagal memuat analitik.',
    kpiAria: 'Ringkasan performa',
    kpi: {
      total: 'Total panggilan · {n} hari',
      answered: 'Berhasil dijawab agen',
      duration: 'Durasi rata-rata',
      reservations: 'Menjadi reservasi',
    },
    chart: {
      title: 'Panggilan per hari',
      sub: 'Total panggilan masuk yang dijawab agen.',
      emptyTitle: 'Belum ada data pada rentang ini',
      emptyDesc: 'Grafik akan terisi setelah agen menerima panggilan dalam 7 atau 30 hari terakhir.',
      aria: 'Grafik batang panggilan per hari, puncak {peak}',
      peakCalls: '{n} panggilan',
      barTitle: '{date}: {calls} panggilan, {answered} terjawab',
      tableToggle: 'Lihat sebagai tabel',
      colDate: 'Tanggal',
      colCalls: 'Panggilan',
      colAnswered: 'Terjawab',
    },
    funnel: {
      title: 'Alur hasil panggilan',
      sub: 'Dari panggilan masuk menjadi hasil nyata untuk bisnis Anda.',
      received: 'Panggilan diterima',
      escalated: 'Dialihkan ke staf',
      missed: 'Tidak terjawab',
    },
    mobilePanelAria: 'Pilih panel analitik',
    mobileVolume: 'Volume',
    mobileOutcome: 'Hasil',
    insight: {
      title: 'Insight',
      empty: 'Insight muncul setelah ada panggilan pertama, kembali lagi nanti.',
      busiest: '{day} adalah hari tersibuk ({n} panggilan), pastikan staf siap menerima eskalasi.',
      answerRate: 'Tingkat jawab {pct}, {tail}',
      answerRatePerfect: 'sempurna, pertahankan.',
      answerRateReview: 'panggilan tak terjawab layak ditinjau di halaman Panggilan.',
      conversion: 'Konversi ke reservasi {pct} dari seluruh panggilan.',
    },
    asideAria: 'Panel pendukung',
    detail: {
      title: 'Butuh detail per panggilan?',
      sub: 'Lihat siapa menelepon, berapa lama, dan hasilnya.',
      cta: 'Buka riwayat panggilan →',
    },
  },
  calls: {
    title: 'Panggilan',
    subtitle: 'Panggilan yang masuk ke agen Anda beserta hasilnya.',
    kpi: {
      total: 'Total panggilan',
      answered: 'Berhasil dijawab agen',
      reservations: 'Menghasilkan reservasi',
      escalated: 'Diteruskan ke tim',
    },
    kpiError: 'Ringkasan 30 hari belum dapat dimuat.',
    listTitle: 'Riwayat panggilan',
    listSub: 'Klik baris untuk melihat detail panggilan.',
    searchPlaceholder: 'Cari nomor atau ID…',
    searchLabel: 'Cari panggilan',
    filterLabel: 'Filter hasil',
    filterAll: 'Semua hasil',
    loadingLabel: 'Memuat panggilan',
    emptyTitle: 'Belum ada panggilan',
    emptyFiltered: 'Tidak ada panggilan yang cocok dengan filter. Ubah kata kunci atau filter hasil.',
    emptyDesc: 'Panggilan yang masuk ke agen Anda akan tercatat di sini beserta hasilnya.',
    table: { time: 'Waktu', caller: 'Nomor', duration: 'Durasi', turns: 'Giliran bicara', result: 'Hasil', actions: 'Aksi' },
    view: 'Lihat',
    exportHint: 'CSV memuat panggilan yang tercatat sesuai pencarian dan filter saat ini, bukan hanya halaman ini.',
    csv: { id: 'ID panggilan', startedAt: 'Waktu mulai', caller: 'Nomor', duration: 'Durasi (detik)', turns: 'Giliran bicara', result: 'Hasil' },
    sync: 'Muat ulang riwayat',
    syncing: 'Memuat…',
    historySource: 'Sumber riwayat',
    currentHistory: 'Panggilan saat ini',
    archiveHistory: 'Arsip sebelumnya',
    period30: '30 hari',
    showing: 'Menampilkan {from} sampai {to} dari {total} panggilan',
    prev: 'Sebelumnya',
    next: 'Berikutnya',
    detail: {
      title: 'Detail panggilan',
      loadingLabel: 'Memuat detail',
      turnsCount: 'Jumlah giliran bicara',
      reservation: 'Reservasi terkait',
      reservationYes: 'Ada',
      reservationNo: 'Tidak ada',
      note: 'Rekaman dan transkrip percakapan tidak disimpan.',
      privacyTitle: 'Privasi v1.7',
      privacyBody: 'Rekaman audio dan transkrip mentah tidak disimpan, jadi tidak ditampilkan di sini. Yang tercatat hanya waktu, durasi, hasil, dan ringkasan.',
      summaryTitle: 'Ringkasan hasil',
      recordedTitle: 'Rincian tercatat',
      placeholder: 'Pilih satu panggilan untuk melihat rinciannya.',
      close: 'Tutup',
      countSummary: '{n} panggilan',
    },
  },
};

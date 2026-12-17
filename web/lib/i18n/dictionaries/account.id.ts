/** Kamus account — ID adalah sumber copy; tipe di file ini yang dijaga parity-nya oleh account.en.ts. */
export type AccountDict = {
  settings: {
    title: string;
    sub: string;
    aside: string;
    tabsAria: string;
    tabs: Record<'business' | 'account' | 'prefs', string>;
    saveAll: string;
    savedAll: string;
    profile: { title: string; email: string; emailHelper: string };
    business: {
      title: string;
      loadingAria: string;
      loadError: string;
      tenantStatus: string;
      /** key = nilai mentah tenants.status dari backend */
      statusLabel: Record<string, string>;
      name: string;
      namePlaceholder: string;
      category: string;
      categoryPlaceholder: string;
      address: string;
      addressPlaceholder: string;
      addressMapTitle: string;
      hours: string;
      hoursPlaceholder: string;
      nameRequired: string;
      save: string;
      saved: string;
    };
    team: { title: string; sub: string; currentAccount: string; owner: string };
    notif: {
      title: string;
      sub: string;
      on: string;
      off: string;
      saved: string;
      escalation: { label: string; helper: string };
      wa_disconnected: { label: string; helper: string };
      quota: { label: string; helper: string };
    };
    prefs: { title: string };
    /** OPS-24 — lima bagian workspace & akun, satu Simpan untuk semuanya. */
    sections: {
      navLabel: string;
      business: string;
      channels: string;
      model: string;
      modelBody: string;
      team: string;
      privacy: string;
      help: string;
      channelsTitle: string;
      channelsBody: string;
      openConnect: string;
      agentBridgeTitle: string;
      agentBridgeBody: string;
      openAgentStudio: string;
    };
    /** Ganti kata sandi + keluar dari semua perangkat. Berlaku langsung, bukan draft "Simpan pengaturan". */
    security: {
      title: string;
      sub: string;
      sessionError: string;
      password: {
        title: string;
        /** {provider} = nama penyedia login, mis. Google */
        oauthOnly: string;
        current: string;
        next: string;
        nextHelper: string;
        confirm: string;
        submit: string;
        submitting: string;
        wrongCurrent: string;
        mismatch: string;
        weak: string;
        done: string;
        doneDesc: string;
        doneOthersFailed: string;
      };
      signOutAll: {
        title: string;
        desc: string;
        button: string;
        dialogTitle: string;
        dialogDesc: string;
        confirm: string;
        failed: string;
      };
    };
    /** Permintaan hapus akun: mencatat entri audit untuk ditindaklanjuti operator secara manual. */
    danger: {
      title: string;
      desc: string;
      request: string;
      loading: string;
      loadError: string;
      notOwner: string;
      /** {date} = tanggal permintaan dicatat */
      status: string;
      /** {email} dirender sebagai tautan panduan privasi dan data */
      cancelHint: string;
      alt: string;
      done: string;
      dialog: {
        title: string;
        desc: string;
        deleted: string;
        /** {link} = tautan ke Kebijakan Privasi Pasal 6 */
        kept: string;
        keptLink: string;
        newTab: string;
        agent: string;
        cancel: string;
        /** kata yang harus diketik untuk konfirmasi */
        word: string;
        confirmLabel: string;
        confirmError: string;
        submit: string;
        forbidden: string;
        unavailable: string;
        uncertain: string;
      };
    };
  };
  integrations: {
    title: string;
    sub: string;
    aside: string;
    loadError: string;
    wa: { name: string; connected: string; disconnected: string; cta: string };
    webrtc: { name: string; desc: string; badge: string; cta: string };
    channels: {
      title: string;
      sub: string;
      waOn: string;
      waOff: string;
      webrtc: string;
      /** META-ES-20261126: nama kanal pada katalog opsi. */
      channelNames: { whatsapp: string; messenger: string; instagram: string };
      /** Status jujur untuk kanal yang belum tersedia (fase 2). */
      planned: string;
      plannedDesc: string;
    };
    next: { title: string; desc: string; cta: string };
  };
  qr: {
    pageTitle: string;
    pageSub: string;
    connectedTitle: string;
    connectedDesc: string;
    dashboard: string;
    title: string;
    desc: string;
    alt: string;
    loading: string;
    statusLabel: string;
    refresh: string;
    note: string;
    /** LF-046: cara memutus perangkat tertaut, selaras teks persetujuan onboarding. */
    unlink: string;
  };
};

export const accountId: AccountDict = {
  settings: {
    title: 'Pengaturan',
    sub: 'Bisnis, kanal, tim, dan akun.',
    aside: 'Panel pendukung',
    tabsAria: 'Bagian pengaturan',
    tabs: { business: 'Bisnis', account: 'Akun', prefs: 'Preferensi' },
    saveAll: 'Simpan pengaturan',
    savedAll: 'Pengaturan berhasil disimpan.',
    profile: {
      title: 'Profil',
      email: 'Email',
      emailHelper: 'Email login, dikelola via autentikasi, tidak bisa diubah di sini.',
    },
    business: {
      title: 'Bisnis',
      loadingAria: 'Memuat pengaturan bisnis',
      loadError: 'Gagal memuat pengaturan bisnis.',
      tenantStatus: 'Status bisnis:',
      statusLabel: { active: 'Aktif', pending: 'Menunggu', suspended: 'Ditangguhkan', deleted: 'Dihapus', draft: 'Draf', provisioning: 'Menyiapkan', awaiting_qr: 'Menunggu QR', expired: 'Berakhir' },
      name: 'Nama bisnis',
      namePlaceholder: 'Nama bisnis Anda',
      category: 'Kategori',
      categoryPlaceholder: 'Pilih kategori',
      address: 'Alamat',
      addressPlaceholder: 'Jalan, kota',
      addressMapTitle: 'Pratinjau peta alamat bisnis',
      hours: 'Jam operasional',
      hoursPlaceholder: 'cth. 10.00, 22.00 WITA',
      nameRequired: 'Nama bisnis tidak boleh kosong.',
      save: 'Simpan bisnis',
      saved: 'Informasi bisnis berhasil disimpan.',
    },
    team: {
      title: 'Tim',
      sub: 'Undang staf untuk menangani permintaan dan chat.',
      currentAccount: 'Akun saat ini',
      owner: 'Pemilik',
    },
    notif: {
      title: 'Notifikasi email',
      sub: 'Dikirim ke email pemilik.',
      on: 'Aktif',
      off: 'Mati',
      saved: 'Preferensi notifikasi disimpan.',
      escalation: {
        label: 'Permintaan baru perlu ditinjau',
        helper: 'Agen meneruskan permintaan ke tim.',
      },
      wa_disconnected: {
        label: 'WhatsApp terputus',
        helper: 'WhatsApp perlu dihubungkan lagi.',
      },
      quota: { label: 'Batas pemakaian hampir tercapai', helper: 'Tersisa 20% atau kurang.' },
    },
    // Zona waktu dihapus: pilihannya hanya tersimpan di perangkat dan tidak dipakai di mana pun.
    prefs: { title: 'Preferensi' },
    sections: {
      navLabel: 'Bagian pengaturan',
      business: 'Profil bisnis',
      channels: 'Kanal',
      model: 'Model AI',
      modelBody: 'Model untuk balasan AI.',
      team: 'Tim & notifikasi',
      privacy: 'Privasi & keamanan',
      help: 'Bantuan',
      channelsTitle: 'WhatsApp',
      channelsBody: 'Kanal, penyiapan Meta, dan webhook.',
      openConnect: 'Buka Kanal & Meta',
      agentBridgeTitle: 'Pengaturan agen',
      agentBridgeBody: 'Ubah di Agent Studio.',
      openAgentStudio: 'Buka Agent Studio',
    },
    // TODO(verify): "sekitar 1 jam" = supabase/config.toml jwt_expiry=3600 (akses token tetap sah
    // sampai kedaluwarsa setelah sesi dicabut). Pastikan project Supabase hosted memakai nilai yang
    // sama; bila berbeda, ubah copy ini dan padanannya di account.en.ts.
    security: {
      title: 'Keamanan akun',
      sub: 'Langsung berlaku.',
      sessionError: 'Sesi tidak dapat diperiksa. Muat ulang halaman lalu coba lagi.',
      password: {
        title: 'Kata sandi',
        oauthOnly: 'Anda masuk dengan {provider}. Kelola kata sandi di sana.',
        current: 'Kata sandi saat ini',
        next: 'Kata sandi baru',
        nextHelper: 'Minimal 8 karakter.',
        confirm: 'Ulangi kata sandi baru',
        submit: 'Ubah kata sandi',
        submitting: 'Mengubah kata sandi…',
        wrongCurrent: 'Kata sandi saat ini salah',
        mismatch: 'Belum sama dengan kata sandi baru',
        weak: 'Kata sandi baru belum cukup kuat. Pilih kata sandi lain yang lebih panjang dan sulit ditebak.',
        done: 'Kata sandi berhasil diubah. Perangkat lain telah dikeluarkan.',
        doneDesc: 'Perangkat lain perlu masuk lagi dengan kata sandi baru.',
        doneOthersFailed: 'Kata sandi berhasil diubah, tetapi perangkat lain belum berhasil dikeluarkan. Gunakan "Keluar dari semua perangkat" di bawah.',
      },
      signOutAll: {
        title: 'Keluar dari semua perangkat',
        desc: 'Akhiri sesi di semua perangkat, termasuk perangkat ini.',
        button: 'Keluar dari semua perangkat',
        dialogTitle: 'Keluar dari semua perangkat?',
        dialogDesc: 'Anda akan keluar di perangkat ini dan perangkat lain (dalam sekitar 1 jam).',
        confirm: 'Ya, keluar dari semua',
        failed: 'Belum berhasil keluar dari semua perangkat.',
      },
    },
    danger: {
      title: 'Hapus akun',
      desc: 'Mencatat permintaan penghapusan akun untuk ditindaklanjuti operator (manual di build ini).',
      request: 'Minta penghapusan',
      loading: 'Memeriksa status permintaan penghapusan…',
      loadError: 'Status permintaan penghapusan belum dapat diperiksa. Coba lagi sebelum mengirim permintaan.',
      notOwner: 'Hanya pemilik akun yang dapat meminta penghapusan.',
      status: 'Permintaan dicatat {date} · operator harus memprosesnya secara manual',
      cancelHint: 'Untuk membatalkan atau bertanya tentang permintaan ini, hubungi operator instalasi ini. Lihat {email} untuk langkah manualnya.',
      alt: 'Atau lihat {email} untuk langkah operator.',
      done: 'Permintaan penghapusan akun dicatat.',
      dialog: {
        title: 'Catat permintaan penghapusan akun?',
        desc: 'Tinjau apa yang dilakukan sebelum mengirim.',
        deleted: 'Build self-hosted ini tidak memiliki penghapusan otomatis. Mengirim permintaan ini hanya mencatat entri audit; operator harus menghapus data bisnis secara manual.',
        kept: 'Lihat {link} untuk tabel dan berkas yang menyimpan data, langkah penghapusan manual, dan apa yang harus dihapus operator.',
        keptLink: 'Panduan privasi dan data',
        newTab: '(membuka tab baru)',
        agent: 'Permintaan yang dicatat tidak menghapus data atau menghentikan agen secara otomatis.',
        cancel: 'Untuk membatalkan atau bertanya tentang permintaan ini, hubungi operator instalasi ini; lihat {email}.',
        word: 'HAPUS',
        confirmLabel: 'Ketik {word} untuk konfirmasi',
        confirmError: 'Ketik {word} untuk mengirim permintaan',
        submit: 'Kirim permintaan penghapusan',
        forbidden: 'Hanya pemilik akun yang dapat meminta penghapusan. Permintaan tidak dicatat.',
        unavailable: 'Permintaan belum dapat dicatat karena layanan sedang tidak tersedia. Coba lagi nanti; tidak ada penghapusan otomatis yang dijalankan.',
        uncertain: 'Kami belum dapat memastikan permintaan tercatat. Coba lagi; permintaan yang sama tidak akan tercatat dua kali.',
      },
    },
  },
  integrations: {
    title: 'Integrasi',
    sub: 'Kanal yang dijawab agen dan cara mengujinya.',
    aside: 'Panel pendukung',
    loadError: 'Gagal memuat status integrasi.',
    wa: {
      name: 'WhatsApp',
      connected: 'Nomor bisnis tertaut.',
      disconnected: 'Hubungkan nomor bisnis Anda.',
      cta: 'Kelola WhatsApp',
    },
    webrtc: {
      name: 'Panggilan suara',
      desc: 'Belum tersedia di build ini.',
      badge: 'Belum tersedia',
      cta: 'Uji agen',
    },
    channels: {
      title: 'Kanal aktif',
      sub: 'Hanya kanal terverifikasi yang tampil di sini.',
      waOn: 'WhatsApp, terhubung.',
      waOff: 'WhatsApp, belum terhubung.',
      webrtc: 'Panggilan suara belum tersedia di build ini.',
      channelNames: { whatsapp: 'WhatsApp', messenger: 'Messenger', instagram: 'Instagram' },
      planned: 'Belum tersedia',
      plannedDesc: 'Belum tersedia.',
    },
    next: {
      title: 'Langkah berikutnya',
      desc: 'Perbarui menu, harga, dan jam buka di Pengetahuan agar jawaban agen tetap akurat.',
      cta: 'Cek basis pengetahuan →',
    },
  },
  qr: {
    pageTitle: 'Koneksi WhatsApp',
    pageSub: 'Tautkan nomor WhatsApp bisnis agar agen dapat menjawab pelanggan.',
    connectedTitle: 'WhatsApp terhubung',
    connectedDesc: 'Nomor WhatsApp bisnis Anda tertaut ke Voice Now. Kesiapan agen menjawab tampil di Dashboard.',
    dashboard: 'Ke Dashboard',
    title: 'Scan QR WhatsApp',
    desc: 'Buka WhatsApp di HP → Pengaturan → Perangkat tertaut → Tautkan perangkat → scan QR di bawah. Halaman refresh otomatis tiap 3 detik.',
    alt: 'QR WhatsApp',
    loading: 'Memuat QR…',
    statusLabel: 'Status:',
    refresh: 'Refresh QR',
    note: 'QR refresh ~20 detik oleh WhatsApp Web. Jika kedaluwarsa, tekan Refresh.',
    unlink: 'Untuk memutus, buka WhatsApp di ponsel bisnis → Perangkat Tertaut, lalu keluarkan Voice Now.',
  },
};

/** Kamus auth — ID adalah sumber copy; tipe di file ini yang dijaga parity-nya oleh auth.en.ts. */
export type AuthDict = {
  brand: {
    tagline: string;
    /** Label tombol OAuth, beda antara halaman masuk dan daftar. */
    googleLogin: string;
    googleSignup: string;
    googleRedirecting: string;
    /** Ditampilkan saat provider Google belum diaktifkan di Supabase. */
    googleDisabled: string;
    divider: string;
  };
  /**
   * Baris langkah untuk alur pertama kali (akun → bisnis → WhatsApp). Dipakai
   * /login dan /signup supaya posisi layar terbaca sebagai navigasi, bukan
   * keterangan kecil.
   */
  step: { label: string; trail: string };
  callback: { finishing: string; timeout: string; backToLogin: string };
  login: {
    skipToForm: string;
    asideLabel: string;
    asideHeadline: string;
    features: string[];
    trust: string;
    title: string;
    subtitle: string;
    emailLabel: string;
    emailPlaceholder: string;
    passwordLabel: string;
    loadingAria: string;
    processing: string;
    submit: string;
    forgot: string;
    noAccount: string;
    /** Layar pertama kali: instalasi belum punya pemilik. */
    firstRun: {
      lead: string;
      signInHeading: string;
      signInLead: string;
      footnote: string;
    };
  };
  signup: {
    skipToForm: string;
    asideLabel: string;
    headline: string;
    features: string[];
    title: string;
    subtitle: string;
    nameLabel: string;
    namePlaceholder: string;
    emailLabel: string;
    emailPlaceholder: string;
    emailHint: string;
    passwordLabel: string;
    passwordPlaceholder: string;
    confirmSent: string;
    redirecting: string;
    loadingAria: string;
    processing: string;
    submit: string;
    termsBefore: string;
    termsLink: string;
    termsMiddle: string;
    privacyLink: string;
    termsAfter: string;
    termsRequired: string;
    haveAccount: string;
    /** Install sudah punya bisnis: pendaftaran publik ditutup. */
    closedTitle: string;
    closedBody: string;
    closedDisabledBody: string;
    /** Mode staf/undangan: jelaskan tujuan akun baru. */
    staffNote: string;
    inviteNote: string;
  };
  forgot: {
    title: string;
    subtitle: string;
    /** dipotong dua supaya <strong>{email}</strong> tetap utuh di markup */
    sentBefore: string;
    sentAfter: string;
    backToLogin: string;
    emailLabel: string;
    emailPlaceholder: string;
    processing: string;
    submit: string;
  };
  reset: {
    title: string;
    checking: string;
    done: string;
    signInNow: string;
    invalid: string;
    requestNew: string;
    passwordLabel: string;
    passwordPlaceholder: string;
    processing: string;
    submit: string;
  };
  onboarding: {
    loadingAria: string;
    /** 'Setup agen — {step}/6' */
    title: string;
    stepperLabel: string;
    /** 'Langkah {n}: {label}' */
    stepAria: string;
    /** 'Langkah {n} dari 6' — dipakai stepper ringkas di layar sempit */
    progressLabel: string;
    /** 'Berikutnya: {label}' — langkah yang menunggu setelah langkah aktif */
    nextStep: string;
    /** 'Langkah terakhir' — pengganti nextStep pada langkah 7 */
    lastStep: string;
    steps: Record<number, string>;
  };
};

export const authId: AuthDict = {
  brand: {
    tagline: 'Resepsionis AI WhatsApp',
    googleLogin: 'Masuk dengan Google',
    googleSignup: 'Daftar dengan Google',
    googleRedirecting: 'Mengalihkan ke Google…',
    googleDisabled: 'Masuk dengan Google belum diaktifkan. Coba lagi nanti atau gunakan email.',
    divider: 'atau lanjut dengan email',
  },
  step: {
    label: 'Langkah 1 dari 4',
    trail: 'Akun → Bisnis → Template → AI & WhatsApp',
  },
  callback: {
    finishing: 'Menyelesaikan masuk…',
    timeout: 'Waktu tunggu habis. Silakan coba masuk lagi.',
    backToLogin: 'Kembali ke halaman masuk',
  },
  login: {
    skipToForm: 'Langsung ke form masuk',
    asideLabel: 'Tentang Voice Now',
    asideHeadline: 'Resepsionis WhatsApp Anda, berjalan di infrastruktur sendiri.',
    features: [
      'Agen AI menjawab chat dan voice note WhatsApp bisnis Anda.',
      'Membalas dalam Bahasa Indonesia, English, atau bahasa tamu Anda.',
      'Reservasi tercatat dan diteruskan ke tim Anda dari setiap chat.',
    ],
    trust: 'Apache-2.0, dihosting sendiri',
    title: 'Masuk ke Voice Now',
    subtitle: 'Kelola resepsionis instalasi ini dan percakapan yang sudah ditanganinya.',
    emailLabel: 'Email',
    emailPlaceholder: 'nama@bisnis.com',
    passwordLabel: 'Kata sandi',
    loadingAria: 'Memuat',
    processing: 'Memproses…',
    submit: 'Masuk',
    forgot: 'Lupa password?',
    noAccount: 'Belum punya akun? Daftar',
    firstRun: {
      lead: 'Instalasi ini belum punya akun pemilik.',
      signInHeading: 'Masuk saja',
      signInLead: 'Gunakan akun yang sudah dibuat di instalasi ini.',
      footnote: 'Apache-2.0, dihosting sendiri',
    },
  },
  signup: {
    skipToForm: 'Langsung ke form pendaftaran',
    asideLabel: 'Tentang Voice Now',
    headline: 'Siapkan agen WhatsApp Anda',
    subtitle: 'Buat akun, lalu isi profil bisnis Anda.',
    features: [],
    title: 'Buat akun Voice Now',
    nameLabel: 'Nama Anda',
    namePlaceholder: 'Nama yang ingin kami sapa',
    emailLabel: 'Email kerja',
    emailPlaceholder: 'anda@bisnis.com',
    emailHint: 'Gunakan email yang bisa Anda buka untuk mengonfirmasi akun.',
    passwordLabel: 'Kata sandi',
    passwordPlaceholder: 'Minimal 8 karakter',
    confirmSent: 'Akun dibuat. Cek kotak masuk Anda dan klik tautan konfirmasi untuk mengaktifkan akun.',
    redirecting: 'Akun dibuat. Mengalihkan…',
    loadingAria: 'Memuat',
    processing: 'Memproses…',
    submit: 'Buat akun & lanjut',
    termsBefore: 'Saya menyetujui ',
    termsLink: 'Syarat Layanan',
    termsMiddle: ' dan ',
    privacyLink: 'Kebijakan Privasi',
    termsAfter: '.',
    termsRequired: 'Centang persetujuan Syarat Layanan dan Kebijakan Privasi sebelum membuat akun.',
    haveAccount: 'Sudah punya akun? Masuk',
    closedTitle: 'Pendaftaran ditutup di instalasi ini',
    closedBody: 'Instalasi ini sudah memiliki satu bisnis. Minta pemilik mengirim tautan undangan dari dasbor, lalu buka tautan itu untuk bergabung sebagai staf.',
    closedDisabledBody: 'Pendaftaran publik dinonaktifkan di instalasi ini. Minta tautan undangan dari pemilik bisnis.',
    staffNote: 'Instalasi ini sudah memiliki satu bisnis. Akun baru Anda akan bergabung sebagai staf.',
    inviteNote: 'Anda menerima undangan. Buat akun dengan alamat email yang diundang.',
  },
  forgot: {
    title: 'Lupa kata sandi?',
    subtitle: 'Masukkan email bisnis Anda — kami kirim tautan untuk membuat kata sandi baru.',
    sentBefore: 'Tautan reset sudah dikirim ke ',
    sentAfter: '. Cek kotak masuk (dan folder spam) lalu ikuti tautannya.',
    backToLogin: 'Kembali ke halaman masuk',
    emailLabel: 'Email',
    emailPlaceholder: 'nama@bisnis.com',
    processing: 'Memproses…',
    submit: 'Kirim tautan reset',
  },
  reset: {
    title: 'Buat kata sandi baru',
    checking: 'Memeriksa tautan…',
    done: 'Kata sandi berhasil diubah. Silakan masuk dengan kata sandi baru Anda.',
    signInNow: 'Masuk sekarang',
    invalid: 'Tautan reset tidak valid atau sudah kedaluwarsa. Minta tautan baru lewat halaman lupa password.',
    requestNew: 'Minta tautan baru',
    passwordLabel: 'Kata sandi baru',
    passwordPlaceholder: 'Minimal 8 karakter',
    processing: 'Memproses…',
    submit: 'Simpan kata sandi baru',
  },
  onboarding: {
    loadingAria: 'Memuat',
    title: 'Setup agen — {step}/6',
    stepperLabel: 'Langkah setup',
    stepAria: 'Langkah {n}: {label}',
    progressLabel: 'Langkah {n} dari 6',
    nextStep: 'Berikutnya: {label}',
    lastStep: 'Langkah terakhir',
    steps: {
      1: 'Profil bisnis',
      2: 'Konfigurasi agen',
      3: 'Basis pengetahuan',
      4: 'Uji panggilan',
      5: 'Terbitkan agen',
      6: 'Hubungkan WhatsApp',
    },
  },
};

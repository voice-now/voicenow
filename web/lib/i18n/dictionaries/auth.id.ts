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
  callback: { finishing: string; timeout: string; backToLogin: string };
  login: {
    skipToForm: string;
    asideLabel: string;
    quote: string;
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
    /** 'Setup agen — {step}/7' */
    title: string;
    stepperLabel: string;
    /** 'Langkah {n}: {label}' */
    stepAria: string;
    /** 'Langkah {n} dari 7' — dipakai stepper ringkas di layar sempit */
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
    tagline: 'AI Calls for Your Business',
    googleLogin: 'Masuk dengan Google',
    googleSignup: 'Daftar dengan Google',
    googleRedirecting: 'Mengalihkan ke Google…',
    googleDisabled: 'Masuk dengan Google belum diaktifkan. Coba lagi nanti atau gunakan email.',
    divider: 'atau lanjut dengan email',
  },
  callback: {
    finishing: 'Menyelesaikan masuk…',
    timeout: 'Waktu tunggu habis. Silakan coba masuk lagi.',
    backToLogin: 'Kembali ke halaman masuk',
  },
  login: {
    skipToForm: 'Langsung ke form masuk',
    asideLabel: 'Tentang Voice Now',
    quote: '“Agen saya siap menerima panggilan 24/7, bahkan saat saya sedang sibuk melayani tamu.”',
    features: [
      'Agen AI menjawab panggilan WhatsApp bisnis Anda dalam hitungan detik.',
      'Otomatis mendeteksi Bahasa Indonesia, English, dan bahasa tamu lainnya.',
      'Reservasi tertangkap rapi — siapa pun yang menelepon, kapan pun.',
    ],
    trust: 'Dipercaya oleh restoran, villa, klinik, dan spa di Indonesia.',
    title: 'Masuk ke Voice Now',
    subtitle: 'Kelola agen AI dan pantau panggilan bisnis Anda dari satu tempat.',
    emailLabel: 'Email',
    emailPlaceholder: 'nama@bisnis.com',
    passwordLabel: 'Kata sandi',
    loadingAria: 'Memuat',
    processing: 'Memproses…',
    submit: 'Masuk',
    forgot: 'Lupa password?',
    noAccount: 'Belum punya akun? Daftar',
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
    title: 'Setup agen — {step}/7',
    stepperLabel: 'Langkah setup',
    stepAria: 'Langkah {n}: {label}',
    progressLabel: 'Langkah {n} dari 7',
    nextStep: 'Berikutnya: {label}',
    lastStep: 'Langkah terakhir',
    steps: {
      1: 'Profil bisnis',
      2: 'Konfigurasi agen',
      3: 'Basis pengetahuan',
      4: 'Persona & suara',
      5: 'Uji panggilan',
      6: 'Terbitkan agen',
      7: 'Hubungkan WhatsApp',
    },
  },
};

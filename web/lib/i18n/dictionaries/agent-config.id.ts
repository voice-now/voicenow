/**
 * Kamus agentConfig — ID adalah sumber copy; tipe di file ini yang dijaga
 * parity-nya oleh agent-config.en.ts.
 *
 * Halaman `agents/config` adalah dua kolom: naskah di kiri, setelan di kanan.
 * Hint hanya ada di tempat yang memang tidak jelas dari labelnya.
 */
export type AgentConfigDict = {
  header: { dirty: string; publish: string; publishing: string; discard: string; discardConfirm: string };
  empty: { noTenant: string; loadError: string };
  prompt: {
    systemPrompt: string;
    systemPromptHint: string;
    firstMessage: string;
    firstMessageHint: string;
    variableHint: string;
    insertVariable: string;
  };
  voice: {
    modeTitle: string;
    modes: { ramah: string; profesional: string; santai: string };
    modeHint: string;
    voicesTitle: string;
    primary: string;
    chooseVoice: string;
    voiceHint: string;
    voiceEmpty: string;
    languageTitle: string;
    defaultBadge: string;
    languageOptions: { id: string; en: string; auto: string };
    languageHint: string;
    registerTitle: string;
    registers: { kak: string; netral: string; profesional: string; bapak_ibu: string };
    modelTitle: string;
    modelManaged: string;
  };
  behavior: { title: string; name: string; phone: string; pax: string };
  preview: { title: string; noVoice: string };
  template: {
    title: string;
    businessTypeLabel: string;
    businessTypeEmpty: string;
    changeBusinessType: string;
    applyTitle: string;
    applyBody: string;
    applyCta: string;
    applyConfirmTitle: string;
    applyConfirmBody: string;
    applyConfirmOk: string;
    applyConfirmCancel: string;
  };
  footer: { seeInstructions: string; instructionsTitle: string; instructionsEmpty: string };
  toast: { published: string; rejected422: string; publishFailed: string };
};

export const agentConfigId: AgentConfigDict = {
  header: {
    dirty: 'Perubahan belum terbit',
    publish: 'Terbitkan perubahan',
    publishing: 'Menerbitkan…',
    discard: 'Buang perubahan',
    discardConfirm: 'Buang perubahan yang belum disimpan?',
  },
  empty: {
    noTenant: 'Belum ada bisnis di akun ini. Buat bisnis lewat onboarding sebelum mengatur agen.',
    loadError: 'Konfigurasi agen tidak tersedia. Periksa koneksi API lalu muat ulang halaman.',
  },
  prompt: {
    systemPrompt: 'System prompt',
    systemPromptHint: 'Dibaca agen pada setiap percakapan: siapa dirinya dan bagaimana ia menjawab.',
    firstMessage: 'Pesan pertama',
    firstMessageHint: 'Kalimat pertama yang didengar pelanggan.',
    variableHint: 'Pakai {agent_name} untuk menyapa dengan nama agen.',
    insertVariable: 'Sisipkan {agent_name}',
  },
  voice: {
    modeTitle: 'Mode suara',
    modes: { ramah: 'Ramah', profesional: 'Profesional', santai: 'Santai' },
    modeHint: 'Nada suara agen saat menelepon.',
    voicesTitle: 'Suara',
    primary: 'Utama',
    chooseVoice: 'Pilih suara',
    voiceHint: 'Suara berasal dari penyedia suara instalasi ini.',
    voiceEmpty: 'Penyedia tidak membuka katalog suara; suara agen diatur oleh instalasi ini.',
    languageTitle: 'Bahasa',
    defaultBadge: 'Bawaan',
    languageOptions: { id: 'Bahasa Indonesia', en: 'Bahasa Inggris', auto: 'Otomatis' },
    languageHint: 'Otomatis mengikuti bahasa pelanggan.',
    registerTitle: 'Sapaan pelanggan',
    registers: { kak: 'Kak', netral: 'Netral', profesional: 'Profesional', bapak_ibu: 'Bapak/Ibu' },
    modelTitle: 'Model',
    modelManaged: 'Diatur oleh instalasi ini',
  },
  behavior: {
    title: 'Perilaku agen',
    name: 'Nama pelanggan',
    phone: 'Nomor telepon',
    pax: 'Jumlah tamu / tanggal',
  },
  preview: { title: 'Pratinjau', noVoice: 'Belum ada suara dipilih' },
  template: {
    title: 'Template agen',
    businessTypeLabel: 'Jenis bisnis',
    businessTypeEmpty: 'Belum diatur',
    changeBusinessType: 'Ubah di Pengaturan',
    applyTitle: 'Terapkan template',
    applyBody: 'Menerapkan template mengganti alur saat ini. Data bisnis dan Pengetahuan tidak tersentuh.',
    applyCta: 'Terapkan template',
    applyConfirmTitle: 'Ganti alur dengan template ini?',
    applyConfirmBody: 'Alur saat ini akan diganti dan tidak bisa dikembalikan. Simpan dulu yang ingin dipertahankan.',
    applyConfirmOk: 'Ya, terapkan',
    applyConfirmCancel: 'Batal',
  },
  footer: {
    seeInstructions: 'Lihat instruksi',
    instructionsTitle: 'Instruksi yang dibaca agen',
    instructionsEmpty: 'Belum ada instruksi yang bisa ditampilkan.',
  },
  toast: {
    published: 'Perubahan terbit. Agen memakai konfigurasi terbaru.',
    rejected422: 'Draf belum bisa disimpan. Periksa kolom yang ditandai lalu coba lagi.',
    publishFailed: 'Perubahan gagal diterbitkan.',
  },
};

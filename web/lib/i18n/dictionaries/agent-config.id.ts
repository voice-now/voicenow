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
  providers: {
    title: string;
    description: string;
    chatTitle: string;
    chatDescription: string;
    liveCallsTitle: string;
    liveCallsDescription: string;
    callEntryFailClosed: string;
    voiceNotesSeparate: string;
    realtimePath: string;
    realtimeDescription: string;
    cascadePath: string;
    cascadeDescription: string;
    llm: string;
    stt: string;
    tts: string;
    realtime: string;
    configured: string;
    notConfigured: string;
    adaptersConfigured: string;
    adaptersMissing: string;
    callsSupported: string;
    callsUnsupported: string;
    tested: string;
    notTested: string;
    availableForCalls: string;
    unavailableForCalls: string;
    catalogNotChecked: string;
    inferenceNotTested: string;
    blocker: string;
    mediaBridgeUnavailable: string;
    adapterMissing: string;
    missingLegs: string;
    setHint: string;
    statusUnavailable: string;
    liveCallsUnavailable: string;
  };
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
  providers: {
    title: 'Penyedia model',
    description: 'Inventaris dari server. Konfigurasi bukan uji panggilan langsung atau inferensi.',
    chatTitle: 'Chat',
    chatDescription: 'Balasan teks memakai model bahasa yang terpasang.',
    liveCallsTitle: 'Panggilan langsung',
    liveCallsDescription:
      'Panggilan langsung membutuhkan media bridge. Adaptor yang terpasang belum berarti panggilan tersedia.',
    callEntryFailClosed:
      'Panggilan masuk disimpan sebagai tiket panggilan terlewat. Penangan audio belum terpasang.',
    voiceNotesSeparate:
      'Catatan suara memakai jalur STT → LLM → TTS terpisah dan tidak menangani panggilan langsung.',
    realtimePath: 'Realtime · suara ke suara',
    realtimeDescription: 'Satu penyedia realtime menangani audio masuk dan keluar.',
    cascadePath: 'STT → LLM → TTS',
    cascadeDescription: 'Tiga leg terpisah berjalan berurutan.',
    llm: 'Model bahasa',
    stt: 'Suara ke teks',
    tts: 'Teks ke suara',
    realtime: 'Penyedia realtime',
    configured: 'Terpasang',
    notConfigured: 'Belum terpasang',
    adaptersConfigured: 'Adaptor terpasang',
    adaptersMissing: 'Adaptor belum lengkap',
    callsSupported: 'Panggilan didukung',
    callsUnsupported: 'Panggilan belum didukung',
    tested: 'Sudah diuji',
    notTested: 'Belum diuji',
    availableForCalls: 'Tersedia untuk panggilan langsung',
    unavailableForCalls: 'Belum tersedia untuk panggilan langsung',
    catalogNotChecked: 'Katalog belum diperiksa',
    inferenceNotTested: 'Inferensi belum diuji',
    blocker: 'Penghambat',
    mediaBridgeUnavailable: 'Media bridge belum diimplementasikan',
    adapterMissing: 'Konfigurasi adaptor belum lengkap',
    missingLegs: 'Leg yang hilang',
    setHint: 'Atur',
    statusUnavailable: 'Status penyedia tidak tersedia. Periksa koneksi API dan sesi masuk Anda.',
    liveCallsUnavailable: 'Diagnostik panggilan langsung tidak tersedia.',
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

/** Kamus onboarding — ID adalah sumber copy; tipe di file ini yang dijaga parity-nya oleh onboarding.en.ts. */
/** Copy for the one-paste WhatsApp wizard and the first-run banner. */
export type OnboardingWizardDict = {
  title: string;
  lead: string;
  stepOf: string;
  steps: {
    appCheck: string;
    values: string;
    waba: string;
    link: string;
    webhook: string;
    number: string;
    proof: string;
  };
  stateDone: string;
  stateCurrent: string;
  stateBlocked: string;
  loading: string;
  loadFailed: string;
  retry: string;
  later: string;
  back: string;
  verifiedTitle: string;
  verifiedBody: string;
  verifiedCta: string;
  intro: {
    title: string;
    yes: string;
    no: string;
    oneThing: string;
  };
  checklist: {
    title: string;
    items: {
            title: string;
            body: string;
            action: string;
            href: string;
          }[];
    done: string;
  };
  values: {
    title: string;
    lead: string;
    appId: string;
    appIdHint: string;
    appIdLink: string;
    appSecret: string;
    appSecretHint: string;
    appSecretLink: string;
    token: string;
    tokenHint: string;
    tokenLink: string;
    submit: string;
    saving: string;
    success: string;
    invalidAppId: string;
    invalidSecret: string;
    invalidToken: string;
    failed: string;
    expiringTitle: string;
    expiringBody: string;
    expiringLink: string;
    permanent: string;
    continueAnyway: string;
  };
  account: {
    title: string;
    lead: string;
    loading: string;
    foundTitle: string;
    emptyTitle: string;
    emptyBody: string;
    manualLabel: string;
    manualHint: string;
    openManager: string;
    phoneLabel: string;
    phoneHint: string;
    findWithNumber: string;
    submit: string;
    saving: string;
    failed: string;
    notOnAccount: string;
  };
  link: {
    title: string;
    lead: string;
    submit: string;
    saving: string;
    success: string;
    failed: string;
    wrongApp: string;
  };
  webhook: {
    title: string;
    lead: string;
    checkNow: string;
    checking: string;
    okTitle: string;
    okBody: string;
    submit: string;
    saving: string;
    success: string;
    blockedTitle: string;
    blockedBody: string;
    emptyBody: string;
    localBody: string;
    notHttpsBody: string;
    unreachableBody: string;
    rejectedBody: string;
    wrongAnswerBody: string;
    cloudflaredTitle: string;
    cloudflaredBody: string;
    cloudflaredCommand: string;
    tailscaleTitle: string;
    tailscaleBody: string;
    tailscaleCommand: string;
    afterTitle: string;
    afterBody: string;
    skip: string;
    skipHint: string;
    verifyToken: string;
    callbackUrl: string;
    copy: string;
    copied: string;
    badge: string;
  };
  number: {
    title: string;
    lead: string;
    pinLabel: string;
    pinHint: string;
    submit: string;
    saving: string;
    success: string;
    failed: string;
    invalidPin: string;
  };
  proof: {
    title: string;
    lead: string;
    waiting: string;
    waitingBody: string;
    received: string;
    receivedBody: string;
    replied: string;
    repliedBody: string;
    openInbox: string;
    openDashboard: string;
    failed: string;
  };
  status: {
    title: string;
    connected: string;
    notConnected: string;
    tokenExpiring: string;
    expiresAt: string;
    neverExpires: string;
    connect: string;
    disconnect: string;
    open: string;
    waba: string;
    phone: string;
    publicUrlMissing: string;
    disconnectConfirm: string;
    disconnectYes: string;
    disconnectNo: string;
    loadFailed: string;
    retry: string;
  };
  banner: {
    title: string;
    action: string;
    checks: {
      database: string;
      model: string;
      containers: string;
    };
    ok: string;
    missing: string;
    unknown: string;
    /** Fakta mesin di balik strip kesiapan: dibuka hanya saat diminta. */
    technical: {
      summary: string;
      provider: string;
      readFrom: string;
    };
    loading: string;
    failed: string;
  };
};

export type OnboardingDict = {
  /** Halaman /connect — persetujuan lalu Meta Embedded Signup, satu arah. */
  connect: {
    title: string;
    leadConsent: string;
    leadMeta: string;
    leadConnected: string;
    loading: string;
    gateError: string;
    noTenant: string;
    startSetup: string;
    statusUnavailable: string;
    connectedTitle: string;
    connectedBody: string;
    chatOnly: string;
    callingNotAvailable: string;
    callingEnabled: string;
    openDashboard: string;
    stepsTitle: string;
    stepConsent: string;
    stepMeta: string;
    stepDone: string;
    help: string;
    helpLink: string;
  };
  /** Alur /start (Fase 0): tiga layar sebelum console terbuka. */
  start: {
    step1: string;
    stepConsent: string;
    stepTemplate: string;
    businessTitle: string;
    changeLater: string;
    next: string;
    saving: string;
    error: string;
    consentTitle: string;
    consentBack: string;
    consentAgree: string;
    consentAgreeTest: string;
    consentSaving: string;
    consentError: string;
    step2: string;
    voiceTitle: string;
    voiceLead: string;
    back: string;
    listen: string;
    voiceRequired: string;
    previewFailed: string;
    loadingVoices: string;
    showAll: string;
    showFewer: string;
    step3: string;
    previewTitle: string;
    previewLead: string;
    consentAgreeVoice: string;
    previewCallAction: string;
    previewCallStart: string;
    previewCallConsentLead: string;
    previewCallPublishLead: string;
    previewCallPublish: string;
    previewCallPublishError: string;
    previewCallUnavailable: string;
    stepModel: string;
    redirectTitle: string;
    redirectLead: string;
    modelTitle: string;
    modelProviderLabel: string;
    modelProviders: {
      bundled: { name: string; desc: string };
      openai: { name: string; desc: string };
      anthropic: { name: string; desc: string };
      gemini: { name: string; desc: string };
      opencode_go: { name: string; desc: string };
      kimi_coding: { name: string; desc: string };
      kimi_api: { name: string; desc: string };
      minimax: { name: string; desc: string };
      qwen: { name: string; desc: string };
      deepseek: { name: string; desc: string };
      custom_openai: { name: string; desc: string };
      custom_anthropic: { name: string; desc: string };
    };
    modelLabel: string;
    modelNotSet: string;
    modelHelp: string;
    modelKeyLabel: string;
    modelKeyHelp: string;
    modelKeySaved: string;
    modelSave: string;
    modelSaving: string;
    modelSkip: string;
    modelSkipNote: string;
    modelChecked: string;
    modelLoading: string;
    modelLoadFailed: string;
    modelRetry: string;
    modelNoProviders: string;
    modelManagedTitle: string;
    modelManagedLead: string;
    modelManagedSettingsLead: string;
    modelManagedContinue: string;
    modelContinue: string;
    modelChange: string;
    modelCancel: string;
    modelReadyLead: string;
    modelTest: string;
    modelTesting: string;
    modelTestOk: string;
    modelTestFailed: string;
    modelSaveSettings: string;
    modelSaved: string;
    modelSources: string;
    modelRemoteDisclosure: string;
    modelSourceLabel: string;
    modelSourceOperator: string;
    modelSourceSaved: string;
    modelSourceBundled: string;
    modelSourceNone: string;
    modelStateVerified: string;
    modelStateNotConfigured: string;
    modelStateUnreachable: string;
    modelStateLoading: string;
    modelStateInvalidKey: string;
    modelStateModelMissing: string;
    modelReadOnly: string;
    modelError: string;
    modelErrorInvalidKey: string;
    modelErrorKeyRequired: string;
    modelErrorModel: string;
    modelErrorUnreachable: string;
    modelErrorOperator: string;
    modelErrorStorage: string;
    modelErrorRateLimited: string;
    /** Wizard 3 sub-langkah untuk /start/model: provider, Voice Call, MCP. */
    modelWizard: {
      title: string;
      eyebrow: string;
      substeps: { provider: string; voice: string; mcp: string };
      substepsLabel: string;
      backTemplate: string;
      backStep: string;
      skip: string;
      nextVoice: string;
      nextMcp: string;
      finish: string;
      saving: string;
      loading: string;
      loadFailed: string;
      retry: string;
      operatorBadge: string;
      operatorLead: string;
      saveFailed: string;
      providers: {
        openai: { name: string; sub: string };
        claude: { name: string; sub: string };
        gemini: { name: string; sub: string };
        opencode: { name: string; sub: string };
        kimi: { name: string; sub: string };
        minimax: { name: string; sub: string };
        qwen: { name: string; sub: string };
        deepseek: { name: string; sub: string };
        other: { name: string; sub: string };
      };
      destinations: {
        openai: string;
        anthropic: string;
        gemini: string;
        opencode_go: string;
        kimi_coding: string;
        kimi_api: string;
        minimax: string;
        qwen: string;
        deepseek: string;
        custom_openai: string;
        custom_anthropic: string;
        bundled_ollama: string;
      };
      provider: {
        groupLabel: string;
        modelPlaceholder: string;
        modelSearchPlaceholder: string;
        modelUseCustom: string;
        baseUrlLabel: string;
        fetch: string;
        fetchShort: string;
        fetching: string;
        fetchOk: string;
        fetchEmpty: string;
        fetchFailed: string;
        show: string;
        hide: string;
        verified: string;
        notVerified: string;
        localTitle: string;
        localLead: string;
      };
      voice: {
        choiceLabel: string;
        callsUnavailableNote: string;
        offTitle: string;
        offDesc: string;
        onTitle: string;
        onDesc: string;
        reuse: string;
        s2s: string;
        cascade: string;
        textOnly: string;
        engineLabel: string;
        modelLabel: string;
        voiceLabel: string;
        sttModelLabel: string;
        ttsModelLabel: string;
        keyHint: string;
        storageNote: string;
      };
      engines: {
        local_whisper_kokoro: { name: string; sub: string };
        openai_realtime: { name: string; sub: string };
        gemini_live: { name: string; sub: string };
        qwen_realtime: { name: string; sub: string };
        minimax_tts: { name: string; sub: string };
      };
      mcp: {
        ariaLabel: string;
        promptHeading: string;
        copyPrompt: string;
        copiedPrompt: string;
        blockHarness: string;
        tokenGenerating: string;
        tokenReady: string;
        readOnly: string;
        createToken: string;
        createNewToken: string;
        matchesLlm: string;
        harnessUniversal: string;
        harnessGeminiCli: string;
        harnessOpenCode: string;
        metaTrustedHint: string;
        voiceNowOnlyHint: string;
        scopeFallback: string;
        loading: string;
        loadFailed: string;
        ownerOnly: string;
        unavailable: string;
        openSettings: string;
        retry: string;
        createFailed: string;
        copyFailed: string;
        tokenOnce: string;
        promptLocalHint: string;
        promptSetupIntro: string;
        promptServersHeading: string;
        promptRestartNote: string;
        promptActionsHeading: string;
        promptBrowserHeading: string;
        promptBrowserNote: string;
      };
    };
    /** MCP client setup: one VoiceNow server plus the two Meta-hosted servers. */
    mcp: {
      title: string;
      loading: string;
      endpointLabel: string;
      copy: string;
      copied: string;
      copyFailed: string;
      createReadOnly: string;
      createSetup: string;
      creating: string;
      readOnlyExpiry: string;
      tokenOnce: string;
      copyToken: string;
      revoke: string;
      openSettings: string;
      unavailable: string;
      ownerOnly: string;
      loadFailed: string;
      createFailed: string;
      retry: string;
      tokenName: string;
      setupTokenName: string;
      scopeTitle: string;
      scopeRead: string;
      scopeReadDesc: string;
      scopeSetup: string;
      scopeSetupDesc: string;
      scopeUnavailable: string;
      snippetsTitle: string;
      clientClaudeCode: string;
      clientClaudeDesktop: string;
      clientCodex: string;
      clientCursor: string;
      copySnippet: string;
      promptTitle: string;
      promptLead: string;
      copyPrompt: string;
      prompt: string;
      publicWebhookNote: string;
    };
    /** Multi-role voice credentials, saved through /api/model/voice/save. */
    voice: {
      title: string;
      loading: string;
      loadFailed: string;
      retry: string;
      storageMissing: string;
      notesTitle: string;
      callsTitle: string;
      active: string;
      ready: string;
      off: string;
      notesToggle: string;
      whatsappCall: string;
      webCall: string;
      architecture: string;
      cascade: string;
      speechToSpeech: string;
      provider: string;
      model: string;
      voiceLabel: string;
      apiKey: string;
      keySaved: string;
      chatModel: string;
      custom: string;
      stt: string;
      tts: string;
      llm: string;
      saveNotes: string;
      saveCalls: string;
      saving: string;
      saved: string;
      saveFailed: string;
      select: string;
      transportPending: string;
      transportReady: string;
      transportOff: string;
    };
    whatsappTitle: string;
    setupTitle: string;
    setupFeatures: string[];
    loadingDraft: string;
    draftUnavailable: string;
    draftMissing: string;
    retry: string;
    templateTitle: string;
    loadingTemplates: string;
    templatesUnavailable: string;
    templatesEmpty: string;
    templatePhone: string;
    templatePhoneRequired: string;
    templatePhoneInvalid: string;
    templateSavedWithNotes: string;
    templateContinue: string;
    voicesUnavailable: string;
    voicesEmpty: string;
    voiceLater: string;
    previewQuestion: string;
    previewExample: string;
    previewTry: string;
    previewSpeaker: string;
    previewError: string;
    previewSkip: string;
    templateOptions: Record<'receptionist' | 'support' | 'sales' | 'blank', { name: string; desc: string }>;
  };
  /** Milik shell wizard: dipakai lebih dari satu step (tombol + error bersama). */
  nav: { saveNext: string; tenantNotFound: string; logout: string; loggingOut: string; logoutFailed: string };
  business: {
    nameLabel: string;
    namePlaceholder: string;
    nameRequired: string;
    verticalLabel: string;
    verticalRequired: string;
    /** key = VERTICALS id yang dikirim ke kolom tenants.vertical — jangan diterjemahkan. */
    verticals: Record<'villa' | 'restaurant' | 'clinic' | 'retail' | 'properti' | 'logistik', { label: string; desc: string }>;
    /** Temuan uji 20 Sep #1: template alur TIDAK dipilih ulang — mengikuti jenis bisnis. */
    flowNote: string;
    cityLabel: string;
    cityPlaceholder: string;
    cityHint: string;
    region: {
      province: string;
      city: string;
      optional: string;
      chooseProvince: string;
      chooseCity: string;
      cityNeedProvince: string;
      pickProvince: string;
      pickCity: string;
      searchProvince: string;
      searchCity: string;
      provinceList: string;
      cityList: string;
      provinceCount: string;
      cityCount: string;
      noResult: string;
      leaveEmpty: string;
      clear: string;
    };
    zoneLabel: string;
    zoneHint: string;
    locationMapTitle: string;
    extraToggle: string;
    greetingSample: string;
    /** FX-05: register sapaan — nilai = ADDRESS_REGISTERS backend, jangan diterjemahkan. */
    registerLabel: string;
    registers: Record<'profesional' | 'netral' | 'bapak_ibu' | 'kak', { label: string; desc: string }>;
    registerHint: string;
    /** TRL-05: nomor WhatsApp admin — opsional, disimpan ternormalisasi ke profiles.phone. */
    phoneLabel: string;
    phoneOptional: string;
    phonePlaceholder: string;
    phoneHint: string;
    phoneInvalid: string;
    /** Bahasa default agen — disimpan ke agent_config.language, menentukan bahasa greeting. */
    languageLabel: string;
    languageHint: string;
    languageIdDesc: string;
    languageEnDesc: string;
    languageAutoNote: string;
  };
  /** Field jam operasional (hours-field.tsx) — dipakai langkah profil bisnis & basis pengetahuan. */
  hours: {
    open: string;
    close: string;
    zone: string;
    days: string;
    /** Urutan = DAY_NAMES di lib/business-hours.ts (Senin…Minggu); nilai tersimpan tetap Indonesia. */
    dayShort: string[];
    dayFull: string[];
    incomplete: string;
    segmentIncomplete: string;
    segmentRange: string;
    noDays: string;
    hoursMode: string;
    scheduled: string;
    always: string;
    hourUnit: string;
    minuteUnit: string;
    typeHint: string;
    sameTime: string;
    everyDay: string;
    weekdays: string;
    customDays: string;
    answerPreview: string;
  };
  persona: {
    accentId: string;
    accentEn: string;
    title: string;
    sub: string;
    listen: string;
    listening: string;
    selected: string;
    none: string;
    loadFailed: string;
    previewFailed: string;
    /** Badge saat persona tak mendukung bahasa default tenant — preview memakai native_locale. */
    fallbackTag: string;
    showAll: string;
    showRec: string;
    pickHint: string;
    required: string;
  };
  knowledge: {
    sections: { hours: string; services: string; booking: string; documents: string; label: string };
    serviceOptions: Record<'villa' | 'restaurant' | 'clinic' | 'retail' | 'properti' | 'logistik', string[]>;
    servicesAnswer: string;
    servicesEmpty: string;
    bookingAnswers: Record<'capture' | 'chat' | 'info', string>;
    basicTitle: string;
    hoursLabel: string;
    descLabel: string;
    descPlaceholder: string;
    descHint: string;
    servicesLabel: string;
    servicesPlaceholder: string;
    docsTitle: string;
    docsHint: string;
    titleLabel: string;
    titlePlaceholder: string;
    fileLabel: string;
    urlLabel: string;
    pasteLabel: string;
    pastePlaceholder: string;
    errNone: string;
    errFileTooLarge: string;
    errPasteTooLarge: string;
    errList: string;
    errUnreadable: string;
    uploading: string;
    processing: string;
    upload: string;
    listTitle: string;
    refresh: string;
    empty: string;
    /** {chunks} · {status} */
    docMeta: string;
    skip: string;
    softRequireWarning: string;
    optional: string;
    guideHoursTitle: string;
    guideServicesTitle: string;
    guideServicesNote: string;
    guideServicesAnswer: string;
    servicesExtraLabel: string;
    guideBookingTitle: string;
    guideBookingAnswer: string;
    bookingModes: Record<'capture' | 'chat' | 'info', { label: string; desc: string }>;
  };
  publish: {
    /** Strip ringkas (bukan kartu) — Bisnis · Template · Persona. */
    summaryTitle: string;
    summaryBiz: string;
    summaryTemplate: string;
    summaryVoice: string;
    summaryLanguage: string;
    /** TRL-03: tidak ada pemilih paket di onboarding — trial otomatis, paket dipilih
     *  nanti di /billing dari pemakaian nyata (docs/14 §1 baris 3b, 2026-09-23). */
    headline: string;
    sub: string;
    todayLabel: string;
    todayValue: string;
    /** Jam trial mulai saat nomor WhatsApp tersambung lewat Meta; tidak ada tagihan otomatis. */
    /** Tautan sekunder halus ke /billing (bukan pemilih paket). */
    submit: string;
    submitting: string;
    toDashboard: string;
    /** key = kode kegagalan (status HTTP / pola detail backend), bukan teks mentah. */
    error: {
      activation: string;
      sessionExpired: string;
      /** {pos} */
      slugInvalid: string;
      publishFailed: string;
      tenantMissing: string;
      /** FU01-A: server menolak publish — consent tak sah untuk versi berlaku (langkah 5). */
      consentStale: string;
      /** LF-084: Terbitkan diklik sebelum ketentuan dibaca sampai akhir dan dicentang. */
      consentMissing: string;
      /** Review 4 Nov: checkbox locked because the policy text could not be loaded. */
      consentPolicyUnavailable: string;
      /** FU01-A: server menolak provisioning — consent perlu diulang (langkah 6). */
      consentRequired: string;
    };
  };
  testCall: {
    /** {remaining} */
    remaining: string;
    noPersona: string;
    limitReachedErr: string;
    stateTimeout: string;
    stateConnecting: string;
    stateConnected: string;
    stateEnded: string;
    /** Orb = tombol panggil (pola hero — temuan uji 20 Sep #3). */
    tapToTalk: string;
    tapToTalkAgain: string;
    mute: string;
    unmute: string;
    start: string;
    limitReached: string;
    hangup: string;
    maxDuration: string;
    emptyTitle: string;
    /** {remaining} */
    emptyHint: string;
    tryLabel: string;
    tryHours: string;
    tryServices: string;
    tryBooking: string;
  };
  whatsapp: {
    /** Banner "agen diterbitkan" — hanya tampil di langkah terakhir. */
    publishedStrong: string;
    publishedRest: string;
    /** D-24: langkah ini 100% Meta Embedded Signup — tidak ada QR. */
    title: string;
    lead: string;
    statusLabel: string;
    statusChecking: string;
    statusWaiting: string;
    statusConnected: string;
    statusUnavailable: string;
    successTitle: string;
    /** Body layar sukses; placeholder {name} = nama bisnis. */
    successBody: string;
    laterLink: string;
    whyTitle: string;
    why1: string;
    why2: string;
    why3: string;
  };
  consent: {
    title: string;
    intro: string;
    s1Title: string; s1a: string; s1b: string;
    s2Title: string; s2a: string; s2b: string;
    s3Title: string; s3a: string; s3b: string;
    s4Title: string; s4a: string; s4b: string;
    inboxTitle: string; inboxDisclosure: string;
    contactTitle: string; contactA: string;
    scrollboxAria: string;
    scrollDown: string;
    readingProgress: string;
    lockHintScroll: string;
    lockHintReady: string;
    checkboxLabel: string;
    saveError: string;
    reread: string;
  };
  wizard: OnboardingWizardDict;
};

export const onboardingId: OnboardingDict = {
  connect: {
    title: 'Hubungkan WhatsApp',
    leadConsent: 'Tinjau ketentuan dan terbitkan draf sebelum menghubungkan WhatsApp.',
    leadMeta: 'Lanjutkan pendaftaran resmi Meta di bawah. Setelah tersambung, agen langsung menerima panggilan dan chat.',
    leadConnected: 'Nomor WhatsApp Anda sudah terhubung. Agen siap menerima panggilan.',
    loading: 'Memeriksa status koneksi…',
    gateError: 'Akses ruang kerja belum bisa diperiksa. Tidak ada yang berubah; coba lagi.',
    noTenant: 'Belum ada bisnis untuk dihubungkan.',
    startSetup: 'Mulai dari nama bisnis',
    statusUnavailable: 'Tautan WhatsApp belum dapat diperiksa.',
    connectedTitle: 'WhatsApp telah tertaut',
    connectedBody: 'Periksa ketersediaan panggilan dari dashboard.',
    chatOnly: 'Coexistence tertaut untuk chat. Panggilan AI tidak tersedia pada mode ini.',
    callingNotAvailable: 'WhatsApp Calling tidak tersedia untuk nomor ini.',
    callingEnabled: 'Izin Calling aktif di Meta, tetapi panggilan suara langsung belum tersedia di build ini.',
    openDashboard: 'Buka dashboard',
    stepsTitle: 'Yang akan terjadi',
    stepConsent: 'Anda menyetujui ketentuan dan menerbitkan agen',
    stepMeta: 'Hubungkan nomor lewat pendaftaran resmi Meta',
    stepDone: 'Agen mulai menerima panggilan',
    help: 'Pendaftaran Meta terputus di tengah jalan? Panduan per langkah tersedia.',
    helpLink: 'Panduan koneksi WhatsApp',
  },
  start: {
    setupTitle: 'Panggilan pelanggan, selalu ada yang menjawab.',
    setupFeatures: ['Self-hosted, kunci API milik Anda sendiri', 'Lisensi Apache-2.0, tanpa vendor lock-in', 'Berjalan di infrastruktur Anda'],
    loadingDraft: 'Memuat pengaturan Anda…',
    draftUnavailable: 'Pengaturan Anda belum dapat dimuat.',
    draftMissing: 'Isi informasi bisnis untuk melanjutkan.',
    retry: 'Coba lagi',
    templateTitle: 'Pilih template agen',
    loadingTemplates: 'Memuat template…',
    templatesUnavailable: 'Template belum dapat dimuat.',
    templatesEmpty: 'Belum ada template yang tersedia.',
    templatePhone: 'Nomor WhatsApp untuk notifikasi tim (wajib)',
    templatePhoneRequired: 'Isi nomor WhatsApp tim untuk melanjutkan.',
    templatePhoneInvalid: 'Periksa nomor WhatsApp tim. Gunakan 08… untuk nomor Indonesia atau +kode negara untuk nomor internasional.',
    templateSavedWithNotes: 'Template tersimpan. Tinjau rincian otomasi ini.',
    templateContinue: 'Lanjut ke pengaturan AI',
    voicesUnavailable: 'Pilihan suara belum dapat dimuat.',
    voicesEmpty: 'Katalog suara belum tersedia. Penyiapan bisnis tetap bisa dilanjutkan.',
    voiceLater: 'Atur suara nanti',
    previewQuestion: 'Contoh ucapan pelanggan',
    previewExample: 'Halo, bagaimana jam buka hari ini?',
    previewTry: 'Coba alur',
    previewSpeaker: 'Jawaban dari draf',
    previewError: 'Contoh alur belum dapat dimuat. Coba lagi atau lanjut ke persetujuan.',
    previewSkip: 'Lanjut tanpa uji',
    templateOptions: {
      receptionist: { name: 'Resepsionis', desc: 'Menjawab pertanyaan dan mencatat permintaan.' },
      support: { name: 'Layanan pelanggan', desc: 'Mencatat keluhan untuk ditangani staf.' },
      sales: { name: 'Penjualan', desc: 'Melayani calon pembeli dan mencatat minat.' },
      blank: { name: 'Mulai dari nol', desc: 'Atur sendiri tugas agen nanti.' },
    },
    step1: 'Langkah 1',
    stepConsent: 'Langkah 4 dari 4',
    stepTemplate: 'Langkah 2',
    businessTitle: 'Profil bisnis',
    changeLater: 'Bisa diubah kapan saja di Pengaturan.',
    next: 'Lanjut',
    saving: 'Menyimpan…',
    error: 'Belum bisa menyimpan. Periksa koneksi lalu coba lagi — draf Anda tidak hilang.',
    consentTitle: 'Consent and data',
    consentBack: 'Kembali',
    consentAgree: 'Setuju dan lanjut',
    consentAgreeTest: 'Setuju dan buka Uji Agen',
    consentSaving: 'Menyimpan persetujuan…',
    consentError: 'Persetujuan belum bisa disimpan. Periksa koneksi lalu coba lagi; Anda tidak akan melanjutkan tanpa bukti persetujuan.',
    step2: 'Langkah 3 dari 4',
    voiceTitle: 'Pilih suara agen',
    voiceLead: 'Dengarkan contoh untuk membantu Anda memilih.',
    back: 'Kembali',
    listen: 'Dengarkan',
    voiceRequired: 'Pilih satu suara dulu supaya agen punya suara saat menyapa.',
    previewFailed: 'Contoh suara belum bisa dimuat. Pilihan tetap bisa disimpan.',
    loadingVoices: 'Memuat pilihan suara…',
    showAll: 'Lihat semua suara',
    showFewer: 'Cukup tiga rekomendasi',
    step3: 'Langkah 3 dari 4',
    previewTitle: 'Coba alur agen Anda',
    previewLead: 'Coba alur draf dengan mengetik atau berbicara di browser.',
    consentAgreeVoice: 'Setuju dan kembali ke uji panggilan',
    previewCallAction: 'Coba panggilan',
    previewCallStart: 'Mulai panggilan',
    previewCallConsentLead: 'Baca dan setujui ketentuan untuk membuka uji suara.',
    previewCallPublishLead: 'Terbitkan agen draf bisnis Anda untuk uji suara di browser.',
    previewCallPublish: 'Terbitkan agen untuk uji',
    previewCallPublishError: 'Agen belum berhasil diterbitkan. Periksa pilihan suara, lalu coba lagi.',
    previewCallUnavailable: 'Uji panggilan belum tersedia. Coba lagi atau gunakan uji teks.',
    stepModel: 'Langkah 3',
    redirectTitle: 'Mengantar ke langkah berikutnya',
    redirectLead: 'Tautan persetujuan ini sekarang membuka langkah berikutnya dari penyiapan Anda. Tidak ada yang disimpan di halaman ini.',
    modelTitle: 'Model chat & Inbox',
    modelProviderLabel: 'Penyedia',
    modelProviders: {
      bundled: { name: 'Lokal (Ollama)', desc: 'Berjalan di server ini. Tanpa kunci.' },
      openai: { name: 'OpenAI', desc: 'Memakai kunci OpenAI Anda.' },
      anthropic: { name: 'Anthropic', desc: 'Memakai kunci Anthropic Anda.' },
      gemini: { name: 'Gemini', desc: 'Memakai kunci AI Studio Anda.' },
      opencode_go: { name: 'OpenCode Go', desc: 'Memakai kunci Coding Plan Anda.' },
      kimi_coding: { name: 'Kimi Code Plan', desc: 'Memakai kunci Code Plan Moonshot Anda.' },
      kimi_api: { name: 'Kimi API', desc: 'Memakai kunci API Moonshot Anda.' },
      minimax: { name: 'MiniMax', desc: 'Memakai kunci MiniMax Anda.' },
      qwen: { name: 'Qwen', desc: 'Memakai kunci Model Studio Anda.' },
      deepseek: { name: 'DeepSeek', desc: 'Memakai kunci DeepSeek Anda.' },
      custom_openai: { name: 'Kustom (OpenAI)', desc: 'Memakai Base URL yang Anda isi.' },
      custom_anthropic: { name: 'Kustom (Anthropic)', desc: 'Memakai Base URL yang Anda isi.' },
    },
    modelLabel: 'Nama model',
    modelNotSet: 'Belum ada model',
    modelHelp: 'Pakai nama model persis dari penyedia.',
    modelKeyLabel: 'Kunci API {provider}',
    modelKeyHelp: 'Terenkripsi dan tidak ditampilkan lagi.',
    modelKeySaved: 'Kunci sudah tersimpan. Kosongkan untuk mempertahankannya.',
    modelSave: 'Simpan dan lanjut',
    modelSaving: 'Memeriksa…',
    modelSkip: 'Lewati dulu',
    modelSkipNote: 'Opsional. Balasan teks nonaktif sampai model diatur.',
    modelChecked: 'Saat menyimpan, server memeriksa endpoint menjawab dan mencantumkan model ini. Tidak ada pesan yang dikirim.',
    modelLoading: 'Memeriksa model chat…',
    modelLoadFailed: 'Status model tidak bisa dibaca. Coba lagi, atau lewati dulu.',
    modelRetry: 'Coba lagi',
    modelNoProviders: 'Tidak ada penyedia model untuk instalasi ini. Hubungi operator server, atau lewati dulu.',
    modelManagedTitle: 'Dikelola operator server',
    modelManagedLead: 'Model ini dikelola operator server.',
    modelManagedSettingsLead: 'Model ini dikelola operator server. Hubungi mereka untuk mengubahnya.',
    modelManagedContinue: 'Lanjut',
    modelContinue: 'Lanjut',
    modelChange: 'Ganti',
    modelCancel: 'Batal',
    modelReadyLead: 'Siap untuk balasan teks.',
    modelTest: 'Tes',
    modelTesting: 'Menguji…',
    modelTestOk: 'Endpoint menjawab dan mencantumkan model ini. Tidak ada pesan yang dikirim.',
    modelTestFailed: 'Tes gagal. Tidak ada yang disimpan.',
    modelSaveSettings: 'Simpan perubahan',
    modelSaved: 'Pengaturan model tersimpan.',
    modelSources: 'Lokal (Ollama) berjalan di server ini. OpenAI memakai kunci Anda. Endpoint khusus dari operator server bersifat hanya-baca.',
    modelRemoteDisclosure: '{provider} menerima prompt dan balasan untuk model ini melalui akun Anda.',
    modelSourceLabel: 'Sumber',
    modelSourceOperator: 'Dikelola operator server',
    modelSourceSaved: 'Tersimpan di instalasi ini',
    modelSourceBundled: 'Terpasang lokal (Ollama)',
    modelSourceNone: 'Belum diatur',
    modelStateVerified: 'Terverifikasi',
    modelStateNotConfigured: 'Belum diatur',
    modelStateUnreachable: 'Tidak terjangkau',
    modelStateLoading: 'Memuat',
    modelStateInvalidKey: 'Kunci ditolak',
    modelStateModelMissing: 'Model tidak terdaftar',
    modelReadOnly: 'Hanya-baca',
    modelError: 'Model tidak tersimpan. Periksa isian lalu coba lagi.',
    modelErrorInvalidKey: 'Penyedia menolak kunci ini. Tempel kunci baru lalu tes lagi.',
    modelErrorKeyRequired: 'Masukkan kunci API untuk penyedia ini.',
    modelErrorModel: 'Endpoint ini tidak mencantumkan model itu. Salin nama model persis lalu tes lagi.',
    modelErrorUnreachable: 'Endpoint tidak menjawab. Pastikan model berjalan, lalu tes lagi.',
    modelErrorOperator: 'Model ini dikelola operator server. Hubungi mereka untuk mengubahnya.',
    modelErrorStorage: 'Server tidak bisa menyimpan kunci. Coba lagi, atau hubungi operator.',
    modelErrorRateLimited: 'Terlalu banyak percobaan. Tunggu satu menit lalu coba lagi.',
    modelWizard: {
      title: 'Model LLM, Speech & MCP',
      eyebrow: 'Langkah 3 dari 4 · AI & Koneksi',
      substeps: {
        provider: 'Pilih Provider LLM',
        voice: 'Speech & voice notes',
        mcp: 'Hubungkan MCP',
      },
      substepsLabel: 'Sub-langkah penyiapan AI',
      backTemplate: '<- Kembali ke Template',
      backStep: '<- Kembali ke Langkah {n}',
      skip: 'Lewati ke WhatsApp',
      nextVoice: 'Lanjut ke Speech & voice notes ->',
      nextMcp: 'Lanjut ke Hubungkan MCP ->',
      finish: 'Simpan & lanjut ke WhatsApp',
      saving: 'Menyimpan…',
      loading: 'Memeriksa status model…',
      loadFailed: 'Status model tidak bisa dibaca. Coba lagi, atau lewati ke WhatsApp.',
      retry: 'Coba lagi',
      operatorBadge: 'Dikelola operator',
      operatorLead: 'Operator server mengelola model ini. Speech dan MCP tetap bisa Anda atur.',
      saveFailed: 'Model belum tersimpan. Periksa isian lalu coba lagi.',
      providers: {
        openai: { name: 'OpenAI', sub: 'Platform API key' },
        claude: { name: 'Claude', sub: 'Anthropic API key' },
        gemini: { name: 'Gemini', sub: 'AI Studio API key' },
        opencode: { name: 'OpenCode Go', sub: 'Coding Plan key' },
        kimi: { name: 'Kimi', sub: 'Code Plan / API' },
        minimax: { name: 'MiniMax', sub: 'M Plan API key' },
        qwen: { name: 'Qwen', sub: 'Model Studio API' },
        deepseek: { name: 'DeepSeek', sub: 'DeepSeek API key' },
        other: { name: 'Lainnya', sub: 'OpenAI / Anthropic · Ollama' },
      },
      destinations: {
        openai: 'Platform API key',
        anthropic: 'Anthropic API key',
        gemini: 'AI Studio API key',
        opencode_go: 'Coding Plan key',
        kimi_coding: 'Code Plan (/coding/v1)',
        kimi_api: 'Moonshot API (/v1)',
        minimax: 'M Plan API key',
        qwen: 'Model Studio API',
        deepseek: 'DeepSeek API key',
        custom_openai: 'OpenAI-compatible',
        custom_anthropic: 'Anthropic-compatible',
        bundled_ollama: 'Ollama Lokal',
      },
      provider: {
        groupLabel: 'Pilih provider LLM',
        modelPlaceholder: 'Nama model persis',
        modelSearchPlaceholder: 'Cari atau ketik ID model…',
        modelUseCustom: 'Pakai "{model}"',
        baseUrlLabel: 'Base URL',
        fetch: 'Fetch Model',
        fetchShort: 'Muat',
        fetching: 'Mengambil model…',
        fetchOk: '{n} model ditemukan',
        fetchEmpty: 'Endpoint tidak mencantumkan model. Ketik nama model manual.',
        fetchFailed: 'Katalog model tidak terbaca. Periksa URL dan kunci, lalu coba lagi.',
        show: 'Lihat',
        hide: 'Tutup',
        verified: 'Terverifikasi',
        notVerified: 'Belum diuji',
        localTitle: 'Lokal Docker (tanpa API key)',
        localLead: 'Model berjalan di server ini lewat Ollama bawaan. Tidak ada kunci yang dikirim.',
      },
      voice: {
        choiceLabel: 'Siapkan speech untuk voice note?',
        callsUnavailableNote: 'Panggilan suara langsung belum tersedia di build ini. Pengaturan speech dipakai untuk transkripsi dan menjawab voice note WhatsApp; transport panggilan langsung dinonaktifkan.',
        offTitle: 'Tidak sekarang',
        offDesc: 'Chat WhatsApp & Inbox saja',
        onTitle: 'Siapkan speech untuk voice note',
        onDesc: 'Voice note WhatsApp (panggilan suara langsung belum tersedia)',
        reuse: 'Memakai API key {provider} dari Langkah 1',
        s2s: 'Realtime Speech-to-Speech (S2S)',
        cascade: 'Cascade (STT -> LLM -> TTS)',
        textOnly: '{provider} hanya mendukung teks. Voice note membutuhkan API key suara developer (bukan OAuth ChatGPT/Claude) atau audio lokal Docker.',
        engineLabel: 'Pilih engine speech',
        modelLabel: 'Model speech',
        voiceLabel: 'Karakter suara',
        sttModelLabel: 'Model Speech-to-Text (STT)',
        ttsModelLabel: 'Model Text-to-Speech (TTS)',
        keyHint: 'Wajib Developer API key. OAuth konsumen ditolak.',
        storageNote: 'Penyimpanan kredensial suara belum siap di server ini.',
      },
      engines: {
        local_whisper_kokoro: { name: 'Whisper + Kokoro Lokal', sub: 'Audio lokal Docker' },
        openai_realtime: { name: 'OpenAI Audio / S2S', sub: 'Platform API key' },
        gemini_live: { name: 'Google Gemini Live', sub: 'AI Studio API key' },
        qwen_realtime: { name: 'Qwen Omni / TTS', sub: 'Model Studio API key' },
        minimax_tts: { name: 'MiniMax Speech-2.8', sub: 'Audio API key' },
      },
      mcp: {
        ariaLabel: 'Hubungkan VoiceNow & Meta MCP',
        promptHeading: 'Hubungkan via Agent AI',
        copyPrompt: 'Salin Prompt Agent',
        copiedPrompt: 'Prompt Tersalin',
        blockHarness: 'Perintah CLI / Konfigurasi MCP',
        tokenGenerating: 'Membuat token…',
        tokenReady: 'Token siap · 7 hari',
        readOnly: 'Mode read-only saja',
        createToken: 'Buat Token',
        createNewToken: 'Buat Token Baru',
        matchesLlm: 'Sesuai LLM: {provider}',
        harnessUniversal: 'Universal (.mcp.json)',
        harnessGeminiCli: 'Gemini CLI',
        harnessOpenCode: 'OpenCode / OpenClaw',
        metaTrustedHint: 'Menyertakan VoiceNow + Meta MCP (Meta MCP berjalan di klien tepercaya Meta seperti Claude Code, Claude Desktop, ChatGPT, Codex, dan Cursor).',
        voiceNowOnlyHint: 'Hanya VoiceNow MCP. Meta MCP membutuhkan klien tepercaya Meta seperti Claude Code, Claude Desktop, ChatGPT, Codex, atau Cursor; atur Meta via browser atau pakai salah satu klien itu.',
        scopeFallback: 'Instalasi ini hanya menawarkan cakupan read-only.',
        loading: 'Memuat penyiapan MCP…',
        loadFailed: 'Penyiapan MCP tidak bisa dimuat.',
        ownerOnly: 'Hanya owner bisnis yang bisa menghubungkan agen.',
        unavailable: 'Penyiapan MCP membutuhkan origin HTTPS publik agar agen dapat menjangkau server ini. Di localhost, gunakan dashboard atau buka instalasi ini lewat HTTPS (tunnel atau domain), lalu kembali ke sini; Anda juga bisa melewati MCP dan menyelesaikan penyiapan di dashboard.',
        openSettings: 'Buka Pengaturan',
        retry: 'Coba lagi',
        createFailed: 'Token tidak dibuat. Coba lagi.',
        copyFailed: 'Gagal menyalin. Gunakan perintah CLI di bawah.',
        tokenOnce: 'Token di atas hanya dibuat sekali dan tidak disimpan ulang.',
        promptLocalHint: 'Untuk agent CLI lokal; Meta MCP terhubung di klien tepercaya Meta seperti Claude Code, Claude Desktop, ChatGPT, Codex, dan Cursor (chat web cloud tidak bisa menjalankan tool lokal).',
        promptSetupIntro: 'Pertama tambahkan VoiceNow MCP (serta kedua server Meta MCP jika Anda memakai klien yang dipercaya Meta seperti Claude Code, Claude Desktop, ChatGPT, Codex, atau Cursor) ke konfigurasi agent/harness Anda, lalu selesaikan setup WhatsApp Business & flow di bawah:',
        promptServersHeading: '1. Tambahkan server MCP ke harness Anda (Meta MCP hanya otomatis berjalan di Claude Code, Claude Desktop, Codex, dan Cursor/ChatGPT):',
        promptRestartNote: [
          'Alur eksekusi sesuai harness (baca baik-baik sebelum menjalankan langkah 2):',
          '- Codex CLI / Codex App: Pertama tambahkan ketiga entri [mcp_servers.*] di atas ke ~/.codex/config.toml (minta izin write/sandbox bila diminta). Lalu picu OAuth Meta browser secara berurutan di shell: jalankan `codex mcp login whatsapp_business_tools`, tunggu saya verifikasi di browser sampai selesai, lalu jalankan `codex mcp login meta_social_technologies` (pantau di background/log atau pakai `--no-browser` dan tampilkan URL auth ke saya bila perlu). Karena sesi Codex aktif tidak otomatis memuat MCP baru di tengah jalan, jalankan satu child process read-only lewat `codex exec` untuk membaca `voicenow_webhook_settings`, `voicenow_channel_status`, serta daftar App / WABA / phone number ID lewat `meta_social_technologies` dan `whatsapp_business_tools`. Laporkan hasil bacaan read-only itu dan minta izin eksplisit saya sebelum mengubah apa pun. Baru setelah saya setujui, jalankan child `codex exec` untuk menulis perubahan. Fallback: jika aturan sandbox memblokir penulisan `~/.codex/config.toml`, `codex mcp login`, atau `codex exec` bersarang, berhenti dengan jelas dan beri tahu perintah yang perlu saya jalankan atau minta saya me-restart Codex setelah OAuth selesai.',
          '- Claude Code CLI: Pertama tambahkan ketiga server HTTP MCP memakai perintah `claude mcp add --transport http ...`. Lalu picu OAuth Meta lewat `claude mcp login whatsapp_business_tools` dan `claude mcp login meta_social_technologies` secara berurutan (bila OAuth terminal interaktif tersedia). Jika `claude mcp login` gagal karena shell non-interaktif (non-TTY) atau sesi yang berjalan belum memuat tool MCP yang baru didaftarkan, berhenti dengan bersih tanpa melewati guard sesi dan minta saya melakukan autentikasi lewat menu `/mcp` -> Authenticate (atau menjalankan kedua perintah `claude mcp login` di terminal saya) lalu memulai ulang/resume sesi Claude Code. Setelah ketiga server aktif di Claude Code, lakukan pemeriksaan read-only dulu (`voicenow_webhook_settings`, `voicenow_channel_status`, dan temuan App/WABA Meta), tampilkan hasilnya dan minta izin eksplisit saya sebelum menulis perubahan apa pun.',
          '- Harness selain Claude / Codex (Gemini CLI, OpenCode, OpenClaw, Hermes, atau klien `.mcp.json` di luar daftar): OAuth Meta menolak registrasi otomatis klien di luar daftar tepercaya. Cukup daftarkan `voicenow` MCP saja, lewati pemanggilan tool Meta MCP di bawah, dan gunakan langkah 3 (tawarkan browser control atau panduan manual) untuk sisi Meta sambil tetap memakai tool `voicenow` MCP.',
        ].join('\n'),
        promptActionsHeading: '2. Hanya setelah server MCP aktif (atau via child `codex exec` / sesi baru yang disetujui) dan saya menyetujui eksekusi tulis setelah pemeriksaan read-only Anda, jalankan setup WhatsApp & flow secara berurutan:',
        promptBrowserHeading: '3. Tawarkan bantuan browser control / computer use (khusus agent lokal):',
        promptBrowserNote: [
          '- Jika Anda berjalan di mesin lokal saya (Claude Code, Codex CLI, OpenCode/OpenClaw, Gemini CLI) dan ada langkah yang memerlukan UI browser (login OAuth Meta MCP, membuka Meta Developers / Business Settings untuk App ID / App Secret / System User Access Token, membuka /connect/whatsapp-token, atau melengkapi /start/whatsapp), tawarkan dulu apakah saya ingin Anda memakai browser control atau computer use (memakai profil browser saya yang sudah login bila tersedia), atau memasang MCP/harness browser control yang kompatibel setelah saya menyetujuinya. Jangan menginstall tool atau melewati login/2FA tanpa izin, dan biarkan saya menangani login, 2FA, serta menempelkan token/secret langsung di browser.',
          '- Jika Anda berjalan di sesi web/cloud (seperti chatgpt.com atau claude.ai) tanpa akses ke terminal lokal atau browser lokal saya, beri tahu dengan jelas bahwa setup CLI MCP dan kontrol browser lokal tidak bisa dijalankan dari chat cloud, lalu pandu saya langkah manualnya satu per satu.',
        ].join('\n'),
      },
    },
    mcp: {
      title: 'VoiceNow & Meta MCP',
      loading: 'Memuat penyiapan MCP…',
      endpointLabel: 'Endpoint MCP',
      copy: 'Salin',
      copied: 'Tersalin',
      copyFailed: 'Gagal menyalin. Pilih nilai dan salin manual.',
      createReadOnly: 'Buat token hanya-baca',
      createSetup: 'Buat token penyiapan agen',
      creating: 'Membuat token…',
      readOnlyExpiry: 'Token berlaku 7 hari.',
      tokenOnce: 'Salin token ini sekarang. Hanya ditampilkan sekali dan tidak disimpan.',
      copyToken: 'Salin token',
      revoke: 'Cabut di Pengaturan',
      openSettings: 'Buka Pengaturan',
      unavailable: 'Penyiapan MCP membutuhkan origin HTTPS publik agar agen dapat menjangkau server ini. Di localhost, gunakan dashboard atau buka instalasi ini lewat HTTPS (tunnel atau domain), lalu buka Pengaturan > Agen & API untuk membuat token.',
      ownerOnly: 'Hanya owner bisnis yang bisa menghubungkan agen.',
      loadFailed: 'Penyiapan MCP tidak bisa dimuat.',
      createFailed: 'Token tidak dibuat. Coba lagi.',
      retry: 'Coba lagi',
      tokenName: 'MCP onboarding (hanya-baca)',
      setupTokenName: 'MCP onboarding (penyiapan agen)',
      scopeTitle: 'Cakupan token',
      scopeRead: 'Hanya-baca',
      scopeReadDesc: 'Membaca ruang kerja. Token berlaku 7 hari.',
      scopeSetup: 'Baca + channels:write + flows:publish',
      scopeSetupDesc: 'Agar agen bisa menghubungkan WhatsApp dan menerbitkan alur dari Claude atau Codex.',
      scopeUnavailable: 'Instalasi ini hanya menyediakan cakupan hanya-baca.',
      snippetsTitle: 'Konfigurasi klien (tiga server)',
      clientClaudeCode: 'Claude Code',
      clientClaudeDesktop: 'Claude Desktop',
      clientCodex: 'Codex CLI',
      clientCursor: 'Cursor JSON',
      copySnippet: 'Salin konfigurasi',
      promptTitle: 'Prompt penyiapan sekali jalan',
      promptLead: 'Tempel setelah ketiga server tersambung. Agen memeriksa Meta, mendaftarkan webhook, lalu mengikat WABA dan menerbitkan alur.',
      copyPrompt: 'Salin prompt',
      prompt: [
        'Hubungkan penyiapan WhatsApp Business ini lewat tiga server MCP, berurutan.',
        '1. Dengan meta_social_technologies, periksa konfigurasi aplikasi Meta: produk WhatsApp, App ID, App secret, dan URL callback webhook {endpoint}/api/meta/webhook beserta verify token dari Pengaturan.',
        '2. Dengan whatsapp_business_tools, daftarkan URL callback itu dan langganan field messages untuk WABA.',
        '3. Dengan voicenow ({endpoint}), jalankan voicenow_channel_status, ikat WABA ID dan phone number ID lewat voicenow_bind_whatsapp, lalu terbitkan alur aktif dengan voicenow_publish_flow.',
        'Pakai Authorization: Bearer {token} untuk server voicenow. Laporkan hasil setiap langkah dari tool, dan jangan menyatakan langkah berhasil kecuali tool mengembalikan sukses.',
      ].join('\n'),
      publicWebhookNote: 'Meta memanggil instalasi ini dari internet publik. Endpoint di atas harus tetap di origin https; origin localhost tidak bisa menerima webhook Meta.',
    },
    voice: {
      title: 'Kredensial suara',
      loading: 'Memuat pengaturan suara…',
      loadFailed: 'Pengaturan suara belum dapat dimuat. Coba lagi.',
      retry: 'Coba lagi',
      storageMissing: 'Penyimpanan aman belum siap di server ini, jadi kunci suara belum bisa disimpan.',
      notesTitle: 'Voice note WhatsApp',
      callsTitle: 'Panggilan suara',
      active: 'Aktif',
      ready: 'Siap',
      off: 'Belum diatur',
      notesToggle: 'Jawab voice note',
      whatsappCall: 'Panggilan WhatsApp',
      webCall: 'Panggilan browser dan SIP',
      architecture: 'Arsitektur panggilan',
      cascade: 'STT → LLM → TTS',
      speechToSpeech: 'Suara ke suara real-time',
      provider: 'Penyedia',
      model: 'Model',
      voiceLabel: 'Suara',
      apiKey: 'Kunci API',
      keySaved: 'Kunci tersimpan. Kosongkan untuk mempertahankannya.',
      chatModel: 'Pakai model chat',
      custom: 'Penyedia khusus',
      stt: 'Transkripsi (STT)',
      tts: 'Suara keluaran (TTS)',
      llm: 'Model balasan',
      saveNotes: 'Simpan voice note',
      saveCalls: 'Simpan panggilan',
      saving: 'Menyimpan…',
      saved: 'Tersimpan.',
      saveFailed: 'Pengaturan suara belum tersimpan. Periksa isian lalu coba lagi.',
      select: 'Pilih',
      transportPending: 'Kredensial tersimpan — transport media panggilan langsung (media_bridge) belum aktif',
      transportReady: 'Panggilan langsung aktif.',
      transportOff: 'Panggilan langsung tetap mati sampai transport media tersedia.',
    },
    whatsappTitle: 'Hubungkan WhatsApp',
  },
  nav: {
    saveNext: 'Simpan & Lanjut',
    tenantNotFound: 'Tenant tidak ditemukan',
    logout: 'Keluar',
    loggingOut: 'Keluar…',
    logoutFailed: 'Gagal keluar. Periksa koneksi lalu coba lagi. Draft yang sudah disimpan tetap tersedia.',
  },
  business: {
    nameLabel: 'Nama bisnis',
    namePlaceholder: 'Contoh: Resto Jimbaran',
    nameRequired: 'Nama bisnis wajib diisi — ini yang akan disebut agen saat menyapa tamu.',
    verticalLabel: 'Jenis bisnis',
    verticalRequired: 'Pilih jenis bisnis untuk melanjutkan.',
    verticals: {
      villa: { label: 'Hotel / Villa / Homestay', desc: 'Reservasi menginap & pertanyaan tamu' },
      restaurant: { label: 'Restoran & Kafe', desc: 'Reservasi meja & info resto' },
      clinic: { label: 'Klinik & Spa', desc: 'Jadwal appointment & harga tindakan' },
      retail: { label: 'Retail & Toko', desc: 'Stok, status pesanan, & retur' },
      properti: { label: 'Properti & Agen', desc: 'Jadwal survei unit & kisaran harga' },
      logistik: { label: 'Logistik & Kurir', desc: 'Status kiriman & catat keluhan' },
    },
    flowNote: 'Alur panggilan mengikuti jenis bisnis yang Anda pilih — bisa diubah kapan saja di konfigurasi agen.',
    cityLabel: 'Kota / wilayah',
    cityPlaceholder: 'Contoh: Jimbaran, Bali',
    cityHint: 'Membantu agen menjawab pertanyaan lokasi & arah.',
    region: {
      province: 'Provinsi',
      city: 'Kota / Kab.',
      optional: 'Opsional',
      chooseProvince: 'Pilih provinsi',
      chooseCity: 'Pilih kota/kab.',
      cityNeedProvince: 'Pilih provinsi dulu',
      pickProvince: 'Pilih provinsi',
      pickCity: 'Pilih kota / kabupaten',
      searchProvince: 'Cari provinsi…',
      searchCity: 'Cari kota atau kabupaten…',
      provinceList: 'Daftar provinsi',
      cityList: 'Daftar kota / kabupaten',
      provinceCount: '{n} provinsi',
      cityCount: '{n} kota/kabupaten di {p}',
      noResult: 'Tidak ada hasil — coba kata lain.',
      leaveEmpty: 'Tidak diisi',
      clear: 'Hapus',
    },
    zoneLabel: 'Zona waktu',
    zoneHint: 'Mengikuti wilayah; bisa diubah manual dan tidak ditimpa otomatis.',
    locationMapTitle: 'Pratinjau peta lokasi bisnis',
    extraToggle: 'Atur sapaan & nomor admin',
    greetingSample: 'Contoh sapaan agen',
    registerLabel: 'Cara agen menyapa pelanggan',
    registers: {
      profesional: { label: 'Profesional', desc: 'Tanpa kata panggilan — "Ada yang bisa saya bantu?"' },
      netral: { label: 'Netral', desc: 'Tanpa sapaan, tanpa kata ganti orang' },
      bapak_ibu: { label: 'Pak / Bu', desc: 'Formal & santun — "Selamat malam, Pak!"' },
      kak: { label: 'Kak', desc: 'Ramah khas Indonesia — "Siap, Kak!"' },
    },
    registerHint: 'Dipakai agen sepanjang panggilan; bisa diubah kapan saja di konfigurasi agen.',
    phoneLabel: 'Nomor WhatsApp admin',
    phoneOptional: 'Opsional',
    phonePlaceholder: 'Contoh: 08123456789',
    phoneHint: 'Kontak admin milikmu sendiri. Bukan nomor yang dijawab agen, dan produk tidak memakainya untuk pemasaran pihak ketiga.',
    phoneInvalid: 'Nomor belum benar — isi angka saja, diawali 62 atau 0. Contoh: 08123456789.',
    languageLabel: 'Bahasa utama agen',
    languageHint: 'Agen menyapa dan menjawab dalam bahasa ini. Bisa diubah kapan saja di konfigurasi agen.',
    languageIdDesc: 'Agen menyapa & menjawab dalam Bahasa Indonesia.',
    languageEnDesc: 'Agen menyapa & menjawab dalam Bahasa Inggris.',
    languageAutoNote: 'Tenant lama memakai Otomatis — agen menyesuaikan bahasa penelepon.',
  },
  hours: {
    open: 'Jam buka',
    close: 'Jam tutup',
    zone: 'Zona waktu',
    days: 'Hari buka',
    dayShort: ['Sen', 'Sel', 'Rab', 'Kam', 'Jum', 'Sab', 'Min'],
    dayFull: ['Senin', 'Selasa', 'Rabu', 'Kamis', 'Jumat', 'Sabtu', 'Minggu'],
    incomplete: 'Isi jam buka dan jam tutup agar agen bisa menyebutkannya.',
    segmentIncomplete: 'Isi jam dan menit.',
    segmentRange: 'Gunakan jam 00–23 dan menit 00–59.',
    noDays: 'Pilih minimal satu hari buka.',
    hoursMode: 'Pengaturan jam layanan',
    scheduled: 'Jam tertentu',
    always: '24 jam',
    hourUnit: 'jam',
    minuteUnit: 'menit',
    typeHint: 'Ketik jam dan menit · format 24 jam, contoh 14:30.',
    sameTime: 'Jam buka dan tutup sama. Pilih 24 jam atau ubah waktunya.',
    everyDay: 'Setiap hari',
    weekdays: 'Senin–Jumat',
    customDays: 'Pilih hari sendiri',
    answerPreview: 'Jawaban agen saat ditanya jam layanan',
  },
  persona: {
    accentId: 'Aksen Indonesia',
    accentEn: 'Aksen Inggris',
    title: 'Pilih persona agen Anda',
    sub: 'Dengarkan contohnya, lalu pilih yang paling cocok dengan bisnismu.',
    listen: 'Dengarkan',
    listening: 'Memuat…',
    selected: 'Dipilih',
    none: 'Belum ada persona aktif — agen memakai suara bawaan.',
    loadFailed: 'Daftar persona gagal dimuat — agen memakai suara bawaan.',
    previewFailed: 'Contoh suara gagal diputar — periksa koneksi lalu coba lagi.',
    fallbackTag: 'Contoh dalam bahasa bawaan',
    showAll: 'Lihat semua {n} persona',
    showRec: 'Hanya rekomendasi',
    required: 'Pilih satu persona untuk melanjutkan.',
    pickHint: 'Pilih satu persona. Pratinjau lewat tombol Dengarkan di tiap kartu.',
  },
  knowledge: {
    sections: { hours: 'Jam layanan', services: 'Layanan', booking: 'Pemesanan', documents: 'Dokumen', label: 'Bagian knowledge base' },
    serviceOptions: {
      villa: ['Wi-Fi', 'Kolam renang', 'Parkir', 'Sarapan', 'AC', 'Dapur'],
      restaurant: ['Makan di tempat', 'Bawa pulang', 'Pesan antar', 'Reservasi meja', 'Menu vegetarian', 'Parkir'],
      clinic: ['Konsultasi', 'Pemeriksaan', 'Janji temu', 'Perawatan', 'Kunjungan langsung', 'Pembayaran non-tunai'],
      retail: ['Belanja di toko', 'Pesan online', 'Pengiriman', 'Ambil di toko', 'Retur produk', 'Pembayaran non-tunai'],
      properti: ['Jual properti', 'Sewa properti', 'Jadwal survei', 'Konsultasi unit', 'Info harga', 'Pengelolaan properti'],
      logistik: ['Pengiriman lokal', 'Antar kota', 'Ambil paket', 'Pelacakan', 'Pengiriman bisnis', 'Catat keluhan'],
    },
    servicesAnswer: 'Layanan yang tersedia: {services}.',
    servicesEmpty: 'Informasi layanan belum ditambahkan. Tim kami dapat membantu menjelaskan rinciannya.',
    bookingAnswers: { capture: 'Saya bantu catat kebutuhan Anda. Tim kami akan menghubungi Anda untuk konfirmasi.', chat: 'Silakan lanjutkan pemesanan melalui chat WhatsApp bisnis ini. Tim kami akan membantu.', info: 'Saya bisa membantu menjelaskan informasi bisnis. Untuk pemesanan, silakan hubungi tim kami.' },
    basicTitle: 'Info dasar (opsional)',
    hoursLabel: 'Jam operasional',
    descLabel: 'Deskripsi singkat',
    descPlaceholder: '1–2 kalimat tentang bisnis Anda',
    descHint: 'Agen akan memakai gaya bahasa yang ramah saat menjelaskannya.',
    servicesLabel: 'Layanan / Produk',
    servicesPlaceholder: 'Deskripsikan layanan atau produk Anda',
    docsTitle: 'Dokumen knowledge',
    docsHint: 'Opsional · PDF, DOCX, TXT, MD atau HTML · maks. 10 MB. Dokumen yang diunggah tetap tersimpan saat dilewati.',
    titleLabel: 'Judul (opsional)',
    titlePlaceholder: 'Judul dokumen',
    fileLabel: 'File',
    urlLabel: 'URL',
    pasteLabel: 'Paste teks',
    pastePlaceholder: 'Tempel teks di sini',
    errNone: 'Isi file, URL, atau paste salah satu',
    errFileTooLarge: 'File terlalu besar (maks 10MB)',
    errPasteTooLarge: 'Paste terlalu besar (maks 10MB)',
    errList: 'Gagal memuat daftar dokumen',
    errUnreadable: 'Teks tidak dapat dibaca — kemungkinan PDF hasil scan/gambar atau berkas biner. Unggah PDF berbasis teks atau DOCX, tempel teksnya langsung, atau gunakan URL halaman web.',
    uploading: 'Mengunggah…',
    processing: 'Memproses dokumen… biasanya 10–30 detik.',
    upload: 'Upload',
    listTitle: 'Dokumen',
    refresh: 'Refresh',
    empty: 'Belum ada dokumen',
    docMeta: 'chunks: {chunks} · status: {status}',
    skip: 'Lewati — isi nanti di dashboard',
    softRequireWarning: 'Sebaiknya diisi agar agen tidak terdengar generik. Contoh: jam 08.00–21.00, deskripsi 1–2 kalimat, layanan utama.',
    optional: 'Opsional',
    guideHoursTitle: 'Kapan tim Anda melayani pelanggan?',
    guideServicesTitle: 'Pilih yang tersedia di bisnis Anda.',
    guideServicesNote: 'Boleh pilih beberapa, atau lanjutkan tanpa memilih.',
    guideServicesAnswer: 'Informasi yang akan digunakan agen',
    servicesExtraLabel: 'Layanan lain',
    guideBookingTitle: 'Saat pelanggan ingin memesan…',
    guideBookingAnswer: 'Contoh respons agen',
    bookingModes: {
      capture: { label: 'Catat permintaan', desc: 'Tim Anda yang mengonfirmasi.' },
      chat: { label: 'Arahkan ke chat WhatsApp', desc: 'Lanjutkan di nomor bisnis ini.' },
      info: { label: 'Jawab informasi saja', desc: 'Pemesanan ditangani tim Anda.' },
    },
  },
  publish: {
    summaryTitle: 'Agen Anda',
    summaryBiz: 'Bisnis',
    summaryTemplate: 'Alur',
    summaryVoice: 'Persona',
    summaryLanguage: 'Bahasa',
    headline: 'Terbitkan & sambungkan WhatsApp',
    sub: 'Setelah terbit, Anda menghubungkan nomor lewat pendaftaran resmi Meta.',
    todayLabel: 'Hari ini',
    todayValue: 'Apache-2.0 · self-hosted',
    submit: 'Setuju & terbitkan agen',
    submitting: 'Menerbitkan…',
    toDashboard: 'Buka dashboard agen',
    error: {
      activation: 'Gagal aktivasi, hubungi support',
      sessionExpired: 'Sesi habis, silakan login kembali',
      slugInvalid: 'slug tidak valid',
      publishFailed: 'Publish gagal, coba lagi',
      tenantMissing: 'Tenant tidak ditemukan — ulangi dari langkah 2',
      consentStale: 'Ketentuan diperbarui atau persetujuan Anda belum tercatat. Baca ulang ketentuan di atas, lalu setujui lagi — agen belum diterbitkan.',
      consentMissing: 'Baca ketentuan di atas sampai akhir, lalu centang persetujuan untuk menerbitkan agen.',
      consentPolicyUnavailable: 'Ketentuan belum berhasil dimuat, jadi persetujuan belum bisa diberikan. Tekan "Coba lagi" di kotak persetujuan.',
      consentRequired: 'Persetujuan perlu diulang sebelum WhatsApp disambungkan. Kembali ke langkah sebelumnya, baca ulang ketentuan, lalu setujui lagi.',
    },
  },
  testCall: {
    remaining: 'Sisa kesempatan: {remaining}/3',
    noPersona: 'Pilih persona dulu di langkah 3. Uji panggilan memakai persona terpilih.',
    limitReachedErr: 'Batas 3× uji panggilan tercapai',
    stateTimeout: 'Waktu habis',
    stateConnecting: 'Menghubungkan…',
    stateConnected: 'Terhubung',
    stateEnded: 'Panggilan berakhir',
    tapToTalk: 'Ketuk untuk memanggil agen',
    tapToTalkAgain: 'Ketuk untuk memanggil lagi',
    mute: 'Bisukan',
    unmute: 'Suarakan',
    start: 'Mulai panggilan uji',
    limitReached: 'Batas tercapai',
    hangup: 'Akhiri',
    maxDuration: 'Maks 1 menit per panggilan',
    emptyTitle: 'Belum ada percakapan',
    emptyHint:
      'Ketuk orb di atas, izinkan mikrofon saat diminta, lalu sapa agenmu. Maksimal 1 menit, sisa {remaining} kesempatan.',
    tryLabel: 'Yang bisa dicoba',
    tryHours: 'Tanya jam layanan',
    tryServices: 'Tanya layanan',
    tryBooking: 'Coba memesan',
  },
  whatsapp: {
    publishedStrong: 'Agen sudah terbit.',
    publishedRest: ' Hubungkan nomor WhatsApp bisnis untuk menuntaskan pengaturan.',
    title: 'Hubungkan nomor WhatsApp Anda',
    lead:
      'Anda akan diarahkan ke jendela resmi Meta untuk memilih akun WhatsApp Business, nomor, dan memberi izin yang diperlukan. Tidak ada QR dan tidak ada aplikasi tambahan — setelah Anda menekan Selesai di Meta, kami memeriksa izin dan status nomor dari Meta.',
    statusLabel: 'Status:',
    statusChecking: 'Memeriksa kesiapan pendaftaran Meta…',
    statusWaiting: 'Siap dimulai — pilih cara menghubungkan di bawah.',
    statusConnected: 'Nomor sudah tertaut ke Voice Now.',
    statusUnavailable: 'Pendaftaran resmi Meta belum tersedia di lingkungan ini. Hubungi tim bila Anda butuh menghubungkan nomor sekarang.',
    successTitle: 'WhatsApp berhasil terhubung!',
    successBody:
      'Nomor WhatsApp untuk {name} telah tertaut.',
    laterLink: 'Nanti saja — hubungkan dari dashboard',
    whyTitle: 'Yang perlu Anda tahu',
    why1: 'Ini jalur resmi WhatsApp Business Platform (Cloud API) lewat pendaftaran Meta — bukan WhatsApp Web.',
    why2: 'Pada mode Coexistence, aplikasi WhatsApp Business di HP tetap bisa dipakai, tetapi panggilan telepon AI tidak tersedia.',
    why3: 'Anda dapat memutus sambungan kapan saja dari Integrasi, atau lewat pengaturan Business Platform di aplikasi WhatsApp.',
  },
  consent: {
    // Self-hosted consent copy is English in both locales until a translation is
    // reviewed: the Indonesian text it replaces described a hosted managed
    // service with its own quotas and "our servers", which is not this build.
    title: 'Consent and data',
    intro:
      'This installation runs on a server you control, with your own Meta app and your own model provider keys. Below is what it stores, what leaves that server, and what stays your responsibility.',
    s1Title: '1. What this installation stores',
    s1a:
      'Conversations and messages: public.inbox_threads and public.inbox_messages in your Postgres database. Calls, tickets and reservations: the calls, tickets and reservations tables in your local SQLite file. Knowledge documents and text chunks: public.rag_documents and public.rag_chunks in Postgres.',
    s1b:
      'Your Meta System User token is stored encrypted (Fernet, META_TOKEN_ENCRYPTION_KEY) in public.meta_channels. Owner-saved model and speech keys are stored encrypted (Fernet, with MODEL_CONFIG_ENCRYPTION_KEY or a key derived from JWT_SECRET) in public.tenant_model_config.api_key_ciphertext and public.tenant_voice_ai_configs.*_key_ciphertext; keys supplied through environment variables stay in the environment.',
    s2Title: '2. How long data is kept',
    s2a:
      'You decide. The software does not delete business data on a schedule, and there is no retention default.',
    s2b:
      'Deletion is an operator task, not a dashboard button. docs/setup/privacy-and-data.md lists the commands that exist and the parts that still need manual SQL.',
    s3Title: '3. What leaves this server',
    s3a:
      'Nothing by default. No telemetry, no usage reporting, no phone-home. Telemetry is off, and browser analytics start only if you set a key.',
    s3b:
      'When you connect a channel, messages are exchanged with Meta/WhatsApp and replies come from the model provider you configured. Those calls, plus the provider URLs you set, are the only outbound traffic.',
    s4Title: '4. What is your responsibility',
    s4a:
      'Your Meta app, your WhatsApp Business Account and number, your model provider bills, and the data of your customers. You are the controller of that data; this software processes it for you on your server.',
    s4b:
      'Asisten dapat membalas dengan teks dan voice note sintetis. Asisten otomatis harus menyatakan dirinya bila diwajibkan; sapaan dapat diubah kapan saja.',
    inboxTitle: '5. AI Inbox — balasan chat otomatis (izin gabungan)',
    inboxDisclosure:
      'AI Inbox adalah bagian Voice Now yang membantu membalas chat pelanggan di nomor WhatsApp resmi yang Anda hubungkan melalui WhatsApp Business Platform. Dengan persetujuan ini Anda mengizinkan Voice Now membaca pesan pelanggan Anda, termasuk foto, audio, atau dokumen yang didukung, dan mengirim balasan teks otomatis yang disusun dari knowledge base bisnis yang Anda terbitkan, tanpa persetujuan staf untuk setiap balasan. AI menjawab dalam bahasa pelanggan; bila jawaban tidak tersedia atau tidak aman, percakapan diteruskan ke staf dan tiket dapat dibuat. Staf dapat mengambil alih percakapan kapan saja dan mengembalikannya ke AI. Pesan quick action tiket tetap harus ditinjau dan disetujui staf satu per satu sebelum dikirim. AI Inbox aktif selama tenant Anda berjalan; menonaktifkannya di Pengaturan akan menghentikan balasan otomatis. Isi dan riwayat yang diperlukan untuk inbox, tiket, dan audit dapat disimpan sesuai Kebijakan Privasi. Anda dapat mencabut izin AI Inbox kapan saja di Pengaturan bagian Inbox; pencabutan menghentikan balasan otomatis dan tidak memengaruhi layanan pesan WhatsApp.',
    contactTitle: '6. Contact',
    contactA:
      'This project is open source under Apache-2.0. Questions and issues go to github.com/voice-now/voicenow/issues.',
    scrollboxAria: 'Consent and data — scroll to the end to continue',
    readingProgress: 'Reading progress',
    lockHintScroll: 'Scroll the text above to the end to unlock this box.',
    lockHintReady: 'Thank you — tick the box to agree.',
    scrollDown: '↓ Continue to the bottom',
    checkboxLabel: 'I have read and accept the points above',
    saveError: 'Consent could not be saved. Try again — the agent is published only after consent is recorded.',
    reread: 'Reread',
  },
  // TODO(id): translate
  wizard: {
    title: 'Connect your WhatsApp number',
    lead: 'Seven short steps. Your progress is saved after each one.',
    stepOf: 'Step {n} of {total}',
    verifiedTitle: 'WhatsApp is connected and verified',
    verifiedBody: 'Meta accepted the saved token and webhook settings. You can manage the channel in Settings or continue to the dashboard.',
    verifiedCta: 'Continue to dashboard',
    steps: {
      appCheck: 'App check',
      values: 'Values',
      waba: 'Account',
      link: 'Link',
      webhook: 'Webhook',
      number: 'Number',
      proof: 'Proof',
    },
    stateDone: 'Done',
    stateCurrent: 'Now',
    stateBlocked: 'Blocked',
    loading: 'Reading the saved progress…',
    loadFailed: 'The saved progress could not be read. Check the API, then reload this page.',
    retry: 'Try again',
    later: 'Later',
    back: 'Back',
    intro: {
      title: 'Do you already have a Meta app for WhatsApp?',
      yes: 'Yes, I have one',
      no: 'No, show me the steps',
      oneThing: 'One question first',
    },
    checklist: {
      title: 'Create the Meta app in four steps',
      items: [
        {
          title: 'Create a business app',
          body: 'Choose the Business type. The app name can be anything.',
          action: 'Open Meta apps',
          href: 'https://developers.facebook.com/apps/',
        },
        {
          title: 'Copy the App ID and App secret',
          body: 'In App settings, Basic. Press Show to reveal the secret.',
          action: 'Open app settings',
          href: 'https://developers.facebook.com/apps/',
        },
        {
          title: 'Add the WhatsApp use case',
          body: 'In Use cases, choose Connect with customers through WhatsApp. The temporary token lives there.',
          action: 'Open use cases',
          href: 'https://developers.facebook.com/apps/',
        },
        {
          title: 'Create a System User token',
          body: 'In Business settings, System users. Grant whatsapp_business_management and whatsapp_business_messaging.',
          action: 'Open System users',
          href: 'https://business.facebook.com/settings/system-users',
        },
      ],
      done: 'Done, continue',
    },
    values: {
      title: 'Paste the three values',
      lead: 'The server checks them with Meta before it stores anything. The token is encrypted at rest.',
      appId: 'App ID',
      appIdHint: 'All digits. From App settings, Basic.',
      appIdLink: 'Open Meta apps',
      appSecret: 'App secret',
      appSecretHint: '32 characters. Press Show, then copy.',
      appSecretLink: 'Open app settings',
      token: 'Access token',
      tokenHint: 'Starts with EAA and is about 200 characters.',
      tokenLink: 'Open System users',
      submit: 'Save the token',
      saving: 'Checking with Meta…',
      success: 'Saved. The token is encrypted and works right away.',
      invalidAppId: 'The App ID must be all digits. Copy it from App settings, Basic, then paste it again.',
      invalidSecret: 'The App secret must be 32 hexadecimal characters. Press Show, copy the secret, then paste it again.',
      invalidToken: 'This is not a WhatsApp access token. A token starts with EAA and is about 200 characters.',
      failed: 'Meta did not accept these values. Read the message below and correct that field.',
      expiringTitle: 'The token expires in {hours} hours',
      expiringBody: 'A temporary token works for a short test. Create a System User token in Meta Business settings for one that does not expire.',
      expiringLink: 'Open System users',
      permanent: 'This token does not expire.',
      continueAnyway: 'Continue with this token',
    },
    account: {
      title: 'Choose the WhatsApp Business Account',
      lead: 'The server asked Meta which accounts this token can reach.',
      loading: 'Asking Meta…',
      foundTitle: 'Accounts found',
      emptyTitle: 'No account was found',
      emptyBody: 'Copy the WhatsApp Business Account ID from WhatsApp Manager and paste it below.',
      manualLabel: 'WhatsApp Business Account ID',
      manualHint: 'All digits, from WhatsApp Manager.',
      openManager: 'Open WhatsApp Manager',
      phoneLabel: 'Phone Number ID',
      phoneHint: 'The number inside the account, all digits.',
      findWithNumber: 'Find with this number',
      submit: 'Use this account',
      saving: 'Checking the number…',
      failed: 'The account could not be saved. Read the message below and correct it.',
      notOnAccount: 'That phone number is not part of this account. Compare both ids in WhatsApp Manager, then choose again.',
    },
    link: {
      title: 'Link the app to the account',
      lead: 'Meta only sends events to an app it lists under this account. One call, safe to repeat.',
      submit: 'Link the app',
      saving: 'Linking…',
      success: 'Meta lists this app under the account.',
      failed: 'Meta did not list this app. Read the message below and try again.',
      wrongApp: 'Another app is subscribed to this account. Save the App ID that owns this token, then link again.',
    },
    webhook: {
      title: 'Register the webhook',
      lead: 'Meta calls this install at one address. The server checks that the address answers before it registers anything.',
      checkNow: 'Check again',
      checking: 'Checking the address…',
      okTitle: 'The address answers',
      okBody: 'Meta can reach {url}. Registration can run.',
      submit: 'Register the webhook',
      saving: 'Registering…',
      success: 'Meta has the callback URL and the messages field.',
      blockedTitle: 'This install has no public address yet',
      blockedBody: 'Meta cannot reach a localhost address, so the webhook stays unregistered. Open a public tunnel, set PUBLIC_BASE_URL, then press Check again.',
      emptyBody: 'PUBLIC_BASE_URL is empty. Set it to the https address of a tunnel, then press Check again.',
      localBody: 'PUBLIC_BASE_URL points at this machine, which Meta cannot reach. Point it at a tunnel address, then press Check again.',
      notHttpsBody: 'PUBLIC_BASE_URL must be an https address. A tunnel gives exactly that.',
      unreachableBody: 'The address did not answer. Check the tunnel is running, then press Check again.',
      rejectedBody: 'The address answered but rejected the handshake token. Check the install runs the same verify token, then press again.',
      wrongAnswerBody: 'The address answered with a different challenge. Check the dashboard proxy reaches the API, then press again.',
      cloudflaredTitle: 'cloudflared quick tunnel',
      cloudflaredBody: 'Run this on the host, copy the https address it prints, then set PUBLIC_BASE_URL to it.',
      cloudflaredCommand: 'cloudflared tunnel --url http://localhost:3001',
      tailscaleTitle: 'tailscale funnel',
      tailscaleBody: 'Run this on the host, then use the https address Tailscale prints.',
      tailscaleCommand: 'tailscale funnel 3001',
      afterTitle: 'Then set the value and recreate the stack',
      afterBody: 'docker compose up -d reads the new value. docker compose restart keeps the old one.',
      skip: 'Skip for now',
      skipHint: 'A badge stays until the address is set. Nothing else is lost.',
      verifyToken: 'Verify token for Meta',
      callbackUrl: 'Callback URL',
      copy: 'Copy',
      copied: 'Copied',
      badge: 'Cannot receive messages yet',
    },
    number: {
      title: 'Register the number',
      lead: 'A number is registered on the Cloud API once. Choose a six-digit PIN now; it is never stored or logged.',
      pinLabel: 'Six-digit PIN',
      pinHint: 'Six digits. Write it down; this page does not save it.',
      submit: 'Register the number',
      saving: 'Registering…',
      success: 'Meta registered the number. Send one message from your phone to prove it.',
      failed: 'Meta did not register the number. Read the message below and try again.',
      invalidPin: 'The PIN must be six digits. Enter the six digits you chose, then try again.',
    },
    proof: {
      title: 'Send one message to the number',
      lead: 'From your own phone, send any message to {number}. This page checks the inbox every few seconds.',
      waiting: 'Waiting for the message',
      waitingBody: 'No message has arrived yet. Check the number and send again.',
      received: 'Message received',
      receivedBody: 'The message reached this install. The agent is replying.',
      replied: 'The agent replied',
      repliedBody: 'Setup is done. The status card now shows Connected.',
      openInbox: 'Open the inbox',
      openDashboard: 'Open the dashboard',
      failed: 'The inbox could not be read. Check the API, then reload this page.',
    },
    status: {
      title: 'WhatsApp channel',
      connected: 'Connected',
      notConnected: 'Not connected',
      tokenExpiring: 'Token expires in {hours} hours',
      expiresAt: 'Expires {date}',
      neverExpires: 'This token does not expire',
      connect: 'Connect again',
      disconnect: 'Disconnect',
      open: 'Open the wizard',
      waba: 'Account {id}',
      phone: 'Number {id}',
      publicUrlMissing: 'Cannot receive messages yet',
      disconnectConfirm: 'Disconnect this number? Messages stop until you connect again.',
      disconnectYes: 'Disconnect',
      disconnectNo: 'Keep it',
      loadFailed: 'The channel status could not be read.',
      retry: 'Try again',
    },
    banner: {
      title: 'Create the owner account',
      action: 'Start the setup',
      checks: {
        database: 'Database',
        model: 'Endpoint model',
        containers: 'Containers',
      },
      ok: 'Ready',
      missing: 'Not configured',
      unknown: 'Unreachable',
      technical: {
        summary: 'Technical details',
        provider: 'Provider',
        readFrom: 'Read from',
      },
      loading: 'Checking this install…',
      failed: 'The install check could not be read. Reload the page, or sign in below if you already have an account.',
    },
  },
};

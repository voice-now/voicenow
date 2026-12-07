/**
 * D-24 — teks komersial/kredit yang dipakai lintas layar (meter kredit, kartu paket,
 * gerbang fitur, kartu kanal "Segera Hadir").
 *
 * Satu berkas berisi pasangan ID/EN seperti `meta-signup.ts` supaya kalimat yang
 * sama tidak disalin ke beberapa kamus halaman dan tidak pernah berbeda antar layar.
 * Angka tidak ditulis di sini — selalu datang dari `lib/d24.ts` dan diteruskan
 * sebagai `{placeholder}`.
 */

export const d24Id = {
  credits: {
    title: 'Kredit AI',
    creditUnit: 'kredit tersisa',
    cycleNow: 'Siklus kuota 30 hari berjalan',
    cycleEnds: 'Siklus berakhir {date}',
    topupIncluded: 'termasuk {n} kredit top-up',
    /** Kalimat manusia wajib: menit telepon ATAU balasan chat, bebas campur. */
    usagePhrase: 'Setara hingga {minutes} menit telepon atau {replies} balasan chat AI, bebas campur.',
    usageAria: 'Pemakaian kredit {pct} persen',
    usedNote: '{used} dari {total} kredit terpakai',
    percentUsed: '{pct}% terpakai',
    concurrency: 'Panggilan serentak: {active} dari {cap}',
    minutesLabel: 'Menit telepon',
    repliesLabel: 'Balasan chat',
    warningTitle: 'Kredit hampir habis (80%)',
    warningBody:
      'Sisa {minutes} menit telepon atau {replies} balasan chat AI. Saat kredit habis, AI berhenti dan pesan masuk tetap tersimpan di Inbox untuk dibalas staf.',
    exhaustedTitle: 'Kredit habis (100%)',
    exhaustedBody:
      'AI berhenti menjawab sampai kredit ditambah. Pesan masuk tetap tersimpan di Inbox untuk dibalas staf, dan telepon masuk tidak diangkat AI.',
    pausedTitle: 'AI berhenti karena kredit habis',
    pausedBody:
      'Pesan masuk tetap masuk ke Inbox untuk dibalas staf. Tambah kredit atau naik paket untuk menyalakan AI lagi.',
    topupCta: 'Tambah kredit',
    loading: 'Memuat saldo kredit…',
    loadFailed: 'Saldo kredit belum dapat dimuat. Pemakaian tetap tercatat di server.',
    unconfigured: 'Kredit belum tersedia di lingkungan ini. Hubungi tim bila berlangganan aktif.',
    auth: 'Masuk kembali untuk melihat saldo kredit.',
    network: 'Tidak terhubung ke server. Periksa koneksi lalu muat ulang.',
    retry: 'Muat ulang',
  },
  plans: {
    /** Kuota paket dalam bahasa manusia (dipakai kartu harga & Tagihan). */
    usage: 'Hingga {minutes} menit telepon atau {replies} balasan chat AI, bebas campur',
    creditsLine: '{credits} kredit per siklus 30 hari',
    channelsLine: '{n} nomor WhatsApp',
    channelsLineMulti: 'Hingga {n} channel',
    kbLine: 'Maksimal {n} dokumen/URL knowledge base',
    kbLineAdvanced: 'Knowledge base lanjutan',
    concurrencyLine: '{n} panggilan serentak',
    trialNote: 'Trial 300 kredit · 7 hari · 1× per nomor WhatsApp',
    foundingBadge: 'FOUNDING −50%',
    foundingNote:
      'FOUNDING −50% untuk 10 bisnis pertama, hanya Pro & Bisnis, hanya pembayaran pertama, dan tidak digabung dengan promo tahunan (non-stacking). Tidak berlaku untuk Starter maupun top-up.',
    foundingFirstMonthly: 'Pembayaran pertama bulanan: {price}',
    foundingFirstAnnual: 'Pembayaran pertama tahunan (non-stacking): {price}',
    annualNote: 'Tahunan: {price} — 12 siklus kuota 30 hari, bayar 10 bulan.',
    gatedBooking: 'VoiceNow Booking tersedia di Pro ke atas.',
    gatedDataCollection: 'Data Collection tersedia di Pro ke atas.',
    gatedMultiBranch: 'Multi-cabang tersedia di Bisnis.',
    gatedCloning: 'Instant Voice Cloning (suara brand) tersedia di Bisnis.',
    gatedAnalytics: 'Analisis tersedia di Pro ke atas.',
    gatedWebhook: 'Webhook/API/CRM tersedia di Bisnis.',
    upgradeCta: 'Lihat paket',
    inboxFallbackTitle: 'AI berhenti, staf tetap bisa membalas',
    inboxFallbackBody:
      'Saat kredit habis, AI berhenti menjawab dan pesan masuk tetap tersimpan di Inbox. Tim Anda bisa membalas manual tanpa biaya AI.',
    inboxToggleTitle: 'Balasan manual (Human Inbox fallback)',
    inboxToggleBody:
      'Pesan yang masuk saat AI berhenti tetap terlihat di Inbox. Balasan staf tidak memakai kredit.',
  },
  channels: {
    title: 'Kanal',
    whatsapp: 'WhatsApp Cloud API',
    activeNote: 'Aktif melalui Meta Embedded Signup.',
    soonTitle: 'Segera Hadir',
    soonNote: 'Belum bisa dibeli atau diaktifkan. Kami akan mengumumkan saat kanal ini siap.',
    messenger: 'Messenger',
    instagram: 'Instagram DM',
    tiktok: 'TikTok',
    soonAria: '{name} — segera hadir, belum tersedia',
  },
  demo: {
    unconfiguredTitle: 'Demo belum dikonfigurasi',
    unconfiguredBody:
      'Demo suara belum aktif di lingkungan ini. Anda tetap bisa meninggalkan nomor agar kami menghubungi saat demo siap.',
    signedUrlFailed: 'Demo belum dapat dimulai. Coba lagi beberapa saat lagi.',
    connecting: 'Menghubungkan ke agen demo…',
    notConfiguredShort: 'Demo belum tersedia',
  },
};

export type D24Dict = typeof d24Id;

export const d24En: D24Dict = {
  credits: {
    title: 'AI credits',
    creditUnit: 'credits left',
    cycleNow: '30-day quota cycle in progress',
    cycleEnds: 'Cycle ends {date}',
    topupIncluded: 'includes {n} top-up credits',
    usagePhrase: 'Good for up to {minutes} minutes of calls or {replies} AI chat replies, mixed freely.',
    usageAria: '{pct} percent of credits used',
    usedNote: '{used} of {total} credits used',
    percentUsed: '{pct}% used',
    concurrency: 'Concurrent calls: {active} of {cap}',
    minutesLabel: 'Call minutes',
    repliesLabel: 'Chat replies',
    warningTitle: 'Credits almost used up (80%)',
    warningBody:
      '{minutes} minutes of calls or {replies} AI chat replies left. When credits run out, the AI stops and incoming messages stay in the Inbox for your staff to answer.',
    exhaustedTitle: 'Credits used up (100%)',
    exhaustedBody:
      'The AI stops answering until credits are added. Incoming messages stay in the Inbox for your staff, and the AI does not pick up calls.',
    pausedTitle: 'AI paused because credits ran out',
    pausedBody:
      'Incoming messages still land in the Inbox for your staff to answer. Add credits or move up a plan to turn the AI back on.',
    topupCta: 'Add credits',
    loading: 'Loading credit balance…',
    loadFailed: 'The credit balance could not be loaded. Usage is still recorded on the server.',
    unconfigured: 'Credits are not available in this environment yet. Contact the team if your subscription is active.',
    auth: 'Sign in again to see your credit balance.',
    network: 'Not connected to the server. Check your connection and reload.',
    retry: 'Reload',
  },
  plans: {
    usage: 'Up to {minutes} minutes of calls or {replies} AI chat replies, mixed freely',
    creditsLine: '{credits} credits per 30-day cycle',
    channelsLine: '{n} WhatsApp number',
    channelsLineMulti: 'Up to {n} channels',
    kbLine: 'Up to {n} knowledge base documents/URLs',
    kbLineAdvanced: 'Advanced knowledge base',
    concurrencyLine: '{n} concurrent calls',
    trialNote: '300-credit trial · 7 days · once per WhatsApp number',
    foundingBadge: 'FOUNDING −50%',
    foundingNote:
      'FOUNDING −50% for the first 10 businesses, Pro & Business only, first payment only, and never stacked with the yearly promo (non-stacking). Not valid for Starter or top-ups.',
    foundingFirstMonthly: 'First monthly payment: {price}',
    foundingFirstAnnual: 'First yearly payment (non-stacking): {price}',
    annualNote: 'Yearly: {price} — 12 quota cycles of 30 days, pay for 10 months.',
    gatedBooking: 'VoiceNow Booking is available from Pro up.',
    gatedDataCollection: 'Data Collection is available from Pro up.',
    gatedMultiBranch: 'Multi-branch is available on Business.',
    gatedCloning: 'Instant Voice Cloning (brand voice) is available on Business.',
    gatedAnalytics: 'Analytics is available from Pro up.',
    gatedWebhook: 'Webhook/API/CRM is available on Business.',
    upgradeCta: 'See plans',
    inboxFallbackTitle: 'AI stops, staff can still reply',
    inboxFallbackBody:
      'When credits run out the AI stops answering and incoming messages stay in the Inbox. Your team can reply manually without AI charges.',
    inboxToggleTitle: 'Manual replies (Human Inbox fallback)',
    inboxToggleBody:
      'Messages that arrive while the AI is stopped stay visible in the Inbox. Staff replies do not use credits.',
  },
  channels: {
    title: 'Channels',
    whatsapp: 'WhatsApp Cloud API',
    activeNote: 'Active through Meta Embedded Signup.',
    soonTitle: 'Coming soon',
    soonNote: 'Not purchasable or activatable yet. We will announce it when the channel is ready.',
    messenger: 'Messenger',
    instagram: 'Instagram DM',
    tiktok: 'TikTok',
    soonAria: '{name} — coming soon, not available yet',
  },
  demo: {
    unconfiguredTitle: 'Demo is not configured',
    unconfiguredBody:
      'The voice demo is not active in this environment yet. You can still leave your number and we will contact you when it is ready.',
    signedUrlFailed: 'The demo could not start. Please try again shortly.',
    connecting: 'Connecting to the demo agent…',
    notConfiguredShort: 'Demo not available yet',
  },
};

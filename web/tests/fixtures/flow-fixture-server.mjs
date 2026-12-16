// Fixture API untuk uji browser layar revamp (REVAMP-FLOW-20261117).
//
// Menyediakan Supabase auth palsu dan endpoint alur+otomasi dengan keadaan di
// memori, supaya klik/isi/simpan/reload bisa diuji tanpa menyentuh DB bersama.
// Route yang tidak dikenal menjawab 200 dengan objek kosong supaya shell console
// tetap merender; uji hanya mengassert elemen yang memang dibangun di sini.
//
// Pakai: node web/tests/fixtures/flow-fixture-server.mjs 3427
import http from 'node:http';

const PORT = Number(process.argv[2] || 3427);

const NEED_LIBRARY = {
  reservasi: {
    name: 'Reservasi meja',
    when: ['reservasi', 'pesan meja'],
    sample: 'Saya mau reservasi meja untuk empat orang besok malam.',
    fields: [
      { key: 'jumlah', label: 'Jumlah orang', type: 'number', unit: 'orang', req: true, max: 10, ask: 'Untuk berapa orang?', sample: '4' },
      { key: 'tanggal', label: 'Tanggal', type: 'date', req: true, ask: 'Untuk tanggal berapa?', sample: 'besok' },
      { key: 'jam', label: 'Jam', type: 'time', req: true, ask: 'Jam berapa kira-kira?', sample: 'jam tujuh malam' },
      { key: 'nama', label: 'Nama', type: 'text', req: true, ask: 'Atas nama siapa?', sample: 'Rina' },
    ],
    action: 'capture',
  },
  acara: {
    name: 'Acara privat',
    when: ['acara', 'ulang tahun'],
    sample: 'Bisa untuk acara ulang tahun kantor?',
    fields: [
      { key: 'jumlah', label: 'Jumlah orang', type: 'number', unit: 'orang', req: true, ask: 'Kira-kira berapa orang?', sample: '10' },
      { key: 'nama', label: 'Nama', type: 'text', req: true, ask: 'Atas nama siapa?', sample: 'Rina' },
    ],
    action: 'capture',
  },
  hubungi: {
    name: 'Minta dihubungi',
    when: ['hubungi saya', 'telepon balik'],
    sample: 'Tolong hubungi saya nanti.',
    fields: [{ key: 'nama', label: 'Nama', type: 'text', req: true, ask: 'Atas nama siapa?', sample: 'Rina' }],
    action: 'capture',
  },
  brosur: {
    name: 'Kirim brosur',
    when: ['brosur', 'daftar menu'],
    sample: 'Boleh minta daftar menunya?',
    fields: [],
    action: 'link',
  },
};

const DEFAULT_RULES = { afterHours: 'capture', silence: true, spam: true };

function buildFlow(template = 'receptionist') {
  const libs = template === 'blank' ? [] : ['reservasi', 'acara', 'hubungi'];
  return {
    version: 1,
    template,
    needs: libs.map((lib, i) => ({
      id: `n_${lib}_${i + 1}`,
      lib,
      on: true,
      link: '',
      automation: '',
      ...JSON.parse(JSON.stringify(NEED_LIBRARY[lib])),
    })),
    rules: { ...DEFAULT_RULES },
  };
}

const state = {
  teamPhone: '',
  flow: buildFlow('receptionist'),
  publishedFlow: buildFlow('receptionist'),
  published: false,
  automations: [
    {
      id: '11111111-1111-4111-8111-111111111111',
      template_id: 'followup_info',
      status: 'draft',
      audience: 'customer',
      live: { name: 'Kirim info lanjutan lewat WhatsApp', trigger: { type: 'agent' }, steps: [
        { id: 's1', type: 'message', text: 'Halo {nama}, ini info yang Anda minta: [tautan info]' },
        { id: 's2', type: 'notify', text: 'Info lanjutan terkirim ke {nama}.' },
      ] },
      draft: { name: 'Kirim info lanjutan lewat WhatsApp', trigger: { type: 'agent' }, steps: [
        { id: 's1', type: 'message', text: 'Halo {nama}, ini info yang Anda minta: [tautan info]' },
        { id: 's2', type: 'notify', text: 'Info lanjutan terkirim ke {nama}.' },
      ] },
      activated_at: null,
      updated_at: '2026-11-17T00:00:00Z',
    },
  ],
  publishes: 0,
  dryRuns: [],
};

const PLACEHOLDER = /\[[^\]]+\]/;
const VAR_RE = /\{([a-z_]+)\}/g;

function issuesOf(version) {
  const out = {};
  const trigger = [];
  if (!String(version?.name || '').trim()) trigger.push('Beri nama otomasi.');
  if (!(version?.steps || []).length) trigger.push('Tambahkan minimal satu langkah.');
  if (trigger.length) out.trigger = trigger;
  const walk = (steps) => steps.flatMap((s) => [s, ...walk(s.yes || []), ...walk(s.no || [])]);
  for (const step of walk(version?.steps || [])) {
    const messages = [];
    if (step.type === 'message' || step.type === 'notify' || step.type === 'ask') {
      const text = String(step.text || '');
      if (!text.trim()) messages.push('Isi pesannya.');
      const hole = PLACEHOLDER.exec(text);
      if (hole) messages.push(`Ganti isian ${hole[0]}.`);
      for (const m of text.matchAll(VAR_RE)) {
        if (!['bisnis', 'jam_buka', 'nama', 'nomor', 'kebutuhan', 'jawaban'].includes(m[1])) {
          messages.push(`Variabel {${m[1]}} tidak tersedia untuk pemicu ini.`);
        }
      }
    }
    if (messages.length) out[step.id] = messages;
  }
  return out;
}

const CATALOG = {
  fieldTypes: [
    { id: 'text', label: 'Teks' }, { id: 'number', label: 'Angka' },
    { id: 'date', label: 'Tanggal' }, { id: 'time', label: 'Jam' },
    { id: 'choice', label: 'Pilihan' }, { id: 'yesno', label: 'Ya atau tidak' },
    { id: 'phone', label: 'Nomor telepon' },
  ],
  actions: [
    { id: 'capture', label: 'Catat permintaan', desc: 'Masuk ke papan Perlu keputusan.' },
    { id: 'handoff', label: 'Teruskan ke staf', desc: 'Ditandai perlu bantuan staf.' },
    { id: 'link', label: 'Kirim tautan', desc: 'Agen mengirim tautan lewat WhatsApp.' },
    { id: 'answer', label: 'Jawab saja', desc: 'Dijawab dari Pengetahuan tanpa mencatat.' },
  ],
  needLibrary: NEED_LIBRARY,
  agentTemplates: [
    { id: 'receptionist', name: 'Resepsionis', icon: 'phone', desc: 'Menjawab pertanyaan dan mencatat permintaan.', goal: 'mencatat permintaan' },
    { id: 'support', name: 'Layanan pelanggan', icon: 'message', desc: 'Menampung keluhan, lalu meneruskan ke staf.', goal: 'menampung keluhan' },
    { id: 'sales', name: 'Penjualan', icon: 'chart', desc: 'Melayani calon pembeli dan mencatat minat.', goal: 'melayani calon pembeli' },
    { id: 'blank', name: 'Mulai dari nol', icon: 'plus', desc: 'Atur sendiri kebutuhannya nanti.', goal: 'menjawab pertanyaan' },
  ],
  rules: [
    { id: 'afterHours', kind: 'choice', title: 'Di luar jam layanan', desc: 'Yang dilakukan agen bila tutup.', options: [{ id: 'capture', label: 'Tetap catat' }, { id: 'info', label: 'Sampaikan jam buka' }] },
    { id: 'silence', kind: 'toggle', title: 'Pelanggan diam', desc: 'Agen bertanya sekali.' },
    { id: 'spam', kind: 'toggle', title: 'Panggilan penawaran', desc: 'Ditutup sopan.' },
    { id: 'human', kind: 'locked', title: 'Minta bicara dengan orang', desc: 'Diteruskan ke staf.' },
    { id: 'noPromise', kind: 'locked', title: 'Tanpa janji ketersediaan atau harga', desc: 'Tim yang mengonfirmasi.' },
    { id: 'privacy', kind: 'locked', title: 'Data sensitif', desc: 'Tidak pernah meminta OTP.' },
  ],
  verticals: [{ id: 'restaurant', label: 'Restoran' }],
};

const TEMPLATES = [
  { id: 'call_summary', cat: 'call', name: 'Ringkasan panggilan ke WhatsApp Anda', desc: 'Setiap panggilan selesai, ringkasannya dikirim.', benefit: 'Anda tahu isi setiap panggilan.', trigger: { type: 'call_ended', outcome: 'all' }, audience: 'team', how_it_works: ['Pemicu panggilan selesai.', 'Kabari tim.'] },
  { id: 'dropped_call', cat: 'call', name: 'Sapa lagi panggilan yang terputus', desc: 'Pelanggan yang menutup sebelum selesai dikirimi pesan.', benefit: 'Pelanggan tidak hilang.', trigger: { type: 'call_dropped' }, audience: 'customer', how_it_works: ['Pemicu panggilan terputus.'] },
  { id: 'reminder', cat: 'request', name: 'Pengingat sehari sebelumnya', desc: 'Pelanggan diingatkan sehari sebelumnya.', benefit: 'Slot batal cepat ketahuan.', trigger: { type: 'request_confirmed' }, audience: 'customer', how_it_works: ['Pemicu permintaan dikonfirmasi.'] },
  { id: 'stale', cat: 'request', name: 'Ingatkan permintaan yang belum diputuskan', desc: 'Bila 30 menit belum dikonfirmasi, tim dikabari.', benefit: 'Permintaan tidak tenggelam.', trigger: { type: 'request_new' }, audience: 'team', how_it_works: ['Pemicu permintaan baru.'] },
  { id: 'csat', cat: 'request', name: 'Tanya kepuasan setelah selesai', desc: 'Pelanggan diminta memberi nilai.', benefit: 'Keluhan terdengar lebih awal.', trigger: { type: 'request_done' }, audience: 'customer', how_it_works: ['Pemicu permintaan selesai.'] },
  { id: 'followup_info', cat: 'agent', name: 'Kirim info lanjutan lewat WhatsApp', desc: 'Dipanggil agen saat pelanggan butuh info tertulis.', benefit: 'Detail tertulis tanpa menunggu staf.', trigger: { type: 'agent' }, audience: 'customer', how_it_works: ['Pemicu dipanggil agen.'] },
  { id: 'webhook', cat: 'system', name: 'Kirim permintaan ke sistem lain', desc: 'Setiap permintaan baru dikirim ke alamat web Anda.', benefit: 'Data ikut tercatat.', trigger: { type: 'request_new' }, audience: 'system', how_it_works: ['Pemicu permintaan baru.'] },
];

const STEP_TYPES = {
  message: { label: 'Kirim pesan WhatsApp', desc: 'Pesan ke pelanggan.', icon: 'send' },
  ask: { label: 'Tanya pelanggan', desc: 'Kirim pertanyaan dan tunggu jawaban.', icon: 'help' },
  notify: { label: 'Kabari tim', desc: 'Pesan ke tim Anda.', icon: 'bell' },
  wait: { label: 'Tunggu', desc: 'Jeda sebelum langkah berikutnya.', icon: 'clock' },
  branch: { label: 'Cabang kondisi', desc: 'Pilih jalur berdasarkan data.', icon: 'branch' },
  hours: { label: 'Cek jam layanan', desc: 'Jalur dalam dan di luar jam buka.', icon: 'calendar' },
  update: { label: 'Ubah permintaan', desc: 'Ganti status permintaan.', icon: 'edit' },
  webhook: { label: 'Kirim ke sistem lain', desc: 'Kirim data ke alamat web Anda.', icon: 'link' },
  run: { label: 'Jalankan otomasi lain', desc: 'Lanjut ke otomasi lain.', icon: 'flow' },
};

function json(res, status, body) {
  const payload = JSON.stringify(body);
  res.writeHead(status, {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': '*',
    'Access-Control-Allow-Headers': '*',
    'Access-Control-Allow-Methods': '*',
    'Cache-Control': 'no-store',
  });
  res.end(payload);
}

const SESSION = {
  access_token: 'fixture-access-token',
  token_type: 'bearer',
  expires_in: 3600,
  refresh_token: 'fixture-refresh-token',
  user: { id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', email: 'owner@contoh.id', aud: 'authenticated' },
};

function automationView(a) {
  return {
    id: a.id,
    template_id: a.template_id,
    status: a.status,
    audience: a.audience,
    live: a.live,
    draft: a.draft,
    dirty: JSON.stringify(a.live) !== JSON.stringify(a.draft),
    runs_7d: a.status === 'active' ? 19 : 0,
    activated_at: a.activated_at,
    updated_at: a.updated_at,
  };
}

const server = http.createServer((req, res) => {
  const url = new URL(req.url, `http://127.0.0.1:${PORT}`);
  let body = '';
  req.on('data', (chunk) => { body += chunk; });
  req.on('end', () => {
    let parsed = {};
    try { parsed = body ? JSON.parse(body) : {}; } catch { parsed = {}; }

    if (req.method === 'OPTIONS') return json(res, 204, {});

    if (url.pathname === '/fixture/reset' && req.method === 'POST') {
      state.teamPhone = '';
      state.flow = buildFlow('receptionist');
      state.publishedFlow = buildFlow('receptionist');
      state.published = false;
      state.publishes = 0;
      state.dryRuns = [];
      return json(res, 200, { reset: true });
    }

    // --- auth ---
    if (url.pathname === '/auth/v1/token') return json(res, 200, SESSION);
    if (url.pathname === '/auth/v1/user') return json(res, 200, SESSION.user);
    if (url.pathname.startsWith('/auth/v1/logout')) return json(res, 204, {});
    if (url.pathname === '/api/team/self') {
      return json(res, 200, { actor: { user_id: SESSION.user.id, tenant_id: 'tttttttt-tttt-4ttt-8ttt-tttttttttttt', role: 'owner' }, invitations: [] });
    }
    if (url.pathname === '/api/prelaunch/status') {
      return json(res, 200, { enabled: false, status: "open", closed: false, verdict: "open", launch_at: null });
    }
    if (url.pathname.startsWith('/rest/v1/profiles')) {
      return json(res, 200, [{ id: SESSION.user.id, role: 'owner', email: SESSION.user.email }]);
    }
    if (url.pathname.startsWith('/rest/v1/tenants')) {
      return json(res, 200, [{
        id: 'tttttttt-tttt-4ttt-8ttt-tttttttttttt', name: 'Warung Sari', vertical: 'restaurant',
        draft_admin_phone: state.teamPhone,
        status: state.published ? 'awaiting_qr' : 'draft', owner_id: SESSION.user.id,
      }]);
    }
    if (url.pathname.startsWith('/rest/v1/')) return json(res, 200, []);

    // --- alur agen ---
    if (url.pathname === '/api/agents/me/flow' && req.method === 'GET') {
      const checks = [];
      if (!state.flow.needs.filter((n) => n.on).length) {
        checks.push({ level: 'warn', code: 'no_active_needs', text: 'Belum ada kebutuhan aktif. Agen hanya menjawab dari Pengetahuan.' });
      }
      for (const need of state.flow.needs) {
        if (need.action === 'link' && !/^https?:\/\//.test(need.link || '')) {
          checks.push({
            level: 'error',
            need: need.id,
            code: 'link_missing',
            params: { name: need.name },
            text: `${need.name}: isi tautan yang dikirim, diawali https://`,
          });
        }
      }
      return json(res, 200, {
        tenant_id: 'tttttttt-tttt-4ttt-8ttt-tttttttttttt',
        draft: state.flow,
        published: state.publishedFlow,
        draft_migrated: false,
        published_migrated: false,
        dirty: JSON.stringify(state.flow) !== JSON.stringify(state.publishedFlow),
        checks,
        context: {
          name: 'Warung Sari', vertical: 'restaurant', hours_ready: true,
          admin_channel_ready: true, admin_channel: 'email', automation_enabled: true,
        },
        template_libs: {
          receptionist: ['Reservasi meja', 'Acara privat', 'Minta dihubungi'],
          support: ['Keluhan', 'Minta dihubungi'],
          sales: ['Harga', 'Brosur'],
          blank: [],
        },
        catalog: CATALOG,
      });
    }
    if (url.pathname === '/api/agents/me/flow' && req.method === 'PATCH') {
      state.flow = parsed.flow || state.flow;
      return json(res, 200, {
        draft: state.flow,
        published: state.publishedFlow,
        dirty: JSON.stringify(state.flow) !== JSON.stringify(state.publishedFlow),
        checks: [],
      });
    }
    if (url.pathname === '/api/agents/me/flow/preview') {
      return json(res, 200, {
        flow: parsed.flow || state.flow,
        instructions: '# Konteks\nAnda agen, asisten suara Warung Sari (restoran).\n\n## LANGKAH_PANGGILAN\n1. Menyapa\n2. Mengenali kebutuhan\n3. Menanyakan data\n4. Menindaklanjuti\n5. Setelah panggilan',
      });
    }
    if (url.pathname === '/api/agents/me/flow/uji') {
      // Tiruan jawaban server nyata (src/flow/trace.py) untuk uji browser:
      // bentuknya sama, isinya deterministik supaya pemeriksaan stabil.
      const utterances = Array.isArray(parsed.utterances) ? parsed.utterances : [];
      const turns = utterances.map((caller, index) => {
        const first = index === 0;
        const saidNumber = /empat|4|lima|dua|tiga/.test(String(caller));
        const t = { caller };
        if (first) {
          t.need_id = 'n_reservasi_1';
          t.need_name = 'Reservasi meja';
          t.detected_from = 'Reservasi meja';
        }
        if (saidNumber) t.read = ['Jumlah orang = 4'];
        if (!saidNumber && index > 0) {
          t.asked_key = 'jumlah';
          t.asked_label = 'Jumlah orang';
          t.question = 'Untuk berapa orang?';
        }
        t.next_question = saidNumber ? 'Jam berapa kira-kira?' : 'Untuk berapa orang?';
        t.hint = [
          '## DATA_SATU_GILIRAN',
          saidNumber
            ? '- Sudah disebut pelanggan, jangan tanyakan lagi: Jumlah orang.'
            : '- Tanyakan satu ini saja sekarang: "Untuk berapa orang?" (Jumlah orang).',
        ];
        return t;
      });
      return json(res, 200, {
        turns,
        need_name: turns.length ? 'Reservasi meja' : '',
        asked: turns.filter((t) => t.asked_key).map((t) => t.asked_key),
        known: {},
        stopped: '',
        next_question: turns.length ? turns[turns.length - 1].next_question : '',
        escalates: false,
        escalates_reason: '',
        escalates_label: '',
        greeting: 'Halo, terima kasih sudah menghubungi Warung Sari. Ada yang bisa saya bantu?',
        vertical_label: 'restoran',
        evidence: {
          engine: 'runtime',
          uses_live_decision_code: true,
          uses_language_model: false,
          note: 'Jejak ini berasal dari kode keputusan yang sama dengan panggilan hidup.',
        },
        draft: true,
      });
    }
    if (url.pathname === '/api/onboarding/template' || url.pathname === '/api/agents/me/flow/apply-template') {
      if (url.pathname === '/api/onboarding/template') {
        if (!/^\+[1-9][0-9]{7,14}$/.test(parsed.admin_phone || '')) {
          return json(res, 422, { detail: 'invalid_notification_phone' });
        }
        state.teamPhone = parsed.admin_phone;
      }
      state.flow = buildFlow(parsed.template || 'receptionist');
      return json(res, 200, { draft: state.flow, checks: [], automations_installed: ['followup_info'], notes: [] });
    }
    if (url.pathname === '/api/agents/me/publish' && req.method === 'POST') {
      state.publishedFlow = JSON.parse(JSON.stringify(state.flow));
      state.published = true;
      state.publishes += 1;
      return json(res, 200, { ok: true, provider_synced: true, published_at: '2026-11-17T00:00:00Z' });
    }
    if (url.pathname === '/api/agents/me') {
      return json(res, 200, {
        tenant_id: 'tttttttt-tttt-4ttt-8ttt-tttttttttttt',
        name: 'Warung Sari',
        status: state.published ? 'awaiting_qr' : 'draft',
        draft: { greeting: 'Halo, Warung Sari.', kb_basic: { business_hours: 'Setiap hari 10:00-22:00' } },
        published: state.published ? { greeting: 'Halo, Warung Sari.' } : {},
        workflow: {},
        published_at: state.published ? '2026-11-17T00:00:00Z' : null,
        provider_published_at: state.published ? '2026-11-17T00:00:00Z' : null,
        dirty: false,
        readiness: [],
        wa_status: 'offline',
      });
    }

    // --- otomasi ---
    if (url.pathname === '/api/automations' && req.method === 'GET') {
      return json(res, 200, { items: state.automations.map(automationView), categories: [{ id: 'all', label: 'Semua' }] });
    }
    if (url.pathname === '/api/automations/templates') {
      return json(res, 200, {
        items: TEMPLATES,
        categories: [
          { id: 'all', label: 'Semua' }, { id: 'call', label: 'Setelah panggilan' },
          { id: 'request', label: 'Permintaan' }, { id: 'agent', label: 'Dipanggil agen' },
          { id: 'system', label: 'Sistem lain' },
        ],
        triggers: {
          call_ended: { label: 'Panggilan selesai', desc: 'Setiap kali agen selesai menjawab panggilan.', vars: ['nama', 'nomor', 'ringkasan', 'durasi', 'hasil'], request: false },
          request_new: { label: 'Permintaan baru', desc: 'Permintaan baru dicatat.', vars: ['nama', 'nomor', 'kebutuhan', 'tautan'], request: true },
          agent: { label: 'Dipanggil agen', desc: 'Agen menjalankannya di tengah percakapan.', vars: ['nama', 'nomor', 'kebutuhan'], request: false },
        },
        stepTypes: STEP_TYPES,
        stepDefaults: {
          message: { text: '' }, ask: { text: '', answer: 'choice', options: ['Ya', 'Tidak'], timeout: 6, timeoutUnit: 'jam', yes: [], no: [] },
          notify: { text: '' }, wait: { mode: 'for', amount: 30, unit: 'menit', at: '10:00' },
          branch: { var: 'jawaban', op: 'eq', value: '', yes: [], no: [] }, hours: { yes: [], no: [] },
          update: { status: 'cancelled' }, webhook: { url: '' }, run: { target: '' },
        },
        lanes: { ask: ['Dijawab', 'Tidak dijawab'], branch: ['Ya', 'Tidak'], hours: ['Dalam jam buka', 'Di luar jam'] },
        vars: { nama: 'Nama pelanggan', bisnis: 'Nama bisnis', jam_buka: 'Jam buka', jawaban: 'Jawaban pelanggan' },
        answerTypes: [{ id: 'choice', label: 'Pilihan' }, { id: 'yesno', label: 'Ya atau tidak' }, { id: 'rating', label: 'Nilai 1 sampai 5' }],
        ops: [{ id: 'eq', label: 'sama dengan' }, { id: 'neq', label: 'bukan' }],
        updateStatuses: [{ id: 'completed', label: 'Selesai' }, { id: 'cancelled', label: 'Dibatalkan' }],
        waitUnits: ['menit', 'jam', 'hari'],
      });
    }
    if (url.pathname === '/api/automations' && req.method === 'POST') {
      const version = {
        name: 'Draf otomasi baru',
        trigger: { type: 'request_new' },
        steps: [{ id: 's1', type: 'message', text: 'Halo {nama}, ini info yang Anda minta: [tautan info]' }],
      };
      const row = {
        id: `2222222${state.automations.length}-2222-4222-8222-222222222222`,
        template_id: parsed.template_id || null,
        status: 'draft',
        audience: parsed.template_id === 'call_summary' ? 'team' : 'customer',
        live: version, draft: version, activated_at: null, updated_at: '2026-11-17T00:00:00Z',
      };
      state.automations.push(row);
      return json(res, 200, automationView(row));
    }
    const autoMatch = url.pathname.match(/^\/api\/automations\/([0-9a-f-]+)(\/[a-z-]+)?$/);
    if (autoMatch) {
      const [, id, action] = autoMatch;
      const row = state.automations.find((a) => a.id === id);
      if (!row) return json(res, 404, { detail: 'otomasi tidak ditemukan' });
      if (!action && req.method === 'GET') {
        const issues = issuesOf(row.draft);
        return json(res, 200, {
          ...automationView(row),
          issues,
          requirements: [],
          how_it_works: ['Pemicu permintaan baru.', 'Kirim pesan WhatsApp.'],
        });
      }
      if (!action && req.method === 'PATCH') {
        if (parsed.version) row.draft = parsed.version;
        return json(res, 200, automationView(row));
      }
      if (action === '/activate') {
        const issues = issuesOf(row.draft);
        const errors = Object.values(issues).flat();
        if (errors.length) {
          return json(res, 409, { detail: { message: 'otomasi belum bisa diaktifkan', errors, issues } });
        }
        row.live = JSON.parse(JSON.stringify(row.draft));
        row.status = 'active';
        row.activated_at = '2026-11-17T00:00:00Z';
        return json(res, 200, automationView(row));
      }
      if (action === '/off') {
        row.status = 'off';
        return json(res, 200, automationView(row));
      }
      if (action === '/dry-run') {
        const answers = parsed.answers || {};
        const steps = (row.draft.steps || []).map((s, i) => ({
          id: s.id, type: s.type,
          status: s.type === 'ask' && !answers[s.id] ? 'waiting' : 'done',
          text: String(s.text || '').replace(/\{nama\}/g, 'Rina'),
          detail: s.type === 'ask' ? `jawaban uji: ${answers[s.id] ?? '—'}` : '',
        }));
        state.dryRuns.push(answers);
        return json(res, 200, {
          result: { status: steps.some((s) => s.status === 'waiting') ? 'waiting' : 'done', steps, variables: {} },
          would_send: [{ channel: 'whatsapp', to: '0812-0000-0001', text: 'Halo Rina, ini info yang Anda minta: [tautan info]' }],
          note: 'Uji tidak mengirim apa pun. Nomor dan nama di bawah adalah contoh.',
        });
      }
    }

    // --- data shell console: bentuk yang diharapkan komponen (bukan objek kosong) ---
    if (url.pathname === '/api/ops/state') {
      return json(res, 200, { open_tickets: [], escalated: [], counts: {}, generated_at: '2026-11-17T00:00:00Z' });
    }
    if (url.pathname === '/api/tickets') return json(res, 200, []);
    if (url.pathname === '/api/calls') return json(res, 200, { items: [], total: 0 });
    if (url.pathname === '/api/billing/quota') {
      return json(res, 200, { plan_minutes: 100, used_total: 12, remaining: 88, cutoff: false, overage_minutes: 0 });
    }
    if (url.pathname === '/api/personas') return json(res, 200, { personas: [] });
    if (url.pathname === '/api/voices') return json(res, 200, { voices: [] });
    if (url.pathname === '/api/analytics/summary') {
      return json(res, 200, { terjawab: 0, reservasi_dibuat: 0, menit: 0, rentang: '7d' });
    }
    if (url.pathname === '/api/tenant/wa-status') return json(res, 200, { status: 'offline' });
    if (url.pathname === '/api/demo/status') return json(res, 200, { enabled: false, remaining: 0 });
    if (url.pathname === '/api/integrations') return json(res, 200, {
      whatsapp: { status: 'offline', connected: false }, webrtc: { enabled: true },
      pos: { status: 'not_connected' },
      calendar: { status: 'not_connected', enabled: false, calendar_id: null, draft: null },
      webhook_url: '',
    });
    if (url.pathname === '/api/tenant/chats') return json(res, 200, { items: [] });
    if (url.pathname === '/api/settings/business') {
      return json(res, 200, { agent_paused: false, notify_prefs: {}, business_hours: 'Setiap hari 10:00-22:00' });
    }

    // --- route console lain: jawab kosong supaya shell tetap merender ---
    if (url.pathname.startsWith('/api/')) {
      if (req.method === 'GET') return json(res, 200, {});
      return json(res, 200, {});
    }

    return json(res, 404, { error: `fixture: no route ${req.method} ${url.pathname}` });
  });
});

server.listen(PORT, '127.0.0.1', () => {
  console.log(`flow fixture listening on http://127.0.0.1:${PORT}`);
});

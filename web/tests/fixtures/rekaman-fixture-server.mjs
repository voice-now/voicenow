// Fixture backend untuk browser-acceptance admin rekaman (D5/W01;
// R4-04 — VOICE-REFACTOR-RUN4-20261108).
// Run: node tests/fixtures/rekaman-fixture-server.mjs <port>
// Semua state IN-MEMORY di proses ini; tanpa DB/cloud/Supabase nyata.
// Adapter fixture: auth (Supabase REST profiles) + API dashboard + upload
// pending + publish final dengan CAS expected_updated_at (409) + request log
// /fixture/log (disanitasi: tanpa body audio).
//
// R4-04 (barrier deterministik):
//  - /fixture/hold  {name, path, method?, count} — request berikutnya yang
//    cocok DITAHAN (tidak dijawab) sampai /fixture/release {name}. Test
//    menunggu /fixture/holds membuktikan "request A sudah masuk dan tertahan"
//    sebelum melanjutkan — bukan sleep terhadap delay.
//  - Audio preview DIBERI IDENTITAS: durasi unik per request (1.0 + 0.5·n dtk)
//    — durasi clip ter-decode (rendered <audio>.duration) membuktikan blob
//    mana yang menang tanpa harus membaca byte dari DOM.
import http from 'node:http';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const PORT = Number(process.argv[2] || 3418);
const log = [];
// W01: kontrol deterministik — peran profil, injeksi kegagalan, delay, hold.
const controls = {
  profileRole: 'admin', failAudio: 0, failPut: 0, failPreview: 0, delays: [],
  holds: [], previewSeq: 0,
};
// request yang sedang DITAHAN oleh hold barrier
const held = [];
const wav = fs.readFileSync(path.join(path.dirname(fileURLToPath(import.meta.url)), 'fixture-tone.wav'));

let now = Date.now();
const iso = () => new Date(now++).toISOString();
const conns = new Map();
function seed() {
  conns.set('demo-alkes-01', {
    slug: 'demo-alkes-01', use_case: 'retail', locale: 'id',
    title: 'Demo Alkes 01', is_sample: false,
    turns: [
      { at: 0, role: 'agent', text: 'Selamat pagi, dengan Alkes Sehat.', emotion: 'neutral' },
      { at: 2, role: 'caller', text: 'saya mau tanya harga masker', },
    ],
    audio_url: `http://127.0.0.1:${PORT}/fixture/audio/published.wav`, duration_sec: 2.1,
    created_at: iso(), updated_at: iso(),
  });
}
seed();

// R4-04: WAV sine deterministik di memori — durasi & frekuensi = identitas
// blob yang dilayani (mono 16-bit 8 kHz; header 44 byte).
function genWav(seconds, freq) {
  const rate = 8000;
  const n = Math.max(1, Math.round(seconds * rate));
  const buf = Buffer.alloc(44 + n * 2);
  buf.write('RIFF', 0); buf.writeUInt32LE(36 + n * 2, 4); buf.write('WAVE', 8);
  buf.write('fmt ', 12); buf.writeUInt32LE(16, 16); buf.writeUInt16LE(1, 20);
  buf.writeUInt16LE(1, 22); buf.writeUInt32LE(rate, 24); buf.writeUInt32LE(rate * 2, 28);
  buf.writeUInt16LE(2, 32); buf.writeUInt16LE(16, 34); buf.write('data', 36);
  buf.writeUInt32LE(n * 2, 40);
  for (let i = 0; i < n; i++) {
    const v = Math.round(Math.sin((2 * Math.PI * freq * i) / rate) * 12000);
    buf.writeInt16LE(v, 44 + i * 2);
  }
  return buf;
}

// W01: dashboard (3418) memanggil fixture lintas origin — CORS eksplisit.
const CORS = {
  'Access-Control-Allow-Origin': req_origin_or_star,
  'Access-Control-Allow-Credentials': 'true',
  'Access-Control-Allow-Headers': 'authorization, x-client-info, apikey, content-type, prefer, x-requested-with',
  'Access-Control-Allow-Methods': 'GET, POST, PUT, DELETE, OPTIONS',
};
function req_origin_or_star() { return '*'; }

const json = (res, code, body) => {
  const buf = JSON.stringify(body);
  res.writeHead(code, { ...CORS, 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(buf) });
  res.end(buf);
};
const readBody = (req) => new Promise((resolve) => {
  const chunks = [];
  req.on('data', (c) => chunks.push(c));
  req.on('end', () => resolve(Buffer.concat(chunks)));
});

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, `http://127.0.0.1:${PORT}`);
  const entry = { t: new Date().toISOString(), method: req.method, path: url.pathname, status: 0 };
  if (req.method === 'OPTIONS') {
    res.writeHead(204, {
      'Access-Control-Allow-Origin': req.headers.origin || '*',
      'Access-Control-Allow-Credentials': 'true',
      'Access-Control-Allow-Headers': req.headers['access-control-request-headers'] || 'authorization, x-client-info, apikey, content-type, prefer',
      'Access-Control-Allow-Methods': 'GET, POST, PUT, DELETE, OPTIONS',
    });
    res.end();
    return;
  }
  if (req.headers.origin) CORS['Access-Control-Allow-Origin'] = req.headers.origin;
  try {
    // W01-j/h/g/f: kontrol test sebelum routing (selalu tersedia).
    if (url.pathname === '/fixture/controls' && req.method === 'POST') {
      const body = JSON.parse((await readBody(req)).toString() || '{}');
      if (body.profileRole) controls.profileRole = String(body.profileRole);
      if (body.failAudio !== undefined) controls.failAudio = Number(body.failAudio) || 0;
      if (body.failPut !== undefined) controls.failPut = Number(body.failPut) || 0;
      if (body.failPreview !== undefined) controls.failPreview = Number(body.failPreview) || 0;
      if (body.delay) {
        controls.delays.push({ path: String(body.delay.path), ms: Number(body.delay.ms) || 0, count: Number(body.delay.count) || 1 });
      }
      if (body.hold) {
        controls.holds.push({
          name: String(body.hold.name || 'hold'), path: String(body.hold.path),
          method: body.hold.method ? String(body.hold.method) : null,
          count: Number(body.hold.count) || 1,
        });
      }
      entry.status = 200; json(res, 200, controls); log.push(entry); return;
    }
    if (url.pathname === '/fixture/hold' && req.method === 'POST') {
      const body = JSON.parse((await readBody(req)).toString() || '{}');
      controls.holds.push({ name: String(body.name || 'hold'), path: String(body.path), method: body.method ? String(body.method) : null, count: Number(body.count) || 1 });
      entry.status = 200; json(res, 200, { holds: controls.holds, held: held.map((h) => ({ name: h.name, path: h.path, method: h.method, aborted: h.aborted })) }); log.push(entry); return;
    }
    if (url.pathname === '/fixture/release' && req.method === 'POST') {
      const body = JSON.parse((await readBody(req)).toString() || '{}');
      const name = String(body.name || '');
      let released = 0;
      for (const h of held) {
        if ((h.name === name || !name) && !h.released) { h.released = true; h.release(); released += 1; }
      }
      entry.status = 200; json(res, 200, { released }); log.push(entry); return;
    }
    if (url.pathname === '/fixture/holds' && req.method === 'GET') {
      entry.status = 200;
      json(res, 200, {
        held: held.map((h) => ({ name: h.name, path: h.path, method: h.method, t: h.t, aborted: !!h.aborted, released: !!h.released })),
        holds: controls.holds,
      });
      log.push(entry); return;
    }
    const dly = controls.delays.find((d) => d.count > 0 && url.pathname === d.path);
    if (dly) { dly.count -= 1; await new Promise((r) => setTimeout(r, dly.ms)); }
    // R4-04: hold barrier — request cocok DITAHAN sampai di-release. Entry
    // held terlihat via /fixture/holds; client-abort tercatat (bukti owner
    // baru menggugurkan request lama, bukan membiarkannya selesai).
    const hold = controls.holds.find((h) => h.count > 0 && url.pathname === h.path && (!h.method || h.method === req.method));
    if (hold) {
      hold.count -= 1;
      const item = { name: hold.name, path: url.pathname, method: req.method, t: new Date().toISOString(), aborted: false, released: false, release: () => {} };
      held.push(item);
      const done = new Promise((resolve) => { item.release = resolve; });
      res.on('close', () => { if (!res.writableEnded) { item.aborted = true; item.release(); } });
      await done;
      if (item.aborted) {
        entry.status = 0; entry.note = 'client-aborted-while-held'; entry.hold = hold.name;
        log.push(entry); return;
      }
      entry.hold = hold.name; // dilepas manual — lanjut routing normal
    }
    // --- Supabase auth adapter: login password sungguhan via client ---
    if (url.pathname === '/auth/v1/token' && req.method === 'POST') {
      await readBody(req);
      entry.status = 200;
      json(res, 200, {
        access_token: 'fixture-access-token', refresh_token: 'fixture-refresh-token',
        token_type: 'bearer', expires_in: 86400, expires_at: Math.floor(Date.now() / 1000) + 86400,
        user: { id: 'fixture-admin-uid', aud: 'authenticated', role: 'authenticated', email: 'admin@fixture.local', app_metadata: { provider: 'email' }, user_metadata: {}, created_at: new Date().toISOString() },
      });
      log.push(entry); return;
    }
    if (url.pathname === '/auth/v1/user') {
      entry.status = 200;
      json(res, 200, { id: 'fixture-admin-uid', aud: 'authenticated', role: 'authenticated', email: 'admin@fixture.local', app_metadata: {}, user_metadata: {}, created_at: new Date().toISOString() });
      log.push(entry); return;
    }

    // --- gerbang prelaunch admin (terbuka utk fixture) ---
    if (url.pathname === '/api/prelaunch/status') {
      entry.status = 200;
      json(res, 200, { enabled: false });
      log.push(entry); return;
    }

    // --- Supabase adapter (auth sudah lewat localStorage; role dari profiles) ---
    if (url.pathname.startsWith('/rest/v1/profiles')) {
      entry.status = 200;
      const row = { id: 'fixture-admin-uid', role: controls.profileRole, full_name: 'Fixture Admin', email: 'admin@fixture.local' };
      // Kontrak PostgREST: Accept `vnd.pgrst.object+json` (supabase-js `.single()`)
      // → satu OBJECT, bukan array — dulu array selalu → prof.role undefined →
      // admin tidak pernah dikenali (akar gagal gerbang W01 run kedua).
      const wantsObject = String(req.headers.accept || '').includes('vnd.pgrst.object');
      json(res, 200, wantsObject ? row : [row]);
      log.push(entry); return;
    }
    if (url.pathname.startsWith('/rest/v1/')) { entry.status = 200; json(res, 200, []); log.push(entry); return; }

    // --- API dashboard ---
    if (url.pathname === '/api/tts/config') {
      entry.status = 200;
      json(res, 200, { model: 'speech-2.8-hd', voice_id: 'fixture-voice-rizky', catalog: [] });
      log.push(entry); return;
    }
    if (url.pathname === '/api/tts/preview' && req.method === 'POST') {
      await readBody(req);
      if (controls.failPreview > 0) { controls.failPreview -= 1; entry.status = 500; json(res, 500, { error: 'fixture: preview gagal (injeksi)' }); log.push(entry); return; }
      // R4-04: identitas audio — durasi unik per request. Test membaca
      // durasi clip ter-decode untuk membuktikan blob mana yang menang.
      const seq = ++controls.previewSeq;
      const dur = 1.0 + 0.5 * seq;
      const tone = genWav(dur, 440 + seq * 110);
      entry.status = 200; entry.previewSeq = seq; entry.previewDur = dur;
      res.writeHead(200, { ...CORS, 'Content-Type': 'audio/wav', 'Content-Length': tone.length });
      res.end(tone);
      log.push(entry); return;
    }
    if (url.pathname === '/api/marketing/conversations' && req.method === 'GET') {
      entry.status = 200;
      json(res, 200, { conversations: [...conns.values()] });
      log.push(entry); return;
    }
    if (url.pathname === '/api/marketing/conversations' && req.method === 'POST') {
      // CRUD riil: buat percakapan (halaman admin memanggil ini via dialog).
      const body = JSON.parse((await readBody(req)).toString() || '{}');
      const slug = String(body.slug || '');
      if (!slug || conns.has(slug)) {
        entry.status = 409; json(res, 409, { error: 'slug kosong/sudah ada' }); log.push(entry); return;
      }
      const row = {
        slug, use_case: body.use_case || 'retail', locale: body.locale === 'en' ? 'en' : 'id',
        title: body.title || slug, is_sample: true,
        turns: Array.isArray(body.turns) ? body.turns : [{ at: 0, role: 'agent', text: 'Halo', emotion: 'happy' }],
        audio_url: '', duration_sec: 0, created_at: iso(), updated_at: iso(),
      };
      conns.set(slug, row);
      entry.status = 200; json(res, 200, row); log.push(entry); return;
    }
    let m = url.pathname.match(/^\/api\/marketing\/conversations\/([^/]+)\/audio$/);
    if (m && req.method === 'POST') {
      const body = await readBody(req); // multipart — audio dibuang, field teks dicatat
      if (controls.failAudio > 0) { controls.failAudio -= 1; entry.status = 500; json(res, 500, { error: 'fixture: upload gagal (injeksi)' }); log.push(entry); return; }
      // R4-04: catat durasi yang di-upload (identitas merge) — bukti blob
      // entity mana yang benar-benar dikirim ke server.
      const dm = body.toString('binary').match(/name="duration"\r\n\r\n([0-9.]+)/);
      if (dm) entry.uploadDur = Number(dm[1]);
      const slug = m[1];
      const pendingRev = crypto.randomBytes(8).toString('hex');
      entry.status = 200; entry.uploadSlug = slug;
      // audio_url ABSOLUT — kontrak app: player memutar URL apa adanya; dulu
      // path relatif di-resolve ke origin dashboard (404), bukan fixture.
      json(res, 200, { pending: true, audio_url: `http://127.0.0.1:${PORT}/fixture/audio/${pendingRev}.wav`, duration_sec: 2.1, pending_rev: pendingRev });
      log.push(entry); return;
    }
    m = url.pathname.match(/^\/api\/marketing\/conversations\/([^/]+)$/);
    if (m) {
      const slug = m[1];
      const row = conns.get(slug);
      if (req.method === 'GET') {
        if (!row) { entry.status = 404; json(res, 404, { error: 'not found' }); log.push(entry); return; }
        entry.status = 200;
        json(res, 200, { conversation: { ...row } });
        log.push(entry); return;
      }
      if (req.method === 'PUT') {
        const body = JSON.parse((await readBody(req)).toString() || '{}');
        if (!row) { entry.status = 404; json(res, 404, { error: 'not found' }); log.push(entry); return; }
        if (controls.failPut > 0) { controls.failPut -= 1; entry.status = 500; json(res, 500, { error: 'fixture: put gagal (injeksi)' }); log.push(entry); return; }
      // FUP-03 CAS: baris berubah sejak publish dimulai → 409, tanpa menimpa.
        if (row.conflict_on_put || (body.expected_updated_at && body.expected_updated_at !== row.updated_at)) {
          row.conflict_on_put = false;
          entry.status = 409;
          json(res, 409, { error: 'conflict: row changed since publish started' });
          log.push(entry); return;
        }
        row.title = String(body.title ?? row.title);
        row.use_case = String(body.use_case ?? row.use_case);
        row.locale = body.locale === 'en' ? 'en' : 'id';
        row.turns = Array.isArray(body.turns) ? body.turns : row.turns;
        row.audio_url = body.audio_url ?? row.audio_url;
        row.duration_sec = body.duration_sec ?? row.duration_sec;
        row.is_sample = body.is_sample ?? row.is_sample;
        row.updated_at = iso();
        entry.status = 200;
        json(res, 200, { ...row });
        log.push(entry); return;
      }
      if (req.method === 'DELETE') {
        conns.delete(slug);
        entry.status = 200; json(res, 200, { ok: true }); log.push(entry); return;
      }
    }
    if (url.pathname.startsWith('/fixture/audio/') && req.method === 'GET') {
      entry.status = 200;
      res.writeHead(200, { ...CORS, 'Content-Type': 'audio/wav', 'Content-Length': wav.length });
      res.end(wav);
      log.push(entry); return;
    }
    if (url.pathname === '/fixture/row' && req.method === 'POST') {
      // kontrol test: ubah baris di luar UI (simulasi perubahan lain masuk)
      const body = JSON.parse((await readBody(req)).toString() || '{}');
      const row = conns.get(String(body.slug));
      if (!row) { entry.status = 404; json(res, 404, { error: 'not found' }); log.push(entry); return; }
      // READ (tanpa field apa pun) tidak mengubah baris — probe bukti tidak
      // boleh memicu CAS 409 di publish yang sedang jalan.
      const mutating = body.title !== undefined || body.conflict_on_put !== undefined;
      if (mutating) {
        if (body.title !== undefined) row.title = String(body.title);
        row.updated_at = iso();
        if (body.conflict_on_put !== undefined) row.conflict_on_put = !!body.conflict_on_put;
      }
      entry.status = 200;
      json(res, 200, { ...row });
      log.push(entry); return;
    }
    if (url.pathname === '/fixture/log' && req.method === 'GET') {
      entry.status = 200;
      json(res, 200, { log });
      log.push(entry); return;
    }
    if (url.pathname === '/fixture/reset' && req.method === 'POST') {
      conns.clear(); log.length = 0; seed();
      controls.profileRole = 'admin'; controls.failAudio = 0; controls.failPut = 0;
      controls.failPreview = 0; controls.delays = []; controls.holds = [];
      controls.previewSeq = 0;
      for (const h of held) { h.released = true; h.release(); }
      held.length = 0;
      entry.status = 200; json(res, 200, { ok: true }); log.push(entry); return;
    }
    entry.status = 404;
    json(res, 404, { error: `fixture: no route ${req.method} ${url.pathname}` });
    log.push(entry);
  } catch (e) {
    entry.status = 500;
    json(res, 500, { error: String(e && e.message || e) });
    log.push(entry);
  }
});

server.listen(PORT, '127.0.0.1', () => {
  console.log(`[rekaman-fixture] listening http://127.0.0.1:${PORT}`);
});

/**
 * Contoh panggilan untuk tab Alur agen.
 *
 * Modul murni: tanpa jaringan, tanpa model, tanpa state global. Pemahaman ucapan
 * di sini meniru keputusan agen dengan pencocokan kata dan pola supaya tahap yang
 * dilihat pemilik bisa dihitung ulang setiap ada ubahan — bukan memanggil model
 * pada setiap ketikan. Label di layar menyatakan ini contoh, dan Uji agen yang
 * mencoba model aslinya.
 *
 * Port `conversation()`/`journey()` dari prototipe yang disetujui.
 */
import type { Flow, FlowField, FlowNeed } from './types';

export type TraceKind = 'need' | 'data' | 'ask' | 'act' | 'wf' | 'rule' | 'kb';

export type Trace = { k: TraceKind; t: string; d?: string };

export type JourneyFieldStatus = 'unreached' | 'asked' | 'said' | 'over';

export type JourneyField = {
  f: FlowField;
  status: JourneyFieldStatus;
  /** Kalimat agen yang mengiringi pertanyaan. */
  q?: string;
  /** Jawaban contoh pelanggan. */
  a?: string;
  /** Nilai yang terbaca, sudah diformat. */
  v?: string;
};

export type JourneyEnd = 'request' | 'staff' | 'link' | 'answer' | 'info' | 'spam' | null;

export type JourneyTurn = {
  user: string;
  text: string;
  trace: Trace[];
  need?: string;
  phrase?: string | null;
  got?: string[];
  data?: Record<string, string | number>;
  asked?: string;
  done?: boolean;
  end?: JourneyEnd;
  closed?: boolean;
  human?: boolean;
  over?: string;
};

export type Journey = {
  opening: string;
  turns: JourneyTurn[];
  need: FlowNeed | null;
  phrase: string | null | undefined;
  fields: JourneyField[];
  human: boolean;
  end: JourneyEnd;
  text: string;
  closed: boolean;
  trace: Trace[];
};

/** Konteks render: data bisnis yang sama dipakai prompt, pratinjau, dan contoh. */
export type JourneyContext = {
  tenant: {
    name?: string;
    greeting?: string;
    hours?: { mode?: string; open?: string; close?: string } | null;
    services?: string[];
  };
  personaName?: string;
  /** Bahasa tampilan untuk sapaan bawaan; data tenant tetap dipakai apa adanya. */
  locale?: 'id' | 'en';
  /** Jam untuk contoh. Bawaan tengah jam layanan supaya hasil tidak bergantung jam nyata. */
  now?: Date;
  automations?: {
    id: string;
    status?: string;
    live?: { name?: string; trigger?: { type?: string; outcome?: string; need?: string } };
    draft?: { name?: string };
  }[];
};

/** Otomasi yang berjalan setelah panggilan ini, dengan aturan pemicu yang sama dengan
 *  backend (runtime_config.matching + tools._create_ticket):
 *  - otomasi yang ditautkan ke kebutuhan ("Dipanggil agen");
 *  - `call_ended` aktif: outcome all, atau request/staff sesuai akhir percakapan;
 *  - `request_new` aktif: hanya bila permintaan dicatat (escalate tidak memicunya),
 *    dan bila dibatasi ke satu kebutuhan, hanya kebutuhan itu.
 *  Dulu hanya tautan kebutuhan yang dihitung, jadi tahap 5 menulis "tidak ada
 *  otomasi" padahal ringkasan panggilan tetap terkirim (audit 17 Nov 2026). */
export function automationsAfter(j: Pick<Journey, 'need' | 'end'>, ctx: JourneyContext): string[] {
  const all = ctx.automations || [];
  const nameOf = (a: (typeof all)[number]) => a.live?.name || a.draft?.name || '';
  const names: string[] = [];
  if (j.need?.automation) {
    const linked = all.find((a) => a.id === j.need?.automation);
    names.push(linked ? nameOf(linked) || 'otomasi tanpa nama' : 'otomasi terhapus');
  }
  for (const a of all) {
    if (a.status !== 'active' || a.id === j.need?.automation) continue;
    const trig = a.live?.trigger || {};
    const outcome = trig.outcome || 'all';
    const fires =
      (trig.type === 'call_ended' && (outcome === 'all' || outcome === j.end)) ||
      (trig.type === 'request_new' && j.end === 'request' && (!trig.need || trig.need === j.need?.id));
    if (fires && nameOf(a)) names.push(nameOf(a));
  }
  return [...new Set(names)];
}

const NUM: Record<string, number> = {
  satu: 1, dua: 2, tiga: 3, empat: 4, lima: 5, enam: 6, tujuh: 7, delapan: 8,
  sembilan: 9, sepuluh: 10, sebelas: 11, 'dua belas': 12, 'lima belas': 15,
  'dua puluh': 20, 'tiga puluh': 30,
};
const NUM_RE = `\\d{1,3}|${Object.keys(NUM).sort((a, b) => b.length - a.length).join('|')}`;
const UNITS: Record<string, string> = { orang: 'orang|org|pax', tamu: 'tamu|orang|pax', malam: 'malam|hari' };
const DAYS = ['senin', 'selasa', 'rabu', 'kamis', 'jumat', 'sabtu', 'minggu'];
const PARTS = ['pagi', 'siang', 'sore', 'malam'];
const MONTHS = ['jan', 'feb', 'mar', 'apr', 'mei', 'jun', 'jul', 'agu', 'sep', 'okt', 'nov', 'des'];

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const pad = (n: number) => String(n).padStart(2, '0');
const toNum = (w: string): number | null => (/^\d+$/.test(w) ? Number(w) : (NUM[w] ?? null));

/** Kalimat tanya satu data; pemilik boleh mengosongkannya. */
export function askText(f: FlowField): string {
  const ask = (f.ask || '').trim();
  if (ask) return ask;
  return `Boleh sebutkan ${(f.label || 'itu').toLowerCase()}?`;
}

/** Sapaan yang benar-benar diucapkan (sama dengan Atur agen). */
export function greetingOf(
  tenant: JourneyContext['tenant'],
  personaName = 'agen',
  locale: JourneyContext['locale'] = 'id',
): string {
  const own = (tenant.greeting || '').trim();
  if (own) return own;
  if (locale === 'en') {
    const name = personaName === 'agen' ? 'agent' : personaName;
    return `Hello, thank you for contacting ${tenant.name || 'us'}. I'm ${name}, how can I help?`;
  }
  return `Halo, terima kasih sudah menghubungi ${tenant.name || 'kami'}. Saya ${personaName}, ada yang bisa saya bantu?`;
}

export function hoursLabel(hours: JourneyContext['tenant']['hours']): string {
  if (!hours) return 'belum diisi';
  if (hours.mode === '24') return 'buka 24 jam';
  if (!hours.open || !hours.close) return 'belum diisi';
  return `${hours.open} sampai ${hours.close}`;
}

function isOpen(hours: JourneyContext['tenant']['hours'], now: Date): boolean | null {
  if (!hours) return null;
  if (hours.mode === '24') return true;
  if (!hours.open || !hours.close) return null;
  const minutes = now.getHours() * 60 + now.getMinutes();
  const [oh, om] = hours.open.split(':').map(Number);
  const [ch, cm] = hours.close.split(':').map(Number);
  const open = oh * 60 + om;
  const close = ch * 60 + cm;
  return open < close ? minutes >= open && minutes < close : minutes >= open || minutes < close;
}

/** Jam contoh: tengah jam layanan, atau 30 menit setelah tutup. */
export function sampleNow(hours: JourneyContext['tenant']['hours'], closed = false): Date {
  const now = new Date();
  now.setSeconds(0, 0);
  if (!hours || hours.mode === '24' || !hours.open || !hours.close) {
    now.setHours(12, 0, 0, 0);
    return now;
  }
  const [oh, om] = hours.open.split(':').map(Number);
  const [ch, cm] = hours.close.split(':').map(Number);
  if (closed) {
    const total = ch * 60 + cm + 30;
    now.setHours(Math.floor(total / 60) % 24, total % 60, 0, 0);
    return now;
  }
  const mid = Math.round((oh * 60 + om + ch * 60 + cm) / 2);
  now.setHours(Math.floor(mid / 60) % 24, mid % 60, 0, 0);
  return now;
}

// ------------------------------------------------------------- pemahaman ---

type PartState = { part: string | null };

function extract(f: FlowField, text: string, asked: boolean, state: PartState): string | number | null {
  const s = text.toLowerCase();
  switch (f.type) {
    case 'number': {
      const withUnit = new RegExp(`\\b(${NUM_RE})\\s*(?:${UNITS[f.unit || ''] || f.unit || 'orang'})\\b`).exec(s);
      if (withUnit) return toNum(withUnit[1]);
      if (!asked) return null;
      const bare = new RegExp(`\\b(${NUM_RE})\\b`).exec(s);
      return bare ? toNum(bare[1]) : null;
    }
    case 'date': {
      if (/\b(hari ini|malam ini|sore ini|nanti malam|sekarang)\b/.test(s)) return 'hari ini';
      if (/\bbesok\b/.test(s)) return 'besok';
      if (/\blusa\b/.test(s)) return 'lusa';
      if (/\b(minggu depan|akhir pekan)\b/.test(s)) return /akhir/.test(s) ? 'akhir pekan' : 'minggu depan';
      const day = DAYS.find((x) => new RegExp(`\\b${x}\\b`).test(s));
      if (day) return cap(day);
      const monthHit = new RegExp(`\\b(\\d{1,2})\\s*(${MONTHS.join('|')})`).exec(s);
      if (monthHit) return `${Number(monthHit[1])} ${cap(monthHit[2])}`;
      const t = /\btanggal\s*(\d{1,2})\b/.exec(s);
      return t ? `tanggal ${t[1]}` : null;
    }
    case 'time': {
      const part = PARTS.find((p) => new RegExp(`\\b${p}\\b`).test(s));
      if (part) state.part = part;
      const hm = /\b(\d{1,2})[.:](\d{2})\b/.exec(s);
      if (hm) return `${pad(Number(hm[1]))}:${hm[2]}`;
      const hourHit = new RegExp(`\\bjam\\s*(${NUM_RE})\\b`).exec(s)
        || (asked ? new RegExp(`\\b(${NUM_RE})\\b`).exec(s) : null);
      if (!hourHit) return null;
      let h = toNum(hourHit[1]);
      const chosen = part || state.part;
      if (h == null || h > 24) return null;
      if ((chosen === 'sore' || chosen === 'malam') && h < 12) h += 12;
      if (chosen === 'siang' && h < 6) h += 12;
      return `${pad(h)}:00`;
    }
    case 'choice': {
      const hit = (f.options || []).find((o) => o && s.includes(o.toLowerCase()));
      return hit || null;
    }
    case 'yesno': {
      if (!asked) return null;
      if (/\b(tidak|nggak|gak|enggak|ndak)\b/.test(s)) return 'Tidak';
      if (/\b(ya|iya|boleh|perlu|mau|betul|bisa)\b/.test(s)) return 'Ya';
      return null;
    }
    case 'phone': {
      const hit = /(\+?62|0)8[\d\s-]{7,14}/.exec(s);
      return hit ? hit[0].trim() : null;
    }
    default: {
      if (f.key === 'nama') {
        const hit = /(?:atas nama|nama saya|namanya)\s+([a-z][\w'-]*)/i.exec(text);
        if (hit) return cap(hit[1]);
      }
      if (!asked) return null;
      const value = text.replace(/^(atas nama|nama saya|namanya)\s+/i, '').replace(/[.!?]+$/, '').trim();
      if (!value) return null;
      if (f.key === 'nama') {
        return value.split(/\s+/).slice(0, 3).map(cap).join(' ');
      }
      return value.slice(0, 80);
    }
  }
}

/** Kebutuhan yang paling cocok dengan ucapan. */
export function detect(needs: FlowNeed[], text: string): { need: FlowNeed; phrase: string } | null {
  const s = text.toLowerCase();
  let best: { need: FlowNeed; phrase: string; score: number } | null = null;
  for (const need of needs.filter((n) => n.on)) {
    for (const phrase of need.when || []) {
      const words = phrase.toLowerCase().split(/\s+/).filter(Boolean);
      if (!words.length) continue;
      if (words.every((w) => s.includes(w))) {
        const score = words.join(' ').length;
        if (!best || score > best.score) best = { need, phrase, score };
      }
    }
  }
  return best ? { need: best.need, phrase: best.phrase } : null;
}

export function fmtValue(f: FlowField, v: string | number): string {
  if (f.type === 'number') return `${v} ${f.unit || ''}`.trim();
  if (f.key === 'nama') return `atas nama ${v}`;
  if (f.type === 'time') return `pukul ${v}`;
  if (f.type === 'yesno') return `${f.label.toLowerCase()} ${String(v).toLowerCase()}`;
  return String(v);
}

const summaryOf = (need: FlowNeed, data: Record<string, string | number>) =>
  need.fields.filter((f) => data[f.key] != null).map((f) => fmtValue(f, data[f.key])).join(', ');

/** Jawaban umum dari Pengetahuan saat tidak ada kebutuhan yang cocok. */
export function knowledgeAnswer(question: string, tenant: JourneyContext['tenant']): string {
  const s = question.toLowerCase();
  const services = tenant.services || [];
  if (/jam|buka|tutup|operasional/.test(s)) {
    return tenant.hours
      ? `Betul, kami ${hoursLabel(tenant.hours)}. Ada yang lain yang bisa saya bantu?`
      : 'Jam layanan kami belum saya catat, jadi belum bisa memastikannya. Saya teruskan ke tim ya.';
  }
  if (/harga|biaya|tarif|menu|berapa/.test(s)) {
    return 'Untuk harga, saya belum punya daftar resminya di sini. Saya catat pertanyaan Anda dan tim kami yang mengonfirmasi angkanya.';
  }
  if (!services.length) {
    return 'Saya belum punya informasi untuk pertanyaan itu. Saya catat dan tim kami yang akan menjawab.';
  }
  return `Saya belum punya jawaban pastinya untuk itu. Saya catat pertanyaannya dan tim kami menghubungi Anda. Yang bisa saya bantu: ${services.slice(0, 3).join(', ')}.`;
}

const HUMAN_RE = /(bicara|sambung|ngomong|hubungkan)\b.*\b(orang|manusia|staf|admin|cs|pemilik)\b|bukan robot|tidak mau.*robot/;
const SPAM_RE = /\b(promo|penawaran|pinjaman|investasi|asuransi|kartu kredit)\b/;

/** Percakapan dengan alur: satu fungsi yang menyimpan keadaan antargiliran. */
export function conversation(flow: Flow, ctx: JourneyContext) {
  const rules = { ...{ afterHours: 'capture' as const, silence: true, spam: true }, ...(flow.rules || {}) };
  const now = ctx.now ?? new Date();
  let state: {
    need: FlowNeed | null;
    data: Record<string, string | number>;
    asked: string | null;
    part: PartState;
    optAsked: string[];
  } = { need: null, data: {}, asked: null, part: { part: null }, optAsked: [] };
  const fresh = () => {
    state = { need: null, data: {}, asked: null, part: { part: null }, optAsked: [] };
  };

  return function reply(text: string): JourneyTurn {
    const s = text.toLowerCase();
    const trace: Trace[] = [];

    if (HUMAN_RE.test(s)) {
      trace.push({ k: 'rule', t: 'Aturan: minta bicara dengan orang' });
      trace.push({ k: 'act', t: 'Diteruskan ke staf', d: 'ditandai perlu bantuan staf' });
      fresh();
      return {
        user: text,
        text: 'Baik, saya teruskan ke staf kami. Mereka menghubungi Anda lewat WhatsApp secepatnya.',
        trace, done: true, end: 'staff', human: true,
      };
    }
    if (rules.spam && !state.need && SPAM_RE.test(s)) {
      trace.push({ k: 'rule', t: 'Aturan: panggilan penawaran', d: 'ditutup tanpa dicatat' });
      return {
        user: text,
        text: 'Terima kasih, kami belum membutuhkan penawaran itu. Selamat beraktivitas.',
        trace, done: true, end: 'spam',
      };
    }

    let phrase: string | null = null;
    if (!state.need) {
      const hit = detect(flow.needs || [], s);
      if (hit) {
        state.need = hit.need;
        phrase = hit.phrase;
        trace.push({ k: 'need', t: `Kebutuhan: ${hit.need.name}`, d: `dari kata "${hit.phrase}"` });
      }
    }
    if (!state.need) {
      trace.push({ k: 'kb', t: 'Tidak ada kebutuhan yang cocok', d: 'dijawab dari Pengetahuan' });
      return { user: text, text: knowledgeAnswer(text, ctx.tenant), trace, done: true, end: 'answer' };
    }

    const need = state.need;
    const got: string[] = [];
    const gotKeys: string[] = [];
    for (const f of need.fields) {
      if (state.data[f.key] != null) continue;
      const value = extract(f, text, state.asked === f.key, state.part);
      if (value != null) {
        state.data[f.key] = value;
        got.push(fmtValue(f, value));
        gotKeys.push(f.key);
      }
    }
    if (got.length) trace.push({ k: 'data', t: 'Sudah disebut', d: got.join(', ') });
    const base: Partial<JourneyTurn> = { need: need.id, phrase, got: gotKeys, data: { ...state.data } };

    const over = need.fields.find(
      (f) => f.type === 'number' && f.max != null && Number(state.data[f.key]) > Number(f.max),
    );
    if (over) {
      trace.push({ k: 'rule', t: `${over.label} lebih dari ${over.max}`, d: 'diteruskan ke staf' });
      const shown = fmtValue(over, state.data[over.key]);
      const overKey = over.key;
      fresh();
      return {
        ...base,
        user: text,
        text: `Untuk ${shown}, tim kami perlu menyiapkannya langsung. Saya teruskan ke staf, mereka menghubungi Anda lewat WhatsApp.`,
        trace, done: true, end: 'staff', over: overKey,
      };
    }

    const lead = got.length ? 'Baik. ' : '';
    const missing = need.fields.find((f) => f.req && state.data[f.key] == null);
    if (missing) {
      state.asked = missing.key;
      trace.push({ k: 'ask', t: `Ditanyakan: ${missing.label}` });
      const question = missing.type === 'time' && state.part.part
        ? `${cap(state.part.part)}, ${askText(missing).charAt(0).toLowerCase()}${askText(missing).slice(1)}`
        : askText(missing);
      return { ...base, user: text, text: lead + question, trace, asked: missing.key };
    }
    const optional = need.fields.find(
      (f) => !f.req && state.data[f.key] == null && !state.optAsked.includes(f.key),
    );
    if (optional) {
      state.optAsked.push(optional.key);
      state.asked = optional.key;
      trace.push({ k: 'ask', t: `Ditanyakan: ${optional.label}`, d: 'tidak wajib' });
      return { ...base, user: text, text: lead + askText(optional), trace, asked: optional.key };
    }

    const summary = summaryOf(need, state.data);
    const open = isOpen(ctx.tenant.hours, now);
    const closed = open === false;
    let out: string;
    let end: JourneyEnd;
    if (need.action === 'handoff') {
      trace.push({ k: 'act', t: 'Diteruskan ke staf', d: summary });
      out = 'Terima kasih sudah menjelaskan. Saya teruskan ke staf kami, mereka menghubungi Anda lewat WhatsApp.';
      end = 'staff';
    } else if (need.action === 'link') {
      trace.push({ k: 'act', t: 'Tautan dikirim', d: need.link || 'tautan belum diisi' });
      out = 'Saya kirimkan tautannya lewat WhatsApp setelah ini. Ada lagi yang bisa saya bantu?';
      end = 'link';
    } else if (need.action === 'answer') {
      trace.push({ k: 'kb', t: 'Dijawab dari Pengetahuan', d: 'tanpa dicatat' });
      out = knowledgeAnswer(text, ctx.tenant);
      end = 'answer';
    } else if (closed && rules.afterHours === 'info') {
      trace.push({ k: 'rule', t: 'Aturan: di luar jam layanan', d: 'tidak dicatat, jam buka disampaikan' });
      out = `Saat ini kami sudah tutup. Kami buka lagi pukul ${ctx.tenant.hours?.open ?? 'jam buka'}, silakan hubungi kami saat buka.`;
      end = 'info';
    } else {
      trace.push({ k: 'act', t: 'Permintaan dicatat', d: summary });
      out = closed
        ? `Saat ini kami sudah tutup, tetapi sudah saya catat: ${summary}. Tim kami membalas lewat WhatsApp saat buka pukul ${ctx.tenant.hours?.open ?? 'jam buka'}.`
        : `Baik, saya catat ${need.name.toLowerCase()}: ${summary}. Tim kami mengonfirmasi lewat WhatsApp. Ada lagi yang bisa saya bantu?`;
      if (closed) trace.push({ k: 'rule', t: 'Aturan: di luar jam layanan', d: 'tetap dicatat' });
      end = 'request';
    }
    if (need.automation) {
      const wf = (ctx.automations || []).find((w) => w.id === need.automation);
      const name = wf?.live?.name || wf?.draft?.name || 'otomasi terhapus';
      trace.push({
        k: 'wf',
        t: `Otomasi: ${name}`,
        d: wf?.status === 'active' ? 'berjalan setelah ini' : 'masih draf, belum berjalan',
      });
    }
    fresh();
    return { ...base, user: text, text: out, trace, done: true, end, closed };
  };
}

const SAMPLE: Record<string, string> = {
  text: 'Contoh jawaban', number: '2', date: 'besok', time: 'jam tujuh malam',
  yesno: 'iya', phone: '0812-0000-0000',
};

/** Jawaban contoh untuk satu data. */
export function sampleAnswer(f: FlowField): string {
  const base = f.sample || (f.type === 'choice' ? (f.options || [])[0] : SAMPLE[f.type]) || 'iya';
  const value = f.type === 'number' && f.unit ? `${base} ${f.unit}` : base;
  return `${cap(String(value))}.`;
}

/**
 * Satu contoh panggilan: kalimat pembuka pelanggan, lalu setiap pertanyaan agen
 * dijawab dengan jawaban contoh. Hasilnya dibaca per tahap.
 */
export function journey(flow: Flow, ctx: JourneyContext, opening: string): Journey {
  const reply = conversation(flow, ctx);
  const turns: JourneyTurn[] = [];
  let user: string | null = opening;
  while (user && turns.length < 12) {
    const result = reply(user);
    turns.push(result);
    if (result.done || !result.asked) break;
    // Jawaban contoh yang tidak terbaca membuat agen bertanya ulang; berhenti di
    // ulangan pertama supaya contoh tidak berputar.
    if (turns.length > 1 && turns[turns.length - 2].asked === result.asked) break;
    const need = (flow.needs || []).find((x) => x.id === result.need);
    const field = (need?.fields || []).find((x) => x.key === result.asked);
    user = field ? sampleAnswer(field) : null;
  }
  const emptyTurn: JourneyTurn = { user: '', text: '', trace: [] };
  const first = turns[0] || emptyTurn;
  const last = turns[turns.length - 1] || emptyTurn;
  const need = (flow.needs || []).find((x) => x.id === first.need) || null;
  const fields: JourneyField[] = (need?.fields || []).map((f) => {
    let row: JourneyField = { f, status: 'unreached' };
    turns.forEach((turn, i) => {
      if (turn.asked === f.key && row.status === 'unreached') {
        row = { f, status: 'asked', q: turn.text, a: turns[i + 1]?.user };
      }
      if ((turn.got || []).includes(f.key) && turn.data) {
        const v = fmtValue(f, turn.data[f.key]);
        row = row.status === 'asked' ? { ...row, v } : { f, status: 'said', v };
      }
    });
    if (last.over === f.key) row = { ...row, status: 'over' };
    return row;
  });
  return {
    opening,
    turns,
    need,
    phrase: first.phrase,
    fields,
    human: !!first.human,
    end: (last.end ?? null) as JourneyEnd,
    text: last.text || '',
    closed: !!last.closed,
    trace: turns.flatMap((t) => t.trace),
  };
}

/** Judul lima tahap (K22). */
export const STAGE_TITLES = [
  'Menyapa',
  'Mengenali kebutuhan',
  'Menanyakan data',
  'Menindaklanjuti',
  'Setelah panggilan',
] as const;

export type Stage = {
  n: number;
  title: string;
  lines: { who: 'agent' | 'customer'; text: string }[];
  /** Kenapa tahap ini dilewati, bila dilewati. */
  skipped?: string;
  /** Akibat untuk pemilik, mis. kartu permintaan yang muncul. */
  outcome?: string;
};

const END_OUTCOME: Record<string, string> = {
  request: 'Permintaan muncul di papan, di kolom Perlu keputusan.',
  staff: 'Ditandai perlu bantuan staf. Tim Anda dikabari.',
  link: 'Tautan dikirim lewat WhatsApp.',
  answer: 'Dijawab dari Pengetahuan, tidak ada yang dicatat.',
  info: 'Jam buka disampaikan, tidak ada yang dicatat.',
  spam: 'Ditutup sopan. Tidak dicatat.',
};

/**
 * Lima tahap untuk satu contoh panggilan, siap dirender sebagai jalur bernomor.
 * Tahap yang dilewati tetap tampil dengan alasannya ("Tidak ditanya", "Dilewati").
 */
export function stages(j: Journey, ctx: JourneyContext): Stage[] {
  const greeting = greetingOf(ctx.tenant, ctx.personaName, ctx.locale);
  const closing = j.end === 'spam'
    ? 'Menutup panggilan penawaran dengan sopan.'
    : `Terima kasih sudah menghubungi ${ctx.tenant.name || 'kami'}. Sampai jumpa.`;

  const asked = j.fields.filter((f) => f.status === 'asked');
  const said = j.fields.filter((f) => f.status === 'said');
  const over = j.fields.filter((f) => f.status === 'over');

  const dataLines: { who: 'agent' | 'customer'; text: string }[] = [];
  for (const f of asked) {
    if (f.q) dataLines.push({ who: 'agent', text: f.q });
    if (f.a) dataLines.push({ who: 'customer', text: f.a });
  }

  const stage2Lines = j.need
    ? [{ who: 'customer' as const, text: j.opening }]
    : [{ who: 'customer' as const, text: j.opening }];
  const stage2Note = j.need
    ? `Cocok dengan "${j.need.name}"${j.phrase ? ` dari kata "${j.phrase}"` : ''}.`
    : j.human
      ? 'Pelanggan minta bicara dengan orang; agen tidak memilih kebutuhan.'
      : j.end === 'spam'
        ? 'Panggilan penawaran; tidak ada kebutuhan yang dipilih.'
        : 'Tidak ada kebutuhan yang cocok; dijawab dari Pengetahuan.';

  const stage4: Stage = {
    n: 4,
    title: STAGE_TITLES[3],
    lines: j.text ? [{ who: 'agent', text: j.text }] : [],
    outcome: j.end ? END_OUTCOME[j.end] : undefined,
  };
  if (!j.need) {
    // Jangan ulangi kalimat tahap 2 di sini (audit: baris "minta bicara dengan orang"
    // muncul dua kali). Alasan dilewati cukup menyebut sebabnya sendiri.
    stage4.skipped = j.human
      ? 'Tidak ada tindak lanjut karena pelanggan minta bicara dengan orang.'
      : 'Tidak ada tindak lanjut karena tidak ada kebutuhan yang dipilih.';
  }

  let stage3: Stage = { n: 3, title: STAGE_TITLES[2], lines: dataLines };
  if (!j.need) {
    stage3 = { ...stage3, skipped: 'Tidak ada data yang ditanyakan karena tidak ada kebutuhan.' };
  } else if (!asked.length && !said.length) {
    stage3 = { ...stage3, skipped: 'Kebutuhan ini tidak punya data yang harus ditanyakan.' };
  } else if (!asked.length && said.length) {
    stage3 = { ...stage3, skipped: 'Semua data sudah disebut pelanggan, tidak ada yang ditanya.' };
  }
  const known = said.map((f) => `${f.f.label}: ${f.v}`);
  if (known.length) {
    stage3.outcome = `Terbaca tanpa ditanya: ${known.join(', ')}.`;
  }
  if (over.length) {
    stage3.outcome = [
      stage3.outcome,
      `${over.map((f) => f.f.label).join(', ')} melewati batas, sisanya tidak ditanyakan.`,
    ].filter(Boolean).join(' ');
  }

  const stage5: Stage = {
    n: 5,
    title: STAGE_TITLES[4],
    lines: [{ who: 'agent', text: closing }],
    outcome: (() => {
      const names = automationsAfter(j, ctx);
      if (!names.length) return 'Tidak ada otomasi yang berjalan setelah panggilan ini.';
      return names.length === 1
        ? `Setelah panggilan, otomasi "${names[0]}" berjalan.`
        : `Setelah panggilan, otomasi ${names.map((n) => `"${n}"`).join(' dan ')} berjalan.`;
    })(),
  };

  return [
    { n: 1, title: STAGE_TITLES[0], lines: [{ who: 'agent', text: greeting }] },
    { n: 2, title: STAGE_TITLES[1], lines: stage2Lines, outcome: stage2Note },
    stage3,
    stage4,
    stage5,
  ];
}

/** Kalimat satu baris tentang akhir contoh panggilan, untuk kepala jalur. */
export function endLabel(end: JourneyEnd): string {
  switch (end) {
    case 'request': return 'Permintaan dicatat';
    case 'staff': return 'Diteruskan ke staf';
    case 'link': return 'Tautan dikirim';
    case 'answer': return 'Dijawab dari Pengetahuan';
    case 'info': return 'Di luar jam, jam buka disampaikan';
    case 'spam': return 'Panggilan penawaran ditutup';
    default: return 'Belum selesai';
  }
}

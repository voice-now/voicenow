import type { RealtimeEvent } from '@/types/realtime';

const CAP = 120;
const isInterimStt = (e: RealtimeEvent) =>
  e.type === 'stt' && (e.partial === true || (e as any).is_interim === true);

/**
 * Fold one data-channel event into the call's event list.
 *
 * STT interims are matched to the trailing live interim, never by turn_id:
 * the server stamps interims with the PREVIOUS turn's id (the id is bumped
 * only after the STT final), so matching by turn_id overwrote the caller's
 * previous utterance.
 */
export function mergeEvent(prev: RealtimeEvent[], evt: RealtimeEvent): RealtimeEvent[] {
  const replaceAt = (i: number) => {
    const copy = [...prev];
    copy[i] = prev[i].playout_status === 'interrupted' || (prev[i].playout_status && !evt.playout_status)
      ? { ...evt, playout_status: prev[i].playout_status } : evt;
    return copy.slice(-CAP);
  };

  if (evt.type === 'playout' && evt.turn_id) {
    if (!prev.some((p) => p.type === 'agent' && p.turn_id === evt.turn_id)) {
      return [...prev, { type: 'agent' as const, turn_id: evt.turn_id, text: '', partial: true, playout_status: evt.status }].slice(-CAP);
    }
    return prev.map((p) => p.type === 'agent' && p.turn_id === evt.turn_id
      ? { ...p, playout_status: p.playout_status === 'interrupted' ? 'interrupted' : evt.status } : p);
  }
  if (evt.type === 'stt') {
    const same = prev.findIndex((p) => p.type === 'stt' && p.turn_id === evt.turn_id && p.text === evt.text);
    if (same >= 0) return prev;
    if (evt.before_response_turn_id) {
      const index = prev.findIndex((p) => p.type === 'agent' && p.turn_id === evt.before_response_turn_id);
      if (index >= 0) return [...prev.slice(0, index), evt, ...prev.slice(index)].slice(-CAP);
    }
    // interim replaces the live interim; final replaces it too (or appends).
    for (let i = prev.length - 1; i >= 0; i--) {
      if (prev[i].type !== 'stt') continue;
      if (isInterimStt(prev[i])) return replaceAt(i);
      break; // last stt is a final → this is a new utterance
    }
    return [...prev, evt].slice(-CAP);
  }

  // agent streaming (partial true/false): coalesce by turn_id, replace in place per turn_id
  if (evt.turn_id && evt.type === 'agent') {
    const idx = prev.findIndex((p) => p.turn_id === evt.turn_id && p.type === 'agent');
    // R4: final kosong = tidak ada audio yang terdengar (dipotong sebelum
    // playout) — hapus bubble partial, jangan sisakan teks yang tidak pernah diucapkan.
    if (evt.partial === false && !String(evt.text ?? '').trim()) {
      if (idx === -1) return prev;
      const copy = [...prev];
      copy.splice(idx, 1);
      return copy.slice(-CAP);
    }
    if (idx !== -1) return replaceAt(idx);
  }
  // tool_call pending: keep latest per name+turn
  if (evt.type === 'tool_call' && evt.name && (evt as any).status === 'pending') {
    const idx = prev.findIndex((p) => p.type === 'tool_call' && p.name === evt.name && p.turn_id === evt.turn_id);
    if (idx !== -1) return replaceAt(idx);
  }
  return [...prev, evt].slice(-CAP);
}

/**
 * The utterance the single caption follows, plus the line to hold while it has
 * nothing revealed yet. A still-playing agent turn wins only among events after
 * the newest user transcript: a response superseded on the server never gets a
 * playout status, and must not hijack the caption for every later turn.
 */
export function captionTurn(speech: RealtimeEvent[]): { cur?: RealtimeEvent; held: string } {
  let lastUser = -1;
  for (let i = speech.length - 1; i >= 0; i--) if (speech[i].type === 'stt') { lastUser = i; break; }
  let idx = speech.length - 1;
  for (let i = speech.length - 1; i > lastUser; i--) {
    if (speech[i].type === 'agent' && !speech[i].playout_status) { idx = i; break; }
  }
  let held = '';
  for (let i = idx - 1; i >= 0 && !held; i--) held = String(speech[i].text || '').trim();
  return { cur: speech[idx], held };
}

/** Caption reveal rate is a display estimate; audio duration controls playback. */
export const CAPTION_CHARS_PER_SEC = 16;
/** Playout complete but no remote audio ever measured (meter blind): show the text anyway. */
export const UNHEARD_COMPLETE_MS = 1500;

/** First `chars` characters of `text`, cut back to a word boundary. */
export function revealedText(text: string, chars: number): string {
  if (chars >= text.length) return text;
  if (chars <= 0) return '';
  const cut = text.lastIndexOf(' ', chars);
  return cut <= 0 ? '' : text.slice(0, cut);
}

/** Browser-level speech estimate, not provider word alignment. Text-final is
 * deliberately absent: only observed audio and explicit playout/cancel matter. */
export type CaptionClock = { chars: number; at: number; loudAt: number; heard: boolean; stopped: boolean; completeAt?: number };
export function captionFrame(s: CaptionClock, input: { text: string; now: number; audible: boolean; status?: string }): CaptionClock {
  if (s.stopped) return s;
  if (input.status === 'interrupted') return { ...s, stopped: true };
  const loudAt = input.audible ? input.now : s.loudAt;
  const heard = s.heard || input.audible;
  const delta = Math.min(100, Math.max(0, input.now - s.at));
  let chars = s.chars + (input.now - loudAt < 350 ? delta / 1000 * CAPTION_CHARS_PER_SEC : 0);
  // Server-drained can precede browser playout. Complete only after remote
  // audio was actually observed and its trailing silence is visible locally —
  // or, when no audio was ever measured, after a grace instead of never.
  const completeAt = input.status === 'complete' ? (s.completeAt ?? input.now) : s.completeAt;
  const done = input.status === 'complete'
    && (heard ? input.now - loudAt >= 350 : input.now - (completeAt ?? input.now) >= UNHEARD_COMPLETE_MS);
  if (done) chars = input.text.length;
  return { chars: Math.min(input.text.length, chars), at: input.now, loudAt, heard, stopped: done, completeAt };
}

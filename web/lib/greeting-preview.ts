

export type Register = 'kak' | 'netral' | 'profesional' | 'bapak_ibu';

const BAIT: Record<Register, string> = {
  kak: 'Ada yang bisa dibantu, Kak?',
  bapak_ibu: 'Ada yang bisa dibantu, Bapak/Ibu?',
  profesional: 'Ada yang bisa dibantu?',
  netral: 'Ada yang bisa dibantu?',
};

export function businessNameForSpeech(name: string): string {
  if (typeof name !== 'string') return '';
  let s = name.trim();
  if (!s) return '';
  s = s.replace(/^(PT|CV|UD|PD)\.?\s+/i, '');
  s = s.replace(/,\s*(?:[A-Za-z]\w*\.)+\s*\.?\s*$/, '');
  s = s.replace(/\.(?:co\.id|id|com|net|org)\.?$/i, '');
  s = s.replace(/\s*[—–]\s*|\s+-\s+/g, ' ');
  s = s.replace(/\b([Vv])illa(s?)\b/g, (_m: string, v: string, pl: string) => (v === 'V' ? 'Vila' : 'vila') + pl);
  s = s.replace(/\s{2,}/g, ' ').trim().replace(/\.+$/, '');
  return s;
}

export const DEFAULT_AGENT_NAME = 'Rizky';

export function greetingPreview(
  businessName: string,
  agentName: string,
  register: Register,
  salam = 'selamat malam',
): string {
  const mentah = (businessName || '').trim();
  const bisnis = businessNameForSpeech(businessName);
  const nama = (agentName || '').trim() || DEFAULT_AGENT_NAME;
  const bait = BAIT[register] ?? BAIT.profesional;
  if (!bisnis) return `Halo, ${salam}, dengan ${nama}. ${bait}`;
  if (nama.toLowerCase() === bisnis.toLowerCase() || nama.toLowerCase() === mentah.toLowerCase())
    return `Halo, ${salam}, dari ${bisnis}. ${bait}`;
  return `Halo, ${salam}, dengan ${nama} dari ${bisnis}. ${bait}`;
}

import { apiFetch } from '@/lib/api';

export type Contact = { number: string; segment: string; consent: 'unknown' | 'yes' | 'withdrawn'; reference: string };
export type Draft = { id: string; revision: number; name: string; message: string; segment: string; entries: Contact[] };
export type Summary = Pick<Draft, 'id' | 'name' | 'revision' | 'segment'> & {updated_at: string};
export type Counts = Record<'rows_in_segment' | 'duplicates' | 'invalid' | 'unique_contacts' |
  'opted_out' | 'missing_consent' | 'candidates' | 'sent', number>;
export const blankContact: Contact = {number: '', segment: '', consent: 'unknown', reference: ''};

export const listDrafts = (offset: number) =>
  apiFetch<{items: Summary[]; has_more: boolean}>(`/api/broadcasts?offset=${offset}`);
export const readDraft = (id: string) => apiFetch<Draft>(`/api/broadcasts/${encodeURIComponent(id)}`);
export const saveDraft = ({id, revision, entries, ...rest}: Draft) => apiFetch<Draft>(
  `/api/broadcasts/${encodeURIComponent(id)}`, {method: 'PUT', body: JSON.stringify({
    expected_revision: revision, name: rest.name, message: rest.message, segment: rest.segment,
    entries: entries.map(({number, segment, consent, reference}) => ({number, segment, consent, reference})),
  })});
export const simulate = (id: string, revision: number) =>
  apiFetch<{mode: 'simulation'; revision: number; counts: Counts}>(`/api/broadcasts/${encodeURIComponent(id)}/simulation?revision=${revision}`);

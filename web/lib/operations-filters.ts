'use client';

import { z } from 'zod';

export const verticalOptions = ['villa', 'restaurant', 'sales_meeting', 'clinic'] as const;
export const statusOptions = ['open', 'confirmed', 'escalated', 'completed', 'cancelled'] as const;
export const viewOptions = ['board', 'list', 'calendar'] as const;

export type Vertical = (typeof verticalOptions)[number] | 'all';
export type TicketStatus = (typeof statusOptions)[number] | 'all';
export type OpsView = (typeof viewOptions)[number];

export const filtersSchema = z.object({
  view: z.enum(viewOptions).default('board'),
  vertical: z.string().default('all'),
  status: z.string().default('all'),
  q: z.string().default(''),
  date_from: z.string().default(''),
  date_to: z.string().default(''),
  page: z.coerce.number().int().min(1).default(1),
  sort: z.string().default('updated_desc'),
  month: z.string().optional(), // YYYY-MM for calendar
});

export type OperationsFilters = z.infer<typeof filtersSchema>;

export function parseFilters(searchParams: Record<string, string | string[] | undefined>): OperationsFilters {
  const raw: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(searchParams)) {
    raw[k] = Array.isArray(v) ? v[0] : v;
  }
  const parsed = filtersSchema.safeParse(raw);
  if (parsed.success) return parsed.data;
  // fallback to defaults for invalid values
  return filtersSchema.parse({});
}

export function buildFilterSearchParams(filters: Partial<OperationsFilters>): string {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(filters)) {
    if (v === undefined || v === null || v === '' || v === 'all') continue;
    // view is always kept if not default? keep explicit for shareability
    if (k === 'page' && v === 1) continue;
    if (k === 'sort' && v === 'updated_desc') continue;
    params.set(k, String(v));
  }
  const s = params.toString();
  return s ? `?${s}` : '';
}

export function ticketMatchesQ(ticket: { slots_json: string; call_id?: string; id: number; vertical: string }, q: string): boolean {
  if (!q) return true;
  const low = q.toLowerCase();
  if (String(ticket.id).includes(low)) return true;
  if (ticket.call_id?.toLowerCase().includes(low)) return true;
  if (ticket.vertical.toLowerCase().includes(low)) return true;
  try {
    const slots = JSON.parse(ticket.slots_json || '{}');
    for (const v of Object.values(slots)) {
      if (String(v).toLowerCase().includes(low)) return true;
    }
  } catch {
    // ignore
  }
  return false;
}

export function ticketMatchesDate(ticket: { slots_json: string }, dateFrom: string, dateTo: string): boolean {
  if (!dateFrom && !dateTo) return true;
  try {
    const s = JSON.parse(ticket.slots_json || '{}');
    const tanggal: string = s.tanggal || s.date || '';
    if (!tanggal) return false;
    // try to normalize to YYYY-MM-DD for comparison when possible
    const isoLike = tanggal.match(/\d{4}-\d{2}-\d{2}/)?.[0];
    const val = isoLike || tanggal;
    if (dateFrom && val < dateFrom) return false;
    if (dateTo && val > dateTo) return false;
    return true;
  } catch {
    return false;
  }
}

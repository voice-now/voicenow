/**
 * Klien Alur agen dan Otomasi.
 *
 * Semua keputusan pemeriksaan datang dari server (K20): UI hanya menampilkan
 * `checks` dan `issues` yang dikembalikan. Tidak ada aturan yang diduplikasi di
 * sini supaya tombol dan server tidak pernah berbeda pendapat.
 */
import { apiFetch } from '@/lib/api';
import type {
  UjiResult,
  Automation,
  AutomationStatus,
  AutomationVersion,
  CheckItem,
  DryRunPayload,
  Flow,
  FlowPayload,
} from './types';

export async function fetchFlow(): Promise<FlowPayload> {
  return apiFetch<FlowPayload>('/api/agents/me/flow');
}

export async function saveFlow(flow: Flow): Promise<{
  draft: Flow;
  published: Flow;
  dirty: boolean;
  checks: CheckItem[];
}> {
  return apiFetch('/api/agents/me/flow', {
    method: 'PATCH',
    body: JSON.stringify({ flow }),
  });
}

/** Instruksi hasil renderer backend untuk alur yang sedang disunting. */
export async function previewInstructions(flow: Flow | null): Promise<{
  instructions: string;
  flow: Flow;
}> {
  return apiFetch('/api/agents/me/flow/preview', {
    method: 'POST',
    body: JSON.stringify({ flow }),
  });
}

/**
 * Jejak keputusan Uji agen dari kode runtime backend (F8).
 *
 * Mengirim seluruh ucapan pelanggan setiap kali: server memutar ulang dari nol,
 * jadi hasilnya deterministik dan tidak bergantung pada keadaan yang mengendap.
 */
export async function testFlow(utterances: string[]): Promise<UjiResult> {
  return apiFetch('/api/agents/me/flow/uji', {
    method: 'POST',
    body: JSON.stringify({ utterances }),
  });
}

export type AutomationTemplate = {
  id: string;
  cat: string;
  name: string;
  desc: string;
  benefit: string;
  audience: 'customer' | 'team' | 'system';
  trigger: { type: string };
  how_it_works: string[];
};

export type AutomationTemplatesPayload = {
  items: AutomationTemplate[];
  categories: { id: string; label: string }[];
  triggers: Record<string, { label: string; desc: string; vars: string[]; request: boolean }>;
  stepTypes: Record<string, { label: string; desc: string; icon: string }>;
  stepDefaults: Record<string, Record<string, unknown>>;
  lanes: Record<string, string[]>;
  vars: Record<string, string>;
  answerTypes: { id: string; label: string }[];
  ops: { id: string; label: string }[];
  updateStatuses: { id: string; label: string }[];
  waitUnits: string[];
};

export async function fetchAutomations(): Promise<{
  items: Automation[];
  categories: { id: string; label: string }[];
}> {
  return apiFetch('/api/automations');
}

export async function fetchAutomationTemplates(): Promise<AutomationTemplatesPayload> {
  return apiFetch('/api/automations/templates');
}

export async function fetchAutomation(id: string): Promise<
  Automation & {
    issues: Record<string, string[]>;
    recent_effects?: { kind: string; status: string; created_at: string }[] | null;
    last_channel_hold?: string | null;
    requirements: { ok: boolean; text: string }[];
    how_it_works: string[];
  }
> {
  return apiFetch(`/api/automations/${encodeURIComponent(id)}`);
}

export async function createAutomation(templateId = ''): Promise<Automation> {
  return apiFetch('/api/automations', {
    method: 'POST',
    body: JSON.stringify({ template_id: templateId }),
  });
}

export async function saveAutomation(
  id: string,
  version: AutomationVersion,
): Promise<Automation> {
  return apiFetch(`/api/automations/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: JSON.stringify({ version }),
  });
}

/** Aktifkan diperiksa server; 409 memuat alasan yang bisa ditampilkan. */
export async function activateAutomation(id: string): Promise<Automation> {
  return apiFetch(`/api/automations/${encodeURIComponent(id)}/activate`, { method: 'POST' });
}

export async function deactivateAutomation(id: string): Promise<Automation> {
  return apiFetch(`/api/automations/${encodeURIComponent(id)}/off`, { method: 'POST' });
}

export async function deleteAutomation(id: string): Promise<{ deleted: string }> {
  return apiFetch(`/api/automations/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

/** Uji interaktif: tidak mengirim apa pun, hanya langkah yang akan berjalan. */
export async function dryRunAutomation(
  id: string,
  answers: Record<string, string> = {},
  sample: Record<string, string> = {},
): Promise<DryRunPayload> {
  return apiFetch(`/api/automations/${encodeURIComponent(id)}/dry-run`, {
    method: 'POST',
    body: JSON.stringify({ answers, sample }),
  });
}

export type { Automation, AutomationStatus, AutomationVersion };

/** Pasang template agen: alur + otomasi awalnya (K17, K21). */
type TemplateResult = { draft: Flow; checks: CheckItem[]; automations_installed: string[]; notes: string[] };

export async function applyTemplate(input: {
  template: string;
  vertical?: string;
  admin_phone?: string;
  request_id?: string;
  replace_existing?: boolean;
}): Promise<TemplateResult> {
  return apiFetch('/api/agents/me/flow/apply-template', {
    method: 'POST',
    body: JSON.stringify(input),
  });
}

export function applyOnboardingTemplate(input: {
  tenant_id: string;
  template: string;
  admin_phone: string;
  request_id: string;
}): Promise<TemplateResult> {
  return apiFetch('/api/onboarding/template', { method: 'POST', body: JSON.stringify(input) });
}

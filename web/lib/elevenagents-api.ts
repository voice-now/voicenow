/**
 * Klien Agent Studio (gelombang ELEVENAGENTS-13-ADOPTION).
 *
 * Satu tempat untuk seluruh REST API studio yang dikontrakkan di
 * `runs/ELEVENAGENTS-13-ADOPTION/CONTRACTS.md` §4/§5.2. Semua panggilan lewat
 * `apiFetch` (auth bearer, base URL, error bertipe) supaya halaman tidak pernah
 * menyusun URL sendiri.
 *
 * Aturan yang dipegang berkas ini:
 * - Tidak pernah mencatat respons atau payload ke konsol; nilai kunci akses
 *   hanya lewat parameter `saveWebhookSecret` dan tidak pernah dikembalikan.
 * - Tipe di sini mengikuti bentuk JSON backend apa adanya (snake_case), karena
 *   kontrak REST adalah sumber kebenaran — bukan preferensi penamaan frontend.
 * - Kegagalan dibiarkan sebagai `ApiError`; halaman menerjemahkannya lewat
 *   `apiErrorMessage()` supaya pesan tetap Bahasa Indonesia yang ramah.
 */
import { apiFetch } from './api';

export type PlanCode = 'starter' | 'pro' | 'business' | 'trial';

export type FeatureFlags = {
  procedures_max: number;
  data_collection_fields: number;
  queue: boolean;
  queue_slots: number;
  queue_custom_hold_audio: boolean;
  llm_presets: string[];
  kb_limit: number | null;
  kb_crawl: boolean;
  guardrails_custom: boolean;
  voice_cloning: boolean;
  topics: boolean;
  evaluation: boolean;
  templates: boolean;
  workflow_branches: number | null;
  audio_advanced: boolean;
  testing_runs_per_month: number;
  tools: string[];
};

// ------------------------------------------------------------------ blueprint --

export type WorkflowNodeType = 'converse' | 'tool' | 'transfer' | 'end';

export type BlueprintWorkflowNode = {
  node_id: string;
  type: WorkflowNodeType;
  label: string;
  instruction?: string;
  tool_kind?: string | null;
  transfer_to?: string | null;
};

export type BlueprintWorkflowEdge = {
  source: string;
  target: string;
  condition?: string;
  source_node_id?: string;
  target_node_id?: string;
};

export type BlueprintWorkflow = {
  nodes: BlueprintWorkflowNode[];
  edges: BlueprintWorkflowEdge[];
  prevent_subagent_loops?: boolean;
};

export type Procedure = {
  procedure_id: string;
  name: string;
  trigger?: string;
  steps: string[];
  enabled: boolean;
};

export type AudioConfig = {
  voice_id: string;
  voice_name?: string;
  style: string;
  speed?: number | null;
  stability?: number | null;
};

export type TurnConfig = {
  style: 'santai' | 'normal' | 'sigap' | string;
  turn_timeout_s: number;
  noisy_environment_detection: boolean;
  soft_timeout_enabled: boolean;
};

export type QueueConfig = {
  enabled: boolean;
  wait_timeout_seconds: number;
  hold_audio: 'none' | 'default' | 'custom' | string;
  hold_audio_url: string;
};

export type DataCollectionField = {
  key: string;
  type: 'string' | 'number' | 'date' | 'choice' | string;
  description?: string;
  required?: boolean;
  values?: string[];
};

export type EvaluationCriterion = {
  criterion_id: string;
  name: string;
  description?: string;
  pass_condition?: string;
};

export type EvaluationConfig = { criteria: EvaluationCriterion[] };

export type GuardrailsConfig = {
  focus: boolean;
  prompt_injection: boolean;
  content: boolean;
  moderation: boolean;
  custom: string[];
};

export type TenantTool = {
  kind: string;
  enabled: boolean;
  label?: string;
  webhook_url?: string;
  webhook_name?: string;
  notify_channel?: 'whatsapp' | 'email' | string;
  notify_target?: string;
};

/** Bentuk `blueprint` pada `PUT /api/agents/me/blueprint` (§4.8). */
export type Blueprint = {
  template_id?: string | null;
  agent_name: string;
  greeting: string;
  business_focus: string;
  language?: string;
  workflow: BlueprintWorkflow;
  procedures?: Procedure[];
  audio: AudioConfig;
  turn?: TurnConfig;
  queue?: QueueConfig;
  llm_preset?: string;
  data_collection?: DataCollectionField[];
  evaluation?: EvaluationConfig;
  guardrails?: GuardrailsConfig;
  tools?: TenantTool[];
};

export type BlueprintResponse = {
  blueprint: Blueprint | null;
  plan_code: PlanCode;
  published: { agent_id: string; status: string; published_at: string } | null;
  features: FeatureFlags;
};

// ------------------------------------------------------------------ templates --

export type TemplateSummary = {
  template_id: string;
  vertical: string;
  name: string;
  tagline: string;
  industries: string[];
  step_count: number;
  recommended_plan: string;
};

export type TemplateStep = {
  kind: WorkflowNodeType | string;
  label: string;
  instruction?: string;
  tool_kind?: string | null;
};

export type TemplatePreviewTurn = { customer: string; agent: string };

export type TestScenario = {
  test_id: string;
  name: string;
  description?: string;
  utterances: string[];
  expected_behavior?: string;
  template_id?: string | null;
};

export type TemplateDetail = {
  template_id: string;
  vertical: string;
  name: string;
  tagline: string;
  industries: string[];
  greeting: string;
  business_focus: string;
  recommended_plan: string;
  steps: TemplateStep[];
  data_fields: DataCollectionField[];
  evaluation: EvaluationCriterion[];
  procedures: Procedure[];
  guardrails_custom: string[];
  knowledge_suggestions: string[];
  test_scenarios: TestScenario[];
  preview_turns: TemplatePreviewTurn[];
};

// ---------------------------------------------------------- suara & model --

export type LlmPreset = {
  code: string;
  label: string;
  description: string;
  available: boolean;
  note: string;
};

// ------------------------------------------------------------------ tools --

export type ToolCatalogItem = {
  kind: string;
  label: string;
  description: string;
  available: boolean;
  requires_plan: string;
};

// -------------------------------------------------------------- pengetahuan --

export type KnowledgeDocument = {
  document_id: string;
  name: string;
  kind: 'file' | 'url' | 'text' | 'crawl' | string;
  status: 'diproses' | 'siap' | 'gagal' | string;
  size_bytes?: number | null;
  source_url?: string | null;
  synced_at?: string | null;
};

export type KnowledgeListResponse = {
  documents: KnowledgeDocument[];
  limit: number | null;
  used: number;
  crawl_allowed: boolean;
  note: string;
};

// ------------------------------------------------------------------ insight --

export type TopicsOverview = {
  source: 'provider' | 'local_fallback' | 'kosong' | string;
  topics: { topic: string; count: number; sentiment: string }[];
  sentiment: { positif: number; netral: number; negatif: number };
  conversations: number;
  note: string;
};

export type EvaluationOverview = {
  criteria: {
    criterion_id: string;
    name: string;
    pass: number;
    fail: number;
    average_score: number | null;
  }[];
  recent: {
    conversation_id: string;
    criterion_id: string;
    name: string;
    passed: boolean;
    score: number | null;
    created_at: string;
  }[];
  conversations_checked: number;
  note: string;
};

// ------------------------------------------------------------- uji otomatis --

export type TestQuota = {
  limit: number;
  used: number;
  remaining: number;
  cycle_key: string;
};

export type TestResultRow = {
  test_id: string;
  name: string;
  status: 'lulus' | 'perlu_perbaikan' | 'gagal' | 'menunggu';
  summary: string;
  details: string[];
};

// ------------------------------------------------------------------ helper --

function enc(value: string): string {
  return encodeURIComponent(value);
}

// ---------------------------------------------------------------- templates --

export function fetchTemplates(
  q?: string,
  vertical?: string,
): Promise<{ templates: TemplateSummary[]; plan_code: PlanCode; can_use: boolean; note: string }> {
  return apiFetch('/api/agents/templates', { params: { q: q || undefined, vertical: vertical || undefined } });
}

export function fetchTemplate(templateId: string): Promise<{
  template: TemplateDetail;
  flow: { nodes: BlueprintWorkflowNode[]; edges: BlueprintWorkflowEdge[] };
  plan_code: PlanCode;
  can_use: boolean;
}> {
  return apiFetch(`/api/agents/templates/${enc(templateId)}`);
}

export function applyTemplate(
  templateId: string,
  body: { agent_name?: string; voice_id?: string } = {},
): Promise<{ blueprint: Blueprint; template_id: string; warnings: string[] }> {
  return apiFetch(`/api/agents/templates/${enc(templateId)}/apply`, {
    method: 'POST',
    body: JSON.stringify(body),
  });
}

// ---------------------------------------------------------------- blueprint --

export function fetchBlueprint(): Promise<BlueprintResponse> {
  return apiFetch('/api/agents/me/blueprint');
}

export function saveBlueprint(blueprint: Blueprint): Promise<{
  blueprint: Blueprint;
  warnings: string[];
  saved_at: string;
}> {
  return apiFetch('/api/agents/me/blueprint', {
    method: 'PUT',
    body: JSON.stringify({ blueprint }),
  });
}

export function publishBlueprint(): Promise<{
  status: 'published';
  agent_id: string;
  warnings: string[];
  procedures_synced: number;
  tools_synced: number;
  knowledge_documents: number;
}> {
  return apiFetch('/api/agents/me/blueprint/publish', {
    method: 'POST',
    body: JSON.stringify({}),
  });
}

export function fetchLlmPresets(): Promise<{ presets: LlmPreset[]; plan_code: PlanCode }> {
  return apiFetch('/api/agents/llm-presets');
}

export function estimateLlmUsage(
  minutes: number,
  preset: string,
): Promise<{ estimated_credits: number; estimated_cost_idr: number | null; note: string }> {
  return apiFetch('/api/agents/me/llm-usage/estimate', {
    method: 'POST',
    body: JSON.stringify({ minutes, preset }),
  });
}

// --------------------------------------------------------------- procedures --

export function fetchProcedures(): Promise<{ procedures: Procedure[]; limit: number; synced: boolean }> {
  return apiFetch('/api/agents/me/procedures');
}

/** `mode` memilih POST (SOP baru) atau PATCH (SOP yang sudah ada). */
export function saveProcedure(
  procedure: Procedure,
  mode: 'create' | 'update' = 'create',
): Promise<{ procedure: Procedure; procedures: Procedure[] }> {
  if (mode === 'update') {
    return apiFetch(`/api/agents/me/procedures/${enc(procedure.procedure_id)}`, {
      method: 'PATCH',
      body: JSON.stringify({
        name: procedure.name,
        trigger: procedure.trigger ?? '',
        steps: procedure.steps,
        enabled: procedure.enabled,
      }),
    });
  }
  return apiFetch('/api/agents/me/procedures', {
    method: 'POST',
    body: JSON.stringify({
      name: procedure.name,
      trigger: procedure.trigger ?? '',
      steps: procedure.steps,
      enabled: procedure.enabled,
    }),
  });
}

export function deleteProcedure(procedureId: string): Promise<{ procedures: Procedure[] }> {
  return apiFetch(`/api/agents/me/procedures/${enc(procedureId)}`, { method: 'DELETE' });
}

export function compileProcedures(): Promise<{
  compiled: { procedure_id: string; name: string; payload: Record<string, unknown> }[];
  synced: boolean;
  warnings: string[];
}> {
  return apiFetch('/api/agents/me/procedures/compile', { method: 'POST', body: JSON.stringify({}) });
}

// ---------------------------------------------------------------- aksi/tools --

export function fetchToolsCatalog(): Promise<{ tools: ToolCatalogItem[]; plan_code: PlanCode }> {
  return apiFetch('/api/agents/tools');
}

export function fetchTenantTools(): Promise<{ tools: TenantTool[]; warnings: string[] }> {
  return apiFetch('/api/agents/me/tools');
}

export function saveTenantTools(tools: TenantTool[]): Promise<{ tools: TenantTool[]; warnings: string[] }> {
  return apiFetch('/api/agents/me/tools', {
    method: 'PUT',
    body: JSON.stringify({ tools }),
  });
}

export function validateWebhookUrl(url: string): Promise<{ valid: boolean; normalized: string }> {
  return apiFetch('/api/agents/me/tools/webhook/validate', {
    method: 'POST',
    body: JSON.stringify({ url }),
  });
}

/**
 * Kunci akses hanya hidup di parameter ini: dikirim sekali, tidak pernah
 * disimpan di state setelah sukses, dan tidak pernah diminta kembali dari server.
 */
export function saveWebhookSecret(body: {
  name: string;
  url: string;
  auth_header: string;
  secret_value: string;
}): Promise<{ saved: boolean; secret_ref: string; warnings: string[] }> {
  return apiFetch('/api/agents/me/tools/webhook', {
    method: 'PUT',
    body: JSON.stringify(body),
  });
}

// --------------------------------------------------------------- pengetahuan --

export function fetchKnowledgeBase(): Promise<KnowledgeListResponse> {
  return apiFetch('/api/agents/knowledge-base');
}

export function addKnowledgeText(
  name: string,
  text: string,
): Promise<{ document: KnowledgeDocument; documents: KnowledgeDocument[] }> {
  return apiFetch('/api/agents/knowledge-base/text', {
    method: 'POST',
    body: JSON.stringify({ name, text }),
  });
}

export function addKnowledgeUrl(
  name: string,
  url: string,
): Promise<{ document: KnowledgeDocument; documents: KnowledgeDocument[] }> {
  return apiFetch('/api/agents/knowledge-base/url', {
    method: 'POST',
    body: JSON.stringify({ name, url }),
  });
}

export function addKnowledgeFile(
  file: File,
  name?: string,
): Promise<{ document: KnowledgeDocument; documents: KnowledgeDocument[] }> {
  const form = new FormData();
  form.append('file', file);
  if (name) form.append('name', name);
  return apiFetch('/api/agents/knowledge-base/file', {
    method: 'POST',
    body: form as unknown as BodyInit,
  });
}

export function crawlKnowledgeUrl(
  url: string,
  name?: string,
): Promise<{ job: { status: string }; documents: KnowledgeDocument[] }> {
  return apiFetch('/api/agents/knowledge-base/crawl', {
    method: 'POST',
    body: JSON.stringify({ url, name: name || undefined }),
  });
}

export function deleteKnowledgeDocument(
  documentId: string,
): Promise<{ deleted: boolean; documents: KnowledgeDocument[] }> {
  return apiFetch(`/api/agents/knowledge-base/${enc(documentId)}`, { method: 'DELETE' });
}

export function resyncKnowledgeDocument(documentId: string): Promise<{ document: KnowledgeDocument }> {
  return apiFetch(`/api/agents/knowledge-base/${enc(documentId)}/resync`, { method: 'POST' });
}

export function fetchKnowledgeSize(): Promise<{
  used_bytes: number | null;
  document_count: number | null;
  limit: number | null;
  indexed: boolean | null;
  note: string;
}> {
  return apiFetch('/api/agents/knowledge-base/size');
}

// ------------------------------------------------------------------ insight --

export function fetchTopics(days = 28): Promise<TopicsOverview> {
  return apiFetch('/api/agents/me/insights/topics', { params: { days: String(days) } });
}

export function fetchEvaluations(days = 28): Promise<EvaluationOverview> {
  return apiFetch('/api/agents/me/insights/evaluations', { params: { days: String(days) } });
}

// ------------------------------------------------------------- uji otomatis --

export function fetchTests(): Promise<{
  scenarios: TestScenario[];
  quota: TestQuota;
  credit_fee: number;
  suggested: TestScenario[];
}> {
  return apiFetch('/api/agents/tests');
}

/** `mode` memilih POST (skenario baru) atau PATCH (skenario yang sudah ada). */
export function saveTest(
  scenario: TestScenario,
  mode: 'create' | 'update' = 'create',
): Promise<{ scenario: TestScenario; scenarios: TestScenario[] }> {
  const body = JSON.stringify({
    test_id: scenario.test_id,
    name: scenario.name,
    description: scenario.description ?? '',
    utterances: scenario.utterances,
    expected_behavior: scenario.expected_behavior ?? '',
  });
  if (mode === 'update') {
    return apiFetch(`/api/agents/tests/${enc(scenario.test_id)}`, { method: 'PATCH', body });
  }
  return apiFetch('/api/agents/tests', { method: 'POST', body });
}

export function deleteTest(testId: string): Promise<{ scenarios: TestScenario[] }> {
  return apiFetch(`/api/agents/tests/${enc(testId)}`, { method: 'DELETE' });
}

export function runTests(
  testIds: string[],
  simulate = true,
): Promise<{ results: TestResultRow[]; credits_charged: number; quota: TestQuota; warnings: string[] }> {
  return apiFetch('/api/agents/tests/run', {
    method: 'POST',
    body: JSON.stringify({ test_ids: testIds, simulate }),
  });
}

export function fetchTestResults(days = 30): Promise<{ results: TestResultRow[]; quota: TestQuota }> {
  return apiFetch('/api/agents/tests/results', { params: { days: String(days) } });
}

// --------------------------------------------------------------------- tabs --

export { AGENT_STUDIO_TABS, type AgentStudioTab } from './agent-features';

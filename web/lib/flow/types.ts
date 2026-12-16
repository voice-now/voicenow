/**
 * Tipe alur agen dan otomasi.
 *
 * Bentuk kanonik ada di `shared/agent-flow.schema.json` dan
 * `shared/automation.schema.json`; validator Python membaca berkas itu langsung.
 * Berkas ini menyalin bentuknya untuk web. `web/tests/flow-schema-parity.test.mjs`
 * membandingkan kunci di sini dengan skema bersama dan gagal bila berbeda, jadi
 * salinan tidak boleh menyimpang.
 */

export const FLOW_VERSION = 1;

export type FlowTemplate = 'receptionist' | 'support' | 'sales' | 'blank';

export type FieldType = 'text' | 'number' | 'date' | 'time' | 'choice' | 'yesno' | 'phone';

export type NeedAction = 'capture' | 'handoff' | 'link' | 'answer';

export type AfterHours = 'capture' | 'info';

/** Data yang ditanyakan agen untuk satu kebutuhan. */
export type FlowField = {
  key: string;
  label: string;
  type: FieldType;
  req: boolean;
  ask: string;
  unit?: string;
  sample?: string;
  /** Batas angka; lebih dari ini diteruskan ke staf (D-A). */
  max?: number | null;
  options?: string[];
};

/** Satu pilihan yang dikenali agen, mis. Reservasi meja. */
export type FlowNeed = {
  id: string;
  lib: string;
  on: boolean;
  name: string;
  /** Contoh ucapan pelanggan; petunjuk untuk model, bukan kata kunci kaku. */
  when: string[];
  /** Satu kalimat contoh utuh untuk saran di Uji agen (dari katalog). */
  sample?: string;
  fields: FlowField[];
  action: NeedAction;
  link: string;
  /** Id otomasi berpemicu "Dipanggil agen". */
  automation: string;
};

/** Bila agen tidak yakin: teruskan ke staf atau minta ulang sekali (migrasi `rules.unsure`/`workflow.fallback`). */
export type FlowUnsure = 'escalate' | 'reask';

export type FlowRules = {
  afterHours: AfterHours;
  silence: boolean;
  spam: boolean;
  /** Jalur "Pertanyaan umum" aktif (migrasi `intents.faq`). */
  faq: boolean;
  unsure: FlowUnsure;
};

export type Flow = {
  version: number;
  template: FlowTemplate;
  needs: FlowNeed[];
  rules: FlowRules;
  /** Kalimat penutup yang diucapkan agen (migrasi `workflow.closing`). */
  closing?: string;
  /** Penanda alur hasil migrasi aturan lama NR-16. */
  legacy_nr16?: boolean;
};

// ------------------------------------------------------------------ otomasi --

export type TriggerType =
  | 'call_ended'
  | 'call_dropped'
  | 'request_new'
  | 'request_confirmed'
  | 'request_done'
  | 'agent';

export type StepType =
  | 'message'
  | 'ask'
  | 'notify'
  | 'wait'
  | 'branch'
  | 'hours'
  | 'update'
  | 'webhook'
  | 'run';

export type AnswerType = 'choice' | 'yesno' | 'rating' | 'number' | 'date' | 'text';

export type BranchOp = 'eq' | 'neq' | 'lte' | 'gte' | 'has';

export type WaitUnit = 'menit' | 'jam' | 'hari';

export type RequestStatus = 'confirmed' | 'completed' | 'cancelled' | 'escalated';

/** Satu langkah; `yes`/`no` membuatnya bercabang. */
export type AutomationStep = {
  id: string;
  type: StepType;
  text?: string;
  answer?: AnswerType;
  options?: string[];
  timeout?: number;
  timeoutUnit?: WaitUnit;
  mode?: 'for' | 'before';
  amount?: number;
  unit?: WaitUnit;
  at?: string;
  var?: string;
  op?: BranchOp;
  value?: string;
  status?: RequestStatus;
  url?: string;
  target?: string;
  yes?: AutomationStep[];
  no?: AutomationStep[];
};

export type AutomationTrigger = {
  type: TriggerType;
  outcome?: 'all' | 'request' | 'staff';
  need?: string;
};

export type AutomationVersion = {
  name: string;
  trigger: AutomationTrigger;
  steps: AutomationStep[];
};

export type AutomationStatus = 'draft' | 'active' | 'off';

export type AutomationAudience = 'customer' | 'team' | 'system';

/** Satu otomasi seperti yang dikembalikan daftar Otomasi. */
export type Automation = {
  id: string;
  template_id: string | null;
  status: AutomationStatus;
  audience: AutomationAudience;
  live: Partial<AutomationVersion>;
  draft: Partial<AutomationVersion>;
  dirty: boolean;
  runs_7d: number;
  activated_at: string | null;
  updated_at: string | null;
};

/** Hasil pemeriksaan tetap; error menahan Aktifkan/Terbitkan (K20). */
export type CheckItem = {
  level: 'error' | 'warn';
  text: string;
  need?: string;
  tab?: string;
  /** Stable code the UI uses to localize the check for the interface locale. */
  code?: string;
  params?: Record<string, string>;
};

/** Bagian katalog yang datang dari server (satu sumber: shared/flow-catalog.json). */
export type FlowCatalog = {
  fieldTypes: { id: FieldType; label: string }[];
  actions: { id: NeedAction; label: string; desc: string }[];
  needLibrary: Record<string, Omit<FlowNeed, 'id' | 'on'>>;
  agentTemplates: {
    id: FlowTemplate;
    name: string;
    icon: string;
    desc: string;
    goal: string;
  }[];
  rules: {
    id: string;
    kind: 'choice' | 'toggle' | 'locked';
    title: string;
    desc: string;
    options?: { id: string; label: string }[];
  }[];
  verticals: { id: string; label: string }[];
};

/** Jawaban `GET /api/agents/me/flow`. */
export type FlowPayload = {
  tenant_id: string;
  draft: Flow;
  published: Flow;
  draft_migrated: boolean;
  published_migrated: boolean;
  dirty: boolean;
  checks: CheckItem[];
  context: {
    name: string | null;
    vertical: string;
    hours_ready: boolean;
    admin_channel_ready: boolean;
    admin_channel: string;
    automation_enabled: boolean;
  };
  catalog: FlowCatalog;
  /** Nama kebutuhan yang dipasang tiap template untuk jenis bisnis tenant ini. */
  template_libs: Record<string, string[]>;
};

/** Jawaban `POST /api/automations/{id}/dry-run`. */
export type DryRunStep = {
  id: string;
  type: StepType;
  status: 'done' | 'waiting' | 'skipped' | 'failed';
  detail?: string;
  text?: string;
  reason?: string;
  defer_until?: string;
};

export type DryRunPayload = {
  result: {
    status: 'done' | 'waiting' | 'failed' | 'skipped';
    steps: DryRunStep[];
    variables: Record<string, unknown>;
    skipped_reason?: string;
    resume?: Record<string, unknown>;
  };
  would_send: { channel: string; to: string; text: string }[];
  note: string;
};


/** Satu giliran pada jejak Uji agen (F8) — dari runtime, bukan dari peramban. */
export type UjiTurn = {
  caller: string;
  need_id?: string;
  need_name?: string;
  detected_from?: string;
  /** Data yang benar-benar terbaca dari ucapan pelanggan, sudah berlabel. */
  read?: string[];
  asked_key?: string;
  asked_label?: string;
  /** Kalimat tanya yang akan diinstruksikan runtime pada giliran ini. */
  question?: string;
  stopped?: string;
  stopped_reason?: string;
  over_limit?: string;
  /** Section yang disuntikkan ke prompt giliran berikutnya. */
  hint?: string[];
  next_question?: string;
};

export type UjiEvidence = {
  engine: string;
  uses_live_decision_code: boolean;
  uses_language_model: boolean;
  note: string;
};

export type UjiResult = {
  turns: UjiTurn[];
  need_name: string;
  asked: string[];
  known: Record<string, string>;
  stopped: string;
  next_question: string;
  escalates: boolean;
  escalates_reason: string;
  escalates_label: string;
  greeting: string;
  vertical_label: string;
  evidence: UjiEvidence;
  draft: boolean;
};

/**
 * Example agent configurations shown on the marketing site.
 *
 * Tool ids are the real registry from `src/tools.py` (TOOLS_SCHEMA) — do not
 * invent new ones here. Model/voice values come from `.env.example`.
 * The prose (instruction, tool kind labels) lives in the i18n dictionaries.
 */

export type ToolKind = 'availability' | 'booking' | 'knowledge' | 'transfer';

export type AgentTool = {
  /** Function name exactly as registered in src/tools.py */
  id: string;
  kind: ToolKind;
};

export type AgentConfig = {
  /** Identifier shown in the card header. Not translated. */
  name: string;
  tools: AgentTool[];
};

const AVAILABILITY: AgentTool = { id: 'check_availability', kind: 'availability' };
const CREATE: AgentTool = { id: 'create_ticket', kind: 'booking' };
const UPDATE: AgentTool = { id: 'update_ticket', kind: 'booking' };
const FIND: AgentTool = { id: 'find_tickets', kind: 'booking' };
const KNOWLEDGE: AgentTool = { id: 'search_business_info', kind: 'knowledge' };
const ESCALATE: AgentTool = { id: 'escalate', kind: 'transfer' };

export const agents: Record<string, AgentConfig> = {
  hospitality: {
    name: 'resepsionis-villa',
    tools: [AVAILABILITY, CREATE, UPDATE, KNOWLEDGE, ESCALATE],
  },
  restoran: {
    name: 'host-restoran',
    tools: [AVAILABILITY, CREATE, FIND, KNOWLEDGE, ESCALATE],
  },
  klinik: {
    name: 'resepsionis-klinik',
    tools: [AVAILABILITY, CREATE, UPDATE, KNOWLEDGE, ESCALATE],
  },
  retail: {
    name: 'customer-service-toko',
    tools: [FIND, KNOWLEDGE, ESCALATE],
  },
  properti: {
    name: 'asisten-properti',
    tools: [AVAILABILITY, CREATE, KNOWLEDGE, ESCALATE],
  },
  logistik: {
    name: 'cek-resi',
    tools: [FIND, KNOWLEDGE, ESCALATE],
  },
};

/** The agent behind the live browser demo on the landing page. */
export const demoAgentSlug = 'hospitality';

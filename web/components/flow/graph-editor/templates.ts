/**
 * The four starter graphs offered when a tenant has no graph yet.
 *
 * They are deliberately small and readable: one honest conversation each, the
 * same four names as the step-list catalogue (`receptionist`, `support`,
 * `sales`, `blank`), and a valid version-2 document per
 * `shared/agent-flow.graph.schema.json` + `src/flow/graph/validate.py`.
 * Picking one only replaces the editor's local document; nothing is written
 * until the tenant saves.
 */
import type { GraphDoc } from '@/lib/flow/graph-types';

export type TemplateId = 'receptionist' | 'support' | 'sales' | 'blank';

export const TEMPLATE_IDS: TemplateId[] = ['receptionist', 'support', 'sales', 'blank'];

const blank: GraphDoc = {
  version: 2,
  nodes: {
    start_node: { type: 'start', edge_order: ['e_start_greet'] },
    greet: {
      type: 'say',
      message: { mode: 'literal', text: 'Halo! Ada yang bisa saya bantu?' },
      channel: 'customer',
      wait_for_user_response: true,
      edge_order: ['e_greet_end'],
    },
    end_node: { type: 'end', outcome: 'success' },
  },
  edges: {
    e_start_greet: {
      source: 'start_node',
      target: 'greet',
      forward_condition: { type: 'unconditional' },
    },
    e_greet_end: {
      source: 'greet',
      target: 'end_node',
      forward_condition: { type: 'unconditional' },
    },
  },
};

const receptionist: GraphDoc = {
  version: 2,
  nodes: {
    start_node: { type: 'start', edge_order: ['e_start_greet'] },
    greet: {
      type: 'say',
      message: { mode: 'literal', text: 'Halo, terima kasih sudah menghubungi kami.' },
      channel: 'customer',
      edge_order: ['e_greet_ask'],
    },
    ask: {
      type: 'prompt_agent',
      additional_prompt:
        'Find out what the guest needs: a table reservation, a private event, or a question about the business.',
      capture: [
        { key: 'name', kind: 'text', label: 'Name', ask: 'May I have your name?', req: true },
        {
          key: 'party_size',
          kind: 'number',
          label: 'Party size',
          ask: 'For how many people?',
          req: true,
        },
      ],
      edge_order: ['e_ask_reserve', 'e_ask_handoff'],
    },
    reserve: {
      type: 'say',
      message: {
        mode: 'literal',
        text: 'Baik, saya catat. Tim kami akan mengonfirmasi ketersediaannya.',
      },
      channel: 'customer',
      edge_order: ['e_reserve_end'],
    },
    handoff: {
      type: 'handoff',
      reason: 'The guest asked for something the agent could not complete.',
      edge_order: ['e_handoff_end'],
    },
    end_node: { type: 'end', outcome: 'success' },
  },
  edges: {
    e_start_greet: {
      source: 'start_node',
      target: 'greet',
      forward_condition: { type: 'unconditional' },
    },
    e_greet_ask: {
      source: 'greet',
      target: 'ask',
      forward_condition: { type: 'unconditional' },
    },
    e_ask_reserve: {
      source: 'ask',
      target: 'reserve',
      forward_condition: {
        type: 'expression',
        expr: { eq: [{ $var: 'detected_need' }, 'reservation'] },
      },
    },
    e_ask_handoff: {
      source: 'ask',
      target: 'handoff',
      forward_condition: { type: 'unconditional' },
    },
    e_reserve_end: {
      source: 'reserve',
      target: 'end_node',
      forward_condition: { type: 'unconditional' },
    },
    e_handoff_end: {
      source: 'handoff',
      target: 'end_node',
      forward_condition: { type: 'unconditional' },
    },
  },
};

const support: GraphDoc = {
  version: 2,
  nodes: {
    start_node: { type: 'start', edge_order: ['e_start_greet'] },
    greet: {
      type: 'say',
      message: { mode: 'literal', text: 'Halo, ada kendala yang bisa kami bantu?' },
      channel: 'customer',
      edge_order: ['e_greet_triage'],
    },
    triage: {
      type: 'prompt_agent',
      additional_prompt:
        'Ask one clarifying question at a time and decide whether this needs a ticket or is answered by the knowledge base.',
      capture: [{ key: 'issue', kind: 'text', label: 'Issue', ask: 'What is not working?' }],
      edge_order: ['e_triage_ticket', 'e_triage_answer'],
    },
    ticket: {
      type: 'tool',
      tool: 'create_ticket',
      arguments: { need: 'support', fields: { $var: 'flow_fields' } },
      result_key: 'ticket_result',
      on_error: 'continue',
      edge_order: ['e_ticket_end'],
    },
    answer: {
      type: 'say',
      message: { mode: 'literal', text: 'Saya bantu jelaskan dari panduan layanan kami.' },
      channel: 'customer',
      edge_order: ['e_answer_end'],
    },
    end_node: { type: 'end', outcome: 'success' },
  },
  edges: {
    e_start_greet: {
      source: 'start_node',
      target: 'greet',
      forward_condition: { type: 'unconditional' },
    },
    e_greet_triage: {
      source: 'greet',
      target: 'triage',
      forward_condition: { type: 'unconditional' },
    },
    e_triage_ticket: {
      source: 'triage',
      target: 'ticket',
      forward_condition: {
        type: 'llm',
        sentence: 'The customer described a problem that needs a ticket for the team.',
      },
    },
    e_triage_answer: {
      source: 'triage',
      target: 'answer',
      forward_condition: { type: 'unconditional' },
    },
    e_ticket_end: {
      source: 'ticket',
      target: 'end_node',
      forward_condition: { type: 'unconditional' },
    },
    e_answer_end: {
      source: 'answer',
      target: 'end_node',
      forward_condition: { type: 'unconditional' },
    },
  },
};

const sales: GraphDoc = {
  version: 2,
  nodes: {
    start_node: { type: 'start', edge_order: ['e_start_greet'] },
    greet: {
      type: 'say',
      message: { mode: 'literal', text: 'Halo, terima kasih sudah bertanya tentang layanan kami.' },
      channel: 'customer',
      edge_order: ['e_greet_qualify'],
    },
    qualify: {
      type: 'prompt_agent',
      additional_prompt:
        'Understand the need, the timeline and the budget before offering anything. Never promise a price.',
      capture: [{ key: 'need', kind: 'text', label: 'Need', ask: 'What are you hoping to set up?' }],
      edge_order: ['e_qualify_lead'],
    },
    lead: {
      type: 'update_state',
      updates: [{ key: 'lead_interest', expr: { $var: 'detected_need' } }],
      edge_order: ['e_lead_handoff'],
    },
    handoff: {
      type: 'handoff',
      reason: 'The sales team should confirm availability and pricing.',
      edge_order: ['e_handoff_end'],
    },
    end_node: { type: 'end', outcome: 'success' },
  },
  edges: {
    e_start_greet: {
      source: 'start_node',
      target: 'greet',
      forward_condition: { type: 'unconditional' },
    },
    e_greet_qualify: {
      source: 'greet',
      target: 'qualify',
      forward_condition: { type: 'unconditional' },
    },
    e_qualify_lead: {
      source: 'qualify',
      target: 'lead',
      forward_condition: { type: 'unconditional' },
    },
    e_lead_handoff: {
      source: 'lead',
      target: 'handoff',
      forward_condition: { type: 'unconditional' },
    },
    e_handoff_end: {
      source: 'handoff',
      target: 'end_node',
      forward_condition: { type: 'unconditional' },
    },
  },
};

export const TEMPLATES: Record<TemplateId, GraphDoc> = {
  receptionist,
  support,
  sales,
  blank,
};

/** A fresh copy, so editing a starter never mutates the module constant. */
export function templateGraph(id: TemplateId): GraphDoc {
  return JSON.parse(JSON.stringify(TEMPLATES[id])) as GraphDoc;
}

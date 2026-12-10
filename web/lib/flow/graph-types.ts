/**
 * Version-2 agent graph — the shapes the form editor edits and saves.
 *
 * The canonical document is `shared/agent-flow.graph.schema.json`; the server
 * validator in `src/flow/graph/validate.py` is the authority on what is valid,
 * so these types stay structural. The form editor deliberately keeps unknown
 * keys (`x-legacy-step`, future additions) so saving an untouched document
 * reproduces it byte for byte.
 */

export const GRAPH_VERSION = 2;

export type NodeType =
  | 'start'
  | 'say'
  | 'wait'
  | 'prompt_agent'
  | 'tool'
  | 'update_state'
  | 'handoff'
  | 'end';

/** Types a tenant can add. `start` exists already and is never added. */
export type AddableNodeType = Exclude<NodeType, 'start'>;

export const ADDABLE_NODE_TYPES: AddableNodeType[] = [
  'say',
  'wait',
  'prompt_agent',
  'tool',
  'update_state',
  'handoff',
  'end',
];

/** The five comparisons the expression builder writes (the ones run 2c defines). */
export type ComparisonOp = 'eq' | 'neq' | 'gte' | 'lte' | 'has';

export const COMPARISON_OPS: ComparisonOp[] = ['eq', 'neq', 'gte', 'lte', 'has'];

export type TimeoutUnit = 'second' | 'minute' | 'hour' | 'day';

export const TIMEOUT_UNITS: TimeoutUnit[] = ['second', 'minute', 'hour', 'day'];

export type CaptureKind = 'text' | 'number' | 'date' | 'time' | 'choice' | 'yesno' | 'phone';

export const CAPTURE_KINDS: CaptureKind[] = [
  'text',
  'number',
  'date',
  'time',
  'choice',
  'yesno',
  'phone',
];

export type Expression = string | number | boolean | null | { [operator: string]: unknown };

export type Condition =
  | { type: 'unconditional' }
  | { type: 'llm'; sentence: string }
  | { type: 'expression'; expr: Expression };

export type GraphEdge = {
  source: string;
  target: string;
  forward_condition: Condition;
};

export type CaptureField = {
  key: string;
  kind: CaptureKind;
  label?: string;
  ask?: string;
  req?: boolean;
  unit?: string;
  options?: string[];
  [key: string]: unknown;
};

export type Timeout = {
  after: { amount: number; unit: TimeoutUnit };
  target: string;
};

/** Where the editor draws a node. Absent means "let the editor lay it out". */
export type NodePosition = { x: number; y: number };

/**
 * One node. Named fields cover the eight types; the index signature keeps
 * `x-` audit keys and anything a later run adds.
 */
export type GraphNode = {
  type: NodeType;
  position?: NodePosition;
  edge_order?: string[];
  message?: { mode: 'literal' | 'prompt'; text?: string };
  channel?: 'customer' | 'team';
  capture?: CaptureField[];
  wait_for_user_response?: boolean;
  on_timeout?: Timeout;
  additional_prompt?: string;
  tool?: string;
  arguments?: Record<string, unknown>;
  result_key?: string;
  on_error?: 'continue' | 'stop';
  updates?: { key: string; expr: Expression }[];
  reason?: string;
  summary_expr?: Expression;
  outcome?: string;
  [key: string]: unknown;
};

export type GraphDoc = {
  version: 2;
  nodes: Record<string, GraphNode>;
  edges: Record<string, GraphEdge>;
};

/** One validator message, placed on the field that owns it. */
export type ServerError = { path: string; message: string };

export type HumanDecision = {
  kind: string;
  where: string;
  decision: string;
  reason: string;
};

/** `GET /api/agents/me/flow?format=graph`. */
export type GraphView = {
  source: 'graph' | 'steps';
  graph: GraphDoc | null;
  warnings: string[];
  needs_human_decision: HumanDecision[];
};

/** `POST /api/agents/me/flow/migrate`. */
export type MigrateResult = {
  applied: boolean;
  source: 'graph' | 'steps';
  graph: GraphDoc;
  warnings: string[];
  needs_human_decision: HumanDecision[];
};

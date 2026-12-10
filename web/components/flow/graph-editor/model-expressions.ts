/**
 * Expression helpers: text ⇄ expression, the small condition builder and the
 * variable picker's suggestions. Pure, so `graph-editor-model` tests them.
 */
import { COMPARISON_OPS } from '@/lib/flow/graph-types';
import type { ComparisonOp, Condition, Expression, GraphDoc } from '@/lib/flow/graph-types';

export type BuilderRow = { variable: string; op: ComparisonOp; value: string };

export type ConditionBuilder =
  | { mode: 'unconditional' }
  | { mode: 'llm'; sentence: string }
  | {
      mode: 'expression';
      joiner: 'all_of' | 'any_of';
      negate: boolean;
      rows: BuilderRow[];
    };

export function expressionText(expr: Expression | undefined): string {
  if (expr === undefined || expr === null) return '';
  if (typeof expr !== 'object') return String(expr);
  const entries = Object.entries(expr);
  if (!entries.length) return '';
  const [operator, operand] = entries[0];
  if (operator === '$var') return `$${String(operand)}`;
  const inner = Array.isArray(operand) ? operand.map((item) => expressionText(item as Expression)) : [];
  return `${operator}(${inner.join(', ')})`;
}

/** Text input -> expression: `$name` is a variable, literals stay literals. */
export function expressionValue(text: string): Expression {
  const trimmed = text.trim();
  if (trimmed.startsWith('$')) return { $var: trimmed.slice(1) };
  if (trimmed === 'true') return true;
  if (trimmed === 'false') return false;
  if (trimmed === 'null' || trimmed === '') return '';
  if (/^-?\d+(?:\.\d+)?$/.test(trimmed)) return Number(trimmed);
  return text;
}

/** Tool argument value -> text, so a `$var` reference is one `$name` away. */
export function argumentText(value: unknown): string {
  if (value && typeof value === 'object' && !Array.isArray(value) && '$var' in value) {
    return `$${String((value as { $var?: unknown }).$var)}`;
  }
  if (value === null || value === undefined) return '';
  return typeof value === 'string' ? value : JSON.stringify(value);
}

export function argumentValue(text: string): unknown {
  const trimmed = text.trim();
  if (trimmed.startsWith('$')) return { $var: trimmed.slice(1) };
  return text;
}

/** Every variable name the document mentions, for the picker's suggestions. */
export function collectVariables(doc: GraphDoc): string[] {
  const found = new Set<string>();
  const visit = (value: unknown) => {
    if (!value || typeof value !== 'object') return;
    if (Array.isArray(value)) {
      value.forEach(visit);
      return;
    }
    for (const [key, item] of Object.entries(value)) {
      if (key === '$var' && typeof item === 'string' && item) found.add(item);
      else visit(item);
    }
  };
  for (const node of Object.values(doc.nodes)) {
    for (const field of node.capture ?? []) if (field.key) found.add(field.key);
    for (const update of node.updates ?? []) if (update.key) found.add(update.key);
    visit(node.arguments);
    visit(node.summary_expr);
  }
  visit(doc.edges);
  return [...found].sort();
}

/**
 * Insert a `{name}` placeholder at the caret. A `{` (or the `{{` a tenant may
 * already have typed) immediately before the caret is replaced by the
 * placeholder, so the picker finishes the token instead of doubling it. The
 * engine substitutes single braces (`compile._fill`), so that is what we write.
 */
export function insertVariable(
  text: string,
  name: string,
  start: number,
  end = start,
): { text: string; caret: number } {
  const from = Math.min(Math.max(start, 0), text.length);
  const to = Math.min(Math.max(end, from), text.length);
  const before = text.slice(0, from).replace(/\{{1,2}$/, '');
  const token = `{${name}}`;
  return { text: `${before}${token}${text.slice(to)}`, caret: before.length + token.length };
}

function singleKey(value: unknown): [string, unknown] | null {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null;
  const entries = Object.entries(value as Record<string, unknown>);
  return entries.length === 1 ? entries[0] : null;
}

function comparisonRow(value: unknown): BuilderRow | null {
  const entry = singleKey(value);
  if (!entry) return null;
  const [op, operands] = entry;
  if (!(COMPARISON_OPS as string[]).includes(op)) return null;
  if (!Array.isArray(operands) || operands.length !== 2) return null;
  const [left, right] = operands;
  const variable = (left as { $var?: unknown } | null)?.$var;
  if (typeof variable !== 'string') return null;
  if (right !== null && typeof right === 'object') return null;
  return { variable, op: op as ComparisonOp, value: right === null ? '' : String(right) };
}

/** Builder state for a condition, or `null` when it is outside the builder's shapes. */
export function parseCondition(condition: Condition): ConditionBuilder | null {
  if (condition.type === 'unconditional') return { mode: 'unconditional' };
  if (condition.type === 'llm') return { mode: 'llm', sentence: condition.sentence };
  let expr: unknown = condition.expr;
  let negate = false;
  const not = singleKey(expr);
  if (not?.[0] === 'not') {
    const operands = not[1];
    if (!Array.isArray(operands) || operands.length !== 1) return null;
    expr = operands[0];
    negate = true;
  }
  const row = comparisonRow(expr);
  if (row) return { mode: 'expression', joiner: 'all_of', negate, rows: [row] };
  const group = singleKey(expr);
  if (group?.[0] !== 'all_of' && group?.[0] !== 'any_of') return null;
  const operands = group[1];
  if (!Array.isArray(operands) || operands.length === 0) return null;
  const rows = operands.map(comparisonRow);
  if (rows.some((item) => item === null)) return null;
  return {
    mode: 'expression',
    joiner: group[0],
    negate,
    rows: rows as BuilderRow[],
  };
}

export function buildCondition(builder: ConditionBuilder): Condition {
  if (builder.mode === 'unconditional') return { type: 'unconditional' };
  if (builder.mode === 'llm') return { type: 'llm', sentence: builder.sentence };
  const trees = builder.rows.map((row) => ({ [row.op]: [{ $var: row.variable }, row.value] }));
  const expr: Expression = trees.length === 1 ? trees[0] : { [builder.joiner]: trees };
  return { type: 'expression', expr: builder.negate ? { not: [expr] } : expr };
}

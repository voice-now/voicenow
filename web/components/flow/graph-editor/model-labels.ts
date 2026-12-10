/**
 * The one-line text drawn on an edge pill. Pure, so the model tests pin it.
 *
 * The words come from the dictionary: no user-facing sentence lives here. The
 * short expression form is deliberately terse (`city = "Bandung"`) and never
 * invents an `otherwise` branch; an unconditional edge is simply `Always`.
 */
import type { Condition, Expression } from '@/lib/flow/graph-types';

import { expressionText } from './model-expressions';

export type EdgeLabelWords = {
  always: string;
  /** e.g. `If {text}` */
  ifSentence: string;
  /** e.g. `if {text}` */
  ifExpression: string;
  and: string;
  or: string;
  not: string;
  ops: { eq: string; neq: string; gte: string; lte: string; has: string };
};

const COMPARISONS = ['eq', 'neq', 'gte', 'lte', 'has'] as const;
const MAX_EXPRESSION = 48;

function literal(value: unknown): string {
  if (typeof value === 'string') return JSON.stringify(value);
  if (value === null) return 'null';
  return String(value);
}

function shortForm(expr: unknown, words: EdgeLabelWords): string | null {
  if (expr === null || typeof expr !== 'object' || Array.isArray(expr)) {
    return literal(expr);
  }
  const entries = Object.entries(expr as Record<string, unknown>);
  if (entries.length !== 1) return null;
  const [operator, operand] = entries[0];
  if (operator === '$var') return typeof operand === 'string' ? operand : null;
  if (!Array.isArray(operand)) return null;

  if ((COMPARISONS as readonly string[]).includes(operator) && operand.length === 2) {
    const left = shortForm(operand[0], words);
    const right = shortForm(operand[1], words);
    if (left === null || right === null) return null;
    const symbol = words.ops[operator as keyof EdgeLabelWords['ops']] ?? operator;
    return `${left} ${symbol} ${right}`;
  }
  if (operator === 'not' && operand.length === 1) {
    const inner = shortForm(operand[0], words);
    return inner === null ? null : `${words.not} ${inner}`;
  }
  if ((operator === 'all_of' || operator === 'any_of') && operand.length > 0) {
    const parts = operand.map((item) => shortForm(item, words));
    if (parts.some((part) => part === null)) return null;
    const joiner = operator === 'all_of' ? words.and : words.or;
    return parts.join(` ${joiner} `);
  }
  return null;
}

/** A terse human form of an expression, truncated, with the raw text as fallback. */
export function shortExpression(expr: Expression | undefined, words: EdgeLabelWords): string {
  const short = expr === undefined ? null : shortForm(expr, words);
  const text = short ?? expressionText(expr);
  return text.length > MAX_EXPRESSION ? `${text.slice(0, MAX_EXPRESSION - 1)}…` : text;
}

export function edgeLabelText(condition: Condition, words: EdgeLabelWords): string {
  if (condition.type === 'unconditional') return words.always;
  if (condition.type === 'llm') {
    const sentence = condition.sentence.trim().replace(/[.?!]+$/, '');
    return words.ifSentence.replace('{text}', sentence);
  }
  return words.ifExpression.replace('{text}', shortExpression(condition.expr, words));
}

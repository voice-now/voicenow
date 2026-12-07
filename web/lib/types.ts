export interface LiveEvent {
  type: string;
  call_id?: string;
  text?: string;
  role?: 'user' | 'agent';
  name?: string;
  args?: Record<string, unknown>;
  result?: Record<string, unknown>;
  reason?: string;
  ts?: number;
}

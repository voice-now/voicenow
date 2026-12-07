/**
 * Unified realtime event type — merge of call DataChannel + SSE fleet.
 * Replaces scattered LiveEvent definitions in EventRow / call/page / lib/types.
 */
export type RealtimeEvent = {
  type: string; // stt | agent | tool_call | tool_result | metric | status | ticket_created | ticket_updated | call_started | call_ended | intervention | filler ...
  source?: string; // webrtc | whatsapp | operator
  call_id?: string;
  turn_id?: string; // e.g. "turn-3" — stable per pipeline turn
  seq?: number; // monotonic per call, for ordering/dedup (not ts)
  ts?: string; // ISO 8601 — display only, not dedup key
  text?: string;
  partial?: boolean; // true = streaming interim sentence, frontend should coalesce
  is_filler?: boolean; // true = filler WAV, render separately
  name?: string; // tool_call
  args?: Record<string, unknown>;
  result?: unknown;
  status?: string; // pending | success | error
  duration_ms?: number;
  error?: string;
  t_e2e?: number;
  action?: string;
  msg?: string;
  ticket_id?: number;
  vertical?: string;
  slots?: Record<string, unknown>;
  [k: string]: unknown;
};

export type CallState = 'idle' | 'connecting' | 'connected' | 'closed';

export type SseState = 'idle' | 'live' | 'lost' | 'reconnecting';

export type DeviceInfo = {
  deviceId: string;
  label: string;
  kind: MediaDeviceKind;
};

export type CallMetrics = {
  t_e2e?: number;
  stt_ms?: number;
  llm_first_ms?: number;
  tts_first_ms?: number;
};

'use client';

import { useMemo } from 'react';
import Fuse from 'fuse.js';
import type { RealtimeEvent } from '@/types/realtime';

type Filter = {
  q: string;
  source: string; // all | webrtc | whatsapp
  types: Set<string>; // empty = all
  callId: string; // empty = all
};

export function useTranscript(events: RealtimeEvent[], filter: Filter) {
  const fuse = useMemo(() => {
    if (!filter.q) return null;
    return new Fuse(events, { keys: ['text', 'name', 'msg', 'call_id'], threshold: 0.3, ignoreLocation: true });
  }, [events, filter.q]);

  const filtered = useMemo(() => {
    let out = events;
    if (filter.q && fuse) {
      out = fuse.search(filter.q).map((r) => r.item);
    }
    if (filter.source !== 'all') out = out.filter((e) => e.source === filter.source);
    if (filter.types.size > 0) out = out.filter((e) => filter.types.has(e.type));
    if (filter.callId) out = out.filter((e) => e.call_id === filter.callId);
    return out;
  }, [events, filter, fuse]);

  const grouped = useMemo(() => {
    const map = new Map<string, RealtimeEvent[]>();
    for (const e of filtered) {
      const key = e.call_id || 'no-call';
      if (!map.has(key)) map.set(key, []);
      map.get(key)!.push(e);
    }
    return map;
  }, [filtered]);

  return { filtered, grouped };
}

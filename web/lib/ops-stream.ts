'use client';

import { useEffect, useRef, useState, useCallback } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { buildApiUrl } from './api';
import { qk } from './queries';

// ---------------------------------------------------------------------------
// Singleton EventSource — refCount ensures one connection for all consumers
// ---------------------------------------------------------------------------

type ConnState = 'live' | 'lost' | 'reconnecting' | 'idle';

let _es: EventSource | null = null;
let _retry = 0;
let _connState: ConnState = 'idle';
let _stale = false;
let _lastEventAt = Date.now();
let _events: unknown[] = [];
let _refCount = 0;
let _staleTimer: ReturnType<typeof setInterval> | null = null;

const _connListeners = new Set<(s: ConnState) => void>();
const _staleListeners = new Set<(v: boolean) => void>();
const _eventListeners = new Set<(e: unknown) => void>();

function _notifyConn(s: ConnState) {
  _connState = s;
  _connListeners.forEach((cb) => cb(s));
}

function _notifyStale(v: boolean) {
  _stale = v;
  _staleListeners.forEach((cb) => cb(v));
}

function _pushEvent(evt: unknown) {
  _events = [evt, ..._events].slice(0, 100);
  _eventListeners.forEach((cb) => cb(evt));
}

async function _connect(qc: ReturnType<typeof useQueryClient> | null) {
  if (_es) return;
  _notifyConn(_retry === 0 ? 'live' : 'reconnecting');
  try {
    let url = buildApiUrl('/api/ops/stream');
    try {
      const { getSupabase } = await import('./supabase');
      const { data } = await getSupabase().auth.getSession();
      const token = data.session?.access_token;
      if (token) {
        const u = new URL(url, window.location.origin);
        u.searchParams.set('token', token);
        url = u.toString();
      }
    } catch {}
    const es = new EventSource(url);
    _es = es;

    es.onopen = () => {
      _notifyConn('live');
      _retry = 0;
      _lastEventAt = Date.now();
      _notifyStale(false);
    };

    es.onerror = () => {
      _notifyConn('lost');
      es.close();
      _es = null;
      _retry++;
      const delay = Math.min(15000, 1000 * 2 ** _retry);
      setTimeout(() => {
        if (_refCount > 0) _connect(qc);
      }, delay);
    };

    es.onmessage = (e) => {
      try {
        const evt = JSON.parse(e.data) as Record<string, unknown>;
        if ((evt as { type?: string }).type === 'heartbeat') return;
        _lastEventAt = Date.now();
        _notifyStale(false);
        _pushEvent(evt);
        const t = (evt as { type?: string }).type;
        if (t && (t.startsWith('ticket_') || t === 'escalate' || t === 'call_started' || t === 'call_ended')) {
          qc?.invalidateQueries({ queryKey: qk.opsState() });
          qc?.invalidateQueries({ queryKey: qk.tickets() });
        }
      } catch {
        // ignore malformed
      }
    };
  } catch {
    _notifyConn('lost');
  }

  if (!_staleTimer) {
    _staleTimer = setInterval(() => {
      if (Date.now() - _lastEventAt > 30000) _notifyStale(true);
    }, 5000);
  }
}

function _disconnect() {
  _refCount--;
  if (_refCount <= 0) {
    _refCount = 0;
    _es?.close();
    _es = null;
    _notifyConn('idle');
    if (_staleTimer) {
      clearInterval(_staleTimer);
      _staleTimer = null;
    }
  }
}

// ---------------------------------------------------------------------------
// Public hook
// ---------------------------------------------------------------------------

export function useOpsStream() {
  const qc = useQueryClient();
  const [connState, setConnState] = useState<ConnState>(_connState);
  const [stale, setStale] = useState(_stale);
  const [events, setEvents] = useState<unknown[]>(_events);
  const qcRef = useRef(qc);
  qcRef.current = qc;

  useEffect(() => {
    _refCount++;
    if (_refCount === 1) _connect(qcRef.current);
    else if (_connState === 'idle') _connect(qcRef.current);

    const onConn = (s: ConnState) => setConnState(s);
    const onStale = (v: boolean) => setStale(v);
    const onEvent = () => setEvents([..._events]);

    _connListeners.add(onConn);
    _staleListeners.add(onStale);
    _eventListeners.add(onEvent);

    // sync initial
    setConnState(_connState);
    setStale(_stale);
    setEvents([..._events]);

    return () => {
      _connListeners.delete(onConn);
      _staleListeners.delete(onStale);
      _eventListeners.delete(onEvent);
      _disconnect();
    };
  }, []);

  const reconnect = useCallback(() => {
    _es?.close();
    _es = null;
    _retry = 0;
    _connect(qcRef.current);
  }, []);

  return { connState, stale, events: events as unknown[], reconnect };
}

// For non-hook consumers (AppHeader badge count)
export function getOpsEvents(): unknown[] {
  return _events;
}

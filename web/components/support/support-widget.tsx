'use client';

import Link from 'next/link';
import { useCallback, useEffect, useRef, useState } from 'react';
import { MessagesSquare, Send, X } from 'lucide-react';
import { useT } from '@/lib/i18n/use-t';
import { useActivation } from '@/lib/dashboard/use-activation';
import { SUPPORT_OPEN_EVENT } from '@/lib/support/events';
import { supportApi, type ChatTurn, type Progress, type SupportView } from '@/lib/support/api';

const STORE_KEY = 'vn_support_chat';
const SEEN_KEY = 'vn_support_seen';

function readTurns(): ChatTurn[] {
  try {
    const raw = sessionStorage.getItem(STORE_KEY);
    return raw ? (JSON.parse(raw) as ChatTurn[]) : [];
  } catch {
    return [];
  }
}

function writeTurns(turns: ChatTurn[]) {
  try {
    sessionStorage.setItem(STORE_KEY, JSON.stringify(turns.slice(-20)));
  } catch {}
}

/**
 * Widget chat support di semua halaman konsol (EMPTY-STATE-20261117).
 *
 * Dua mode:
 * - Asisten: AI menjawab; riwayat hanya di sessionStorage peramban ini (server tidak
 *   menyimpan percakapan yang tidak diteruskan).
 * - Tim: setelah "Bicara dengan tim"/"Teruskan ke tim", percakapan disimpan server 30
 *   hari dan staf membalas dari /admin. Widget terbuka menarik balasan tiap 5 dtk
 *   (sekaligus menandai pemilik sedang melihat → tanpa email); tertutup tiap 30 dtk
 *   hanya untuk titik "ada balasan baru".
 */
export function SupportWidget() {
  const { t, locale } = useT();
  const en = locale === 'en';
  const s = t.common.support;
  const a = useActivation();
  const [open, setOpen] = useState(false);
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [team, setTeam] = useState<SupportView | null>(null);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [unread, setUnread] = useState(false);
  const listRef = useRef<HTMLDivElement>(null);

  const progress: Progress = {
    done: a.summary.done,
    current: a.current ? String((t.dashboard.checklist as unknown as Record<string, string>)[a.current.labelKey] ?? '') : '',
    steps: a.steps.map((st) => ({
      label: String((t.dashboard.checklist as unknown as Record<string, string>)[st.labelKey] ?? st.key),
      done: st.done,
    })),
  };

  useEffect(() => {
    setTurns(readTurns());
    const onOpen = () => setOpen(true);
    window.addEventListener(SUPPORT_OPEN_EVENT, onOpen);
    // Tautan di email balasan staf membawa ?support=1.
    if (new URLSearchParams(window.location.search).get('support') === '1') setOpen(true);
    return () => window.removeEventListener(SUPPORT_OPEN_EVENT, onOpen);
  }, []);

  const refresh = useCallback(async (seen: boolean) => {
    try {
      const view = await supportApi.conversation(seen);
      setTeam(view.conversation ? view : null);
      const last = view.messages[view.messages.length - 1];
      if (seen) {
        try {
          sessionStorage.setItem(SEEN_KEY, last?.id ?? '');
        } catch {}
        setUnread(false);
      } else if (last?.role === 'staff') {
        let seenId = '';
        try {
          seenId = sessionStorage.getItem(SEEN_KEY) ?? '';
        } catch {}
        setUnread(last.id !== seenId);
      }
    } catch {
      // Gagal menarik bukan alasan merusak halaman; coba lagi di putaran berikutnya.
    }
  }, []);

  // The OSS build has no support-team backend. Only poll after a team
  // conversation actually exists (opened by an escalation), never on every
  // authenticated page load, so an unavailable endpoint does not log 404s at
  // the user.
  const hasTeamConversation = Boolean(team);
  useEffect(() => {
    if (!open || !hasTeamConversation) return;
    void refresh(true);
    const id = setInterval(() => void refresh(true), 5_000);
    return () => clearInterval(id);
  }, [open, hasTeamConversation, refresh]);

  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight });
  }, [turns, team, busy, open]);

  async function escalate(history: ChatTurn[]) {
    setBusy(true);
    setError('');
    try {
      const view = await supportApi.escalate(history, progress);
      setTeam(view);
      setTurns([]);
      writeTurns([]);
    } catch {
      setError(s.error);
    } finally {
      setBusy(false);
    }
  }

  async function send(text: string) {
    const body = text.trim();
    if (!body || busy) return;
    setInput('');
    setError('');
    if (team) {
      setBusy(true);
      try {
        setTeam(await supportApi.send(body));
      } catch {
        setError(s.error);
        setInput(body);
      } finally {
        setBusy(false);
      }
      return;
    }
    const next: ChatTurn[] = [...turns, { role: 'user', content: body }];
    if (body === s.quick[2]) {
      await escalate(next);
      return;
    }
    setTurns(next);
    writeTurns(next);
    setBusy(true);
    try {
      const r = await supportApi.chat(next, progress);
      const withReply: ChatTurn[] = [...next, { role: 'assistant', content: r.reply, links: r.links, handoff: r.handoff }];
      setTurns(withReply);
      writeTurns(withReply);
    } catch {
      setError(s.error);
    } finally {
      setBusy(false);
    }
  }

  const bubble = (who: 'me' | 'ai' | 'staff', text: string, key: string, extra?: React.ReactNode) => (
    <div key={key} className={`flex flex-col ${who === 'me' ? 'items-end' : 'items-start'}`}>
      <span className="mb-0.5 text-[11px] text-[hsl(var(--muted-foreground))]">
        {who === 'me' ? s.you : who === 'staff' ? s.staff : s.ai}
      </span>
      <p
        className={`max-w-[85%] whitespace-pre-wrap rounded-2xl px-3 py-2 text-sm ${
          who === 'me'
            ? 'bg-[hsl(var(--primary))] text-[hsl(var(--primary-foreground))]'
            : who === 'staff'
              ? 'border border-[hsl(var(--primary))] bg-[hsl(var(--card))]'
              : 'bg-[hsl(var(--secondary))]'
        }`}
      >
        {text}
      </p>
      {extra}
    </div>
  );

  const lastTurn = turns[turns.length - 1];

  return (
    <>
      {open ? (
        <section
          role="dialog"
          aria-label={team ? s.teamTitle : s.title}
          data-testid="support-widget"
          className="fixed bottom-20 right-4 z-50 flex h-[min(560px,calc(100dvh-112px))] w-[min(380px,calc(100%_-_2rem))] flex-col overflow-hidden rounded-2xl border border-[hsl(var(--border))] bg-[hsl(var(--card))] shadow-md print:hidden"
        >
          <header className="flex items-center justify-between border-b border-[hsl(var(--border))] px-4 py-3">
            <p className="text-sm font-semibold">{team ? s.teamTitle : s.title}</p>
            <button
              type="button"
              onClick={() => setOpen(false)}
              aria-label={s.close}
              className="grid h-8 w-8 place-items-center rounded-md text-[hsl(var(--muted-foreground))] hover:bg-[hsl(var(--secondary))] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[hsl(var(--ring))]"
            >
              <X size={16} aria-hidden />
            </button>
          </header>

          <div ref={listRef} className="flex-1 space-y-3 overflow-y-auto px-4 py-3" aria-live="polite">
            {team ? (
              <>
                {team.messages.map((m) =>
                  bubble(m.role === 'owner' ? 'me' : m.role === 'staff' ? 'staff' : 'ai', m.body, m.id),
                )}
                <p className="pt-1 text-center text-[11px] text-[hsl(var(--muted-foreground))]">{s.closedNote}</p>
              </>
            ) : (
              <>
                {bubble('ai', s.greeting, 'greeting')}
                {turns.length === 0 ? (
                  <div className="flex flex-wrap gap-2 pt-1">
                    {s.quick.map((q) => (
                      <button
                        key={q}
                        type="button"
                        onClick={() => void send(q)}
                        className="min-h-[36px] rounded-full border border-[hsl(var(--border))] px-3 text-xs hover:bg-[hsl(var(--secondary))] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[hsl(var(--ring))]"
                      >
                        {q}
                      </button>
                    ))}
                  </div>
                ) : null}
                {turns.map((turn, i) =>
                  bubble(
                    turn.role === 'user' ? 'me' : 'ai',
                    turn.content,
                    `t-${i}`,
                    turn.role === 'assistant' && (turn.links?.length || (turn.handoff && turn === lastTurn)) ? (
                      <div className="mt-1.5 flex flex-wrap gap-2">
                        {turn.links?.map((l) => (
                          <Link
                            key={l.href}
                            href={l.href}
                            onClick={() => setOpen(false)}
                            className="min-h-[32px] rounded-full border border-[hsl(var(--border))] px-3 py-1.5 text-xs font-medium text-[hsl(var(--primary))] hover:bg-[hsl(var(--secondary))]"
                          >
                            {l.label}
                          </Link>
                        ))}
                        {turn.handoff && turn === lastTurn ? (
                          <button
                            type="button"
                            onClick={() => void escalate(turns)}
                            className="min-h-[32px] rounded-full bg-[hsl(var(--primary))] px-3 py-1.5 text-xs font-medium text-[hsl(var(--primary-foreground))]"
                          >
                            {s.handoff}
                          </button>
                        ) : null}
                      </div>
                    ) : null,
                  ),
                )}
              </>
            )}
            {busy ? <p className="text-xs text-[hsl(var(--muted-foreground))]">{s.thinking}</p> : null}
            {error ? <p role="alert" className="text-xs text-[hsl(var(--destructive))]">{error}</p> : null}
          </div>

          <form
            className="flex items-end gap-2 border-t border-[hsl(var(--border))] p-3"
            onSubmit={(e) => {
              e.preventDefault();
              void send(input);
            }}
          >
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  void send(input);
                }
              }}
              rows={1}
              maxLength={1000}
              placeholder={s.placeholder}
              aria-label={s.placeholder}
              className="min-h-[40px] flex-1 resize-none rounded-lg border border-[hsl(var(--border))] bg-[hsl(var(--background))] px-3 py-2 text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-[hsl(var(--ring))]"
            />
            <button
              type="submit"
              disabled={busy || !input.trim()}
              aria-label={s.send}
              className="grid h-10 w-10 shrink-0 place-items-center rounded-lg bg-[hsl(var(--primary))] text-[hsl(var(--primary-foreground))] disabled:opacity-50"
            >
              <Send size={16} aria-hidden />
            </button>
          </form>
        </section>
      ) : null}

      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-label={unread ? `${s.open}. ${s.unread}` : open ? s.close : s.open}
        aria-expanded={open}
        data-testid="support-bubble"
        title={en ? 'Support' : 'Bantuan'}
        className="vn-support-fab fixed bottom-4 right-4 z-50 grid size-11 place-items-center rounded-full border border-border bg-card text-muted-foreground shadow-sm hover:bg-secondary hover:text-foreground focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring print:hidden"
      >
        {open ? <X size={17} aria-hidden /> : <MessagesSquare size={17} aria-hidden />}
        {unread && !open ? (
          <span className="absolute -right-0.5 -top-0.5 h-3 w-3 rounded-full border-2 border-[hsl(var(--card))] bg-[hsl(var(--destructive))]" />
        ) : null}
      </button>
    </>
  );
}

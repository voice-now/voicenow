'use client';

import { Suspense, useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { Loader2, MessageSquare, PanelRight, Phone, RefreshCw, Send, SlidersHorizontal, X } from 'lucide-react';
import { OrbCallCard } from '@/components/vn/orb-call-card';
import { Pane, PaneBody, PaneHeader, Workspace } from '@/components/layout/prototype-workspace';
import { AutomatedTestingPanel } from '@/components/agents/AutomatedTestingPanel';

import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Skeleton } from '@/components/ui/skeleton';
import { apiErrorMessage } from '@/lib/i18n/errors';
import { useT } from '@/lib/i18n/use-t';
import { displayNeedSample } from '@/lib/flow/display';
import { fetchFlow, testFlow } from '@/lib/flow/api';
import type { FlowPayload, UjiResult, UjiTurn } from '@/lib/flow/types';
import { cn } from '@/lib/utils';

/**
 * Uji agen dengan jejak keputusan dari runtime (F8).
 *
 * Jejak di layar ini datang dari backend: `POST /api/agents/me/flow/uji`
 * memutar ulang ucapan pelanggan memakai modul keputusan yang **sama** dengan
 * panggilan hidup (`src/flow/runtime.py` + `ask_gate`), sehingga yang terlihat
 * di sini bukan tiruan peramban.
 *
 * Batas bukti ditulis di layar: tidak ada STT, TTS, atau model bahasa di sini.
 * Ucapan pelanggan diketik, bukan diucapkan, dan agen tidak benar-benar
 * bersuara; yang diperiksa adalah keputusan dan kalimat tanya yang akan
 * diinstruksikan runtime.
 */

const STOP_LABEL: Record<string, string> = {
  declined: 'Customer declined to answer',
  human_request: 'Customer asked for a human',
  over_limit: 'Data exceeded the limit',
  wrap_up: 'Conversation closed',
  already_captured: 'Request already captured',
};

function TurnTrace({ turn }: { turn: UjiTurn }) {
  const items: { label: string; value: string }[] = [];
  if (turn.need_name) items.push({ label: 'Need selected', value: turn.need_name });
  for (const read of turn.read ?? []) items.push({ label: 'Data read', value: read });
  if (turn.asked_label) {
    items.push({ label: 'Asked', value: `${turn.asked_label}: “${turn.question ?? ''}”` });
  }
  if (turn.stopped) {
    items.push({ label: 'Stop rule', value: STOP_LABEL[turn.stopped] ?? turn.stopped });
  }
  if (turn.next_question) items.push({ label: 'Next', value: `“${turn.next_question}”` });
  if (!items.length) return null;
  return (
    <ul className="mt-1 flex flex-col gap-1">
      {items.map((item, index) => (
        <li key={index} className="text-xs text-muted-foreground">
          <span className="font-medium text-foreground">{item.label}</span>: {item.value}
        </li>
      ))}
    </ul>
  );
}

function UjiAgenContent() {
  const { t, locale } = useT();
  const displayLocale: 'id' | 'en' = locale === 'en' ? 'en' : 'id';
  const router = useRouter();
  const searchParams = useSearchParams();
  const rawView = searchParams?.get('view');
  const view: 'uji' | 'otomatis' = rawView === 'otomatis' ? 'otomatis' : 'uji';
  const [payload, setPayload] = useState<FlowPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [utterances, setUtterances] = useState<string[]>([]);
  const [result, setResult] = useState<UjiResult | null>(null);
  const [draft, setDraft] = useState('');
  const [sending, setSending] = useState(false);
  const [started, setStarted] = useState(false);
  // §6.4: dua mode di satu halaman, mengetik (chat) atau benar-benar bicara (panggilan).
  const [modeChoice, setMode] = useState<'chat' | 'call' | null>(null);
  const mode: 'chat' | 'call' = modeChoice ?? (searchParams?.get('mode') === 'voice' ? 'call' : 'chat');
  const [mobilePane, setMobilePane] = useState<'settings' | 'inspector' | null>(null);

  function changeView(next: 'uji' | 'otomatis') {
    const params = new URLSearchParams(searchParams?.toString() ?? '');
    if (next === 'otomatis') params.set('view', 'otomatis');
    else params.delete('view');
    const query = params.toString();
    router.push(query ? `/agents/uji?${query}` : '/agents/uji');
  }

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setPayload(await fetchFlow());
      setUtterances([]);
      setResult(null);
      setStarted(false);
    } catch (e) {
      setError(apiErrorMessage(e, t.common.httpError));
    } finally {
      setLoading(false);
    }
  }, [t.common.httpError]);

  useEffect(() => {
    void load();
  }, [load]);

  const run = useCallback(
    async (next: string[]) => {
      setSending(true);
      setError(null);
      try {
        setResult(await testFlow(next));
        setUtterances(next);
        setStarted(true);
      } catch (e) {
        setError(apiErrorMessage(e, t.common.httpError));
      } finally {
        setSending(false);
      }
    },
    [t.common.httpError],
  );

  const send = () => {
    const text = draft.trim();
    if (!text) return;
    setDraft('');
    void run([...utterances, text]);
  };

  function restart() {
    setUtterances([]);
    setResult(null);
    setStarted(false);
    setDraft('');
  }

  if (loading) {
    return (
      <div className="flex flex-col gap-3" aria-busy="true">
        <Skeleton className="h-10 w-56" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }
  if (!payload) {
    return (
      <Card>
        <CardContent className="flex flex-col items-start gap-3 p-6">
          <p className="text-sm text-muted-foreground">{error || 'The flow could not be loaded yet.'}</p>
          <Button variant="outline" onClick={() => void load()}>Reload</Button>
        </CardContent>
      </Card>
    );
  }

  const librarySample = (lib: string): string =>
    (payload.catalog?.needLibrary as Record<string, { sample?: string }> | undefined)?.[lib]?.sample ?? '';
  const suggestions = payload.draft.needs
    .filter((need) => need.on)
    .map((need) => {
      const sample = need.sample || librarySample(need.lib) || need.when?.[0] || '';
      return displayNeedSample(sample, need.lib, displayLocale);
    })
    .filter((text): text is string => Boolean(text && text.trim()))
    .slice(0, 4);
  const errors = payload.checks.filter((c) => c.level === 'error');
  const needs = payload.draft.needs.filter((need) => need.on);

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3 xl:h-[calc(100dvh-76px)] xl:overflow-hidden" data-testid="uji-workspace">
      <h2 className="sr-only">Test agent</h2>
      <select
        aria-label="Test page view"
        value={view}
        onChange={(event) => changeView(event.target.value === 'otomatis' ? 'otomatis' : 'uji')}
        className="h-9 w-full shrink-0 rounded-[8px] border border-input bg-card px-3 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:opacity-80 disabled:cursor-not-allowed disabled:opacity-60 min-[901px]:hidden"
      >
        <option value="uji">Conversation test</option>
        <option value="otomatis">Automated test</option>
      </select>
      {view === 'uji' ? (
      <>
      {mobilePane ? <button type="button" aria-label="Close panel" className="fixed inset-0 z-40 bg-black/30 xl:hidden" onClick={() => setMobilePane(null)} /> : null}
      <Workspace className="min-h-0 flex-1">
        <Pane
          label="Test settings"
          testId="uji-settings-pane"
          className={mobilePane === 'settings' ? 'fixed inset-x-3 bottom-3 top-3 z-50 flex xl:static xl:inset-auto xl:z-auto' : 'hidden xl:flex'}
        >
          <PaneHeader
            title="Settings"
            meta={mode === 'call' ? 'Call' : 'Chat'}
            actions={<Button variant="ghost" size="icon" aria-label="Close settings" className="xl:hidden" onClick={() => setMobilePane(null)}><X className="h-4 w-4" /></Button>}
          />
          <PaneBody className="space-y-4 p-3">
            <div className="space-y-1.5">
              <p id="uji-mode-label" className="px-1 text-xs font-semibold text-[hsl(var(--muted-foreground))]">Test mode</p>
              <div className="flex flex-col gap-1.5" role="radiogroup" aria-labelledby="uji-mode-label">
                {[
                  { key: 'chat' as const, label: 'Chat', icon: MessageSquare },
                  { key: 'call' as const, label: 'Call', icon: Phone },
                ].map((item) => {
                  const ModeIcon = item.icon;
                  const active = mode === item.key;
                  return (
                    <Button
                      key={item.key}
                      type="button"
                      variant="outline"
                      size="sm"
                      role="radio"
                      aria-checked={active}
                      onClick={() => setMode(item.key)}
                      className={cn(
                        'h-9 w-full justify-start gap-2 rounded-[8px] shadow-none focus-visible:ring-2 active:translate-y-px disabled:cursor-not-allowed disabled:opacity-60',
                        active
                          ? 'border-[hsl(var(--accent-border))] bg-accent text-primary hover:bg-accent'
                          : 'border-border bg-card text-muted-foreground hover:bg-muted hover:text-foreground',
                      )}
                    >
                      <ModeIcon size={14} aria-hidden /> {item.label}
                    </Button>
                  );
                })}
              </div>
            </div>

            <div className="space-y-1.5 border-t border-[hsl(var(--border))] pt-4">
              <p className="px-1 text-xs font-semibold text-[hsl(var(--muted-foreground))]">Version under test</p>
              <p className="rounded-lg bg-[hsl(var(--secondary))] px-3 py-2 text-xs text-[hsl(var(--muted-foreground))]">Current flow draft</p>
            </div>

            {mode === 'chat' ? (
              <div className="space-y-1.5 border-t border-[hsl(var(--border))] pt-4">
                <p className="px-1 text-xs font-semibold text-[hsl(var(--muted-foreground))]">Example utterances</p>
                {suggestions.length ? (
                  <div className="flex flex-col gap-1">
                    {suggestions.map((text) => (
                      <button key={text} type="button" onClick={() => { setStarted(true); setDraft(text); }} className="rounded-lg px-2 py-2 text-left text-xs text-[hsl(var(--muted-foreground))] hover:bg-[hsl(var(--secondary))] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] focus-visible:ring-offset-2 active:opacity-80">
                        {text}
                      </button>
                    ))}
                  </div>
                ) : <p className="px-1 text-xs text-muted-foreground">No example utterances yet.</p>}
              </div>
            ) : null}

            {errors.length > 0 ? (
              <div className="border-t border-[hsl(var(--border))] pt-4 text-xs text-[hsl(var(--muted-foreground))]">
                <p>Problems in the draft: {errors.length}</p>
                <Link className="mt-1 inline-block underline" href="/agents/alur">Review flow</Link>
              </div>
            ) : null}
          </PaneBody>
        </Pane>

        <Pane label={mode === 'call' ? 'Call simulation' : 'Simulated conversation'} testId="uji-transcript-pane" className={mobilePane ? 'hidden xl:flex' : undefined}>
          <PaneHeader
            title={mode === 'call' ? 'Call simulation' : 'Simulated conversation'}
            actions={
              <div className="flex items-center gap-1">
                <Button variant="ghost" size="icon" aria-label="Open settings" className="xl:hidden" onClick={() => setMobilePane('settings')}><SlidersHorizontal className="h-4 w-4" /></Button>
                <Button variant="ghost" size="icon" aria-label="Open details" className="xl:hidden" onClick={() => setMobilePane('inspector')}><PanelRight className="h-4 w-4" /></Button>
                <Button variant="outline" size="sm" onClick={restart} disabled={!utterances.length && !draft}>
                  <RefreshCw className="mr-1.5 h-3.5 w-3.5" /> Restart
                </Button>
              </div>
            }
          />
          <PaneBody className="flex min-h-0 flex-1 flex-col gap-3 p-4">
            {mode === 'call' ? (
              <>
                <p className="text-xs leading-relaxed text-muted-foreground" data-testid="uji-call-evidence">
                  Voice testing uses the business agent from the approved and published draft. Up to three browser sessions are available, with a maximum of 90 seconds per session.
                </p>
                <OrbCallCard testId="uji-orb-call" startParams={{ preview: { persona_id: null } }} idleHint="Press to try the agent voice in your browser." />
              </>
            ) : (
              <>
                <p className="text-xs leading-relaxed text-muted-foreground" data-testid="uji-evidence">
                  Decisions on this screen come from the same runtime code used by real calls. There is no audio here; utterances are typed.
                </p>
                {!started ? (
                  <div className="flex flex-1 flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-[hsl(var(--border))] p-6 text-center">
                    <MessageSquare className="h-5 w-5 text-[hsl(var(--primary))]" aria-hidden />
                    <p className="text-sm text-[hsl(var(--muted-foreground))]">Pick an example utterance or type your own to start.</p>
                    <Button size="sm" variant="outline" onClick={() => void run(['Hello, I would like to ask something.'])} disabled={sending}>Start</Button>
                  </div>
                ) : null}
                {result ? (
                  <div className="flex flex-col gap-2" aria-live="polite">
                    <p className="vn-utter vn-utter--agent">
                      <span className="vn-utter__who">Agent</span>
                      <span>{result.greeting}</span>
                    </p>
                    {(result.turns ?? []).map((turn, index) => (
                      <div key={index} className="flex flex-col gap-1">
                        <p className="vn-utter vn-utter--customer">
                          <span className="vn-utter__who">Customer</span>
                          <span>{turn.caller}</span>
                        </p>
                        {turn.question ? (
                          <p className="vn-utter vn-utter--agent">
                            <span className="vn-utter__who">Agent</span>
                            <span>{turn.question}</span>
                          </p>
                        ) : null}
                        <details open={index === (result.turns.length ?? 0) - 1}>
                          <summary className="cursor-pointer text-xs text-muted-foreground">Decision trace</summary>
                          <TurnTrace turn={turn} />
                        </details>
                      </div>
                    ))}
                    {result.stopped ? (
                      <p className="vn-outcome" role="status">
                        <span className="vn-outcome__title">{STOP_LABEL[result.stopped] ?? result.stopped}</span>
                        {result.escalates_label ? <span>{result.escalates_label}</span> : null}
                      </p>
                    ) : null}
                  </div>
                ) : null}
                <div className="mt-auto flex gap-2">
                  <Input
                    value={draft}
                    onChange={(event) => setDraft(event.target.value)}
                    onKeyDown={(event) => { if (event.key === 'Enter') send(); }}
                    placeholder={started ? 'Type the customer utterance' : 'Pick an example on the left first'}
                    disabled={!started || sending}
                    aria-label="Customer utterance"
                  />
                  <Button onClick={send} disabled={!started || sending || !draft.trim()}>
                    {sending ? <Loader2 className="mr-2 h-4 w-4 animate-spin motion-reduce:animate-none" /> : <Send className="mr-2 h-4 w-4" />} Send
                  </Button>
                </div>
                {error ? <p className="text-sm text-destructive">{error}</p> : null}
              </>
            )}
          </PaneBody>
        </Pane>

        <Pane
          label="Under test"
          testId="uji-inspector-pane"
          className={mobilePane === 'inspector' ? 'fixed inset-x-3 bottom-3 top-3 z-50 flex xl:static xl:inset-auto xl:z-auto' : 'hidden xl:flex'}
        >
          <PaneHeader
            title="Under test"
            meta={mode === 'call' ? 'Call' : 'Chat'}
            actions={<Button variant="ghost" size="icon" aria-label="Close details" className="xl:hidden" onClick={() => setMobilePane(null)}><X className="h-4 w-4" /></Button>}
          />
          <PaneBody className="space-y-3 p-4">
            <div className="space-y-2 text-sm">
              <p className="text-muted-foreground">Greeting: “{result?.greeting || 'No greeting yet'}”</p>
              <p className="text-muted-foreground">Active needs: {needs.length}{result?.vertical_label ? ' · ' + result.vertical_label : ''}.</p>
              <p className="text-xs leading-relaxed text-muted-foreground">
                {payload.dirty ? 'This flow is still a draft; customer calls use the published version.' : 'The draft matches the published version.'}
              </p>
            </div>
            {result && result.asked.length > 0 ? <p className="text-xs text-muted-foreground" data-testid="uji-asked">Already asked: {result.asked.length} items, will not be repeated.</p> : null}
            <div className="space-y-1.5 border-t border-[hsl(var(--border))] pt-3">
              {payload.checks.map((check, index) => (
                <p key={index} className="text-xs leading-relaxed text-muted-foreground">
                  {check.level === 'error' ? 'Issue' : 'Note'}: {check.text}
                </p>
              ))}
            </div>
            <Link className="inline-block text-sm underline" href="/agents/alur">Back to Agent flow</Link>
          </PaneBody>
        </Pane>
      </Workspace>
      </>
      ) : (
        <div className="min-h-0 flex-1 overflow-y-auto pr-0.5" data-testid="uji-otomatis-view">
          <AutomatedTestingPanel />
        </div>
      )}
    </div>
  );
}

export default function UjiAgenPage() {
  return (
    <Suspense
      fallback={
        <div className="flex flex-col gap-3" aria-busy="true">
          <Skeleton className="h-10 w-56" />
          <Skeleton className="h-64 w-full" />
        </div>
      }
    >
      <UjiAgenContent />
    </Suspense>
  );
}

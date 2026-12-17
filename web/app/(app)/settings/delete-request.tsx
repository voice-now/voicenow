'use client';

import { useRef, useState } from 'react';
import Link from 'next/link';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { FieldError, focusFirstField } from '@/components/ui/field-error';
import { SectionHead } from '@/components/vn/section-head';
import { ApiError, apiFetch } from '@/lib/api';
import { useFmt } from '@/lib/i18n/use-fmt';
import { useT } from '@/lib/i18n/use-t';

// Deletion is manual in this build: the request records an audit entry and the
// operator follows docs/setup/privacy-and-data.md.
const PRIVACY_GUIDE = 'https://github.com/voice-now/voicenow/blob/main/docs/setup/privacy-and-data.md';
const PATH = '/api/account/deletion-request';
const KEY = ['account-deletion-request'] as const;

type DeletionRequest = { requested_at: string | null; deadline_at: string | null };

/** Contract: {requested_at: ISO|null, deadline_at: ISO|null}. Any other reply is not read as "no request". */
export function parseDeletionRequest(v: unknown): DeletionRequest {
  const o = v && typeof v === 'object' ? (v as Record<string, unknown>) : null;
  const ok = (x: unknown) => x === null || (typeof x === 'string' && x !== '');
  if (!o || !ok(o.requested_at) || !ok(o.deadline_at)) throw new Error('Invalid deletion request response');
  return { requested_at: o.requested_at as string | null, deadline_at: o.deadline_at as string | null };
}

/** Trimmed and case-insensitive, so mobile auto-capitalisation does not block a deliberate "Hapus". */
export function confirmWordMatches(input: string, word: string): boolean {
  return input.trim().toUpperCase() === word;
}

/** Self-serve account deletion request; emailing the privacy address stays available as the alternative. */
export function DeleteRequest() {
  const { t, locale } = useT();
  const en = locale === 'en';
  const fmt = useFmt();
  const d = t.account.settings.danger;
  const dl = d.dialog;
  const qc = useQueryClient();
  const status = useQuery({
    queryKey: KEY,
    queryFn: async ({ signal }) => parseDeletionRequest(await apiFetch<unknown>(PATH, { signal })),
    retry: false,
  });
  const [open, setOpen] = useState(false);
  const [word, setWord] = useState('');
  const [wordErr, setWordErr] = useState('');
  const [error, setError] = useState('');
  const [pending, setPending] = useState(false);
  // Set only while the status line is shown; after a successful request the trigger is gone, so focus goes here.
  const statusRef = useRef<HTMLParagraphElement>(null);

  const mail = (text: string) => {
    const [pre, post] = text.split('{email}');
    return <>{pre}<a href={PRIVACY_GUIDE} target="_blank" rel="noopener noreferrer" className="font-medium text-primary underline underline-offset-2">{en ? 'privacy and data guide' : 'panduan privasi dan data'}</a>{post}</>;
  };
  const [keptPre, keptPost] = dl.kept.split('{link}');
  const [labelPre, labelPost] = dl.confirmLabel.split('{word}');

  function toggle(next: boolean) {
    if (pending) return;
    setOpen(next);
    if (!next) { setWord(''); setWordErr(''); setError(''); }
  }

  /** The recorded request, or the message to show. Claims success only when the server confirms it. */
  async function send(): Promise<DeletionRequest | string> {
    let code = -1;
    try {
      const res = parseDeletionRequest(await apiFetch<unknown>(PATH, { method: 'POST', body: JSON.stringify({ confirm: true }) }));
      if (res.requested_at) return res;
    } catch (err) {
      if (err instanceof ApiError) code = err.status;
    }
    if (code === 403) return dl.forbidden;
    if (code === 503) return dl.unavailable;
    if (code === 401) return t.common.httpError.unauthorized;
    if (code === 429) return t.common.httpError.rateLimited;
    if (code >= 400 && code < 500) return t.common.httpError.generic;
    // Connection drop, other 5xx or an unreadable reply: it may still be recorded, so check instead of guessing.
    const check = await status.refetch();
    return check.data?.requested_at ? check.data : dl.uncertain;
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (pending) return;
    setError('');
    if (!confirmWordMatches(word, dl.word)) {
      setWordErr(dl.confirmError.replace('{word}', dl.word));
      focusFirstField(['del-confirm']);
      return;
    }
    setPending(true);
    const result = await send();
    setPending(false);
    if (typeof result === 'string') { setError(result); return; }
    qc.setQueryData(KEY, result);
    setOpen(false);
    setWord('');
    toast.success(d.done);
  }

  const req = status.data;
  const notOwner = status.error instanceof ApiError && status.error.status === 403;

  return (
    <Card className="shadow-none" data-testid="account-deletion">
      <CardContent className="p-5 xl:p-6">
        <SectionHead icon={AlertTriangle} title={d.title} sub={d.desc} className="mb-3" />
        {status.isPending ? (
          <p role="status" className="text-[13px] text-muted-foreground">{d.loading}</p>
        ) : req?.requested_at ? (
          <div className="space-y-1" data-testid="account-deletion-status">
            <p ref={statusRef} tabIndex={-1} role="status" className="text-[13px] font-medium">
              {d.status.replace('{date}', fmt.date(req.requested_at)).replace('{deadline}', fmt.date(req.deadline_at))}
            </p>
            <p className="text-[13px] leading-5 text-muted-foreground">{mail(d.cancelHint)}</p>
          </div>
        ) : status.isError ? (
          <div className="space-y-2">
            <p role="alert" className="text-[13px] text-destructive">{notOwner ? d.notOwner : d.loadError}</p>
            {notOwner ? null : (
              <>
                <Button variant="outline" className="min-h-11 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2" disabled={status.isFetching} onClick={() => void status.refetch()}>
                  {t.common.actions.retry}
                </Button>
                <p className="text-[13px] leading-5 text-muted-foreground">{mail(d.alt)}</p>
              </>
            )}
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
            <Button
              variant="outline"
              className="min-h-10 border-destructive/40 text-destructive hover:bg-destructive/5 hover:text-destructive"
              onClick={() => toggle(true)}
              data-testid="account-deletion-open"
            >
              {d.request}
            </Button>
            <p className="text-xs text-muted-foreground">{mail(d.alt)}</p>
          </div>
        )}
      </CardContent>

      <Dialog open={open} onOpenChange={(next) => { if (!next) toggle(false); }}>
        <DialogContent
          className="sm:max-w-[520px]"
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            statusRef.current?.focus();
          }}
        >
          <DialogHeader>
            <DialogTitle>{dl.title}</DialogTitle>
            <DialogDescription className="sr-only">{dl.desc}</DialogDescription>
          </DialogHeader>
        <div className="space-y-3">
          <p className="text-sm text-[hsl(var(--muted-foreground))]">{dl.desc}</p>
          <ul className="list-disc space-y-2 pl-5 text-sm leading-relaxed">
            <li>{dl.deleted}</li>
            <li>
              {keptPre}
              <Link href={PRIVACY_GUIDE} target="_blank" rel="noopener noreferrer" className="font-medium text-primary underline underline-offset-2">
                {dl.keptLink}<span className="sr-only"> {dl.newTab}</span>
              </Link>
              {keptPost}
            </li>
            <li>{dl.agent}</li>
            <li>{mail(dl.cancel)}</li>
          </ul>
          <form noValidate onSubmit={submit} className="min-w-0 space-y-3" data-testid="account-deletion-form">
            <div className="space-y-1.5">
              <label htmlFor="del-confirm" className="block text-sm font-medium">{labelPre}<strong className="font-semibold">{dl.word}</strong>{labelPost}</label>
              <Input
                id="del-confirm"
                className="h-11"
                value={word}
                autoComplete="off"
                autoCapitalize="characters"
                spellCheck={false}
                disabled={pending}
                aria-invalid={!!wordErr}
                aria-describedby={wordErr ? 'del-confirm-err' : undefined}
                onChange={(e) => { setWord(e.target.value); if (wordErr) setWordErr(''); }}
              />
              {wordErr ? <FieldError id="del-confirm-err">{wordErr}</FieldError> : null}
            </div>
            {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
            <div className="flex flex-wrap justify-end gap-2">
              <Button className="min-h-11" disabled={pending} onClick={() => toggle(false)}>
                {t.common.actions.cancel}
              </Button>
              <Button type="submit" variant="destructive" className="min-h-11" loading={pending} data-testid="account-deletion-submit">
                {dl.submit}
              </Button>
            </div>
          </form>
        </div>
        </DialogContent>
      </Dialog>
    </Card>
  );
}

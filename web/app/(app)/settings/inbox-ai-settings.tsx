'use client';

import { useQuery } from '@tanstack/react-query';
import { MessageSquareText } from 'lucide-react';
import { toast } from 'sonner';
import { Card, CardContent } from '@/components/ui/card';
import { SectionHead } from '@/components/vn/section-head';
import { apiFetch } from '@/lib/api';
import { apiErrorMessage } from '@/lib/i18n/errors';
import { useT } from '@/lib/i18n/use-t';
import { useBusinessSettings, usePatchBusinessSettings } from '@/lib/queries';

/** inbox_reply_scope: a saved contact is a chat titled with a name, not a number; with 'unsaved'
 *  those chats are never opened, read or stored (src/inbox_wa.py admitted()). */
const REPLY_SCOPES = [
  {
    value: 'all',
    label: { id: 'Semua chat', en: 'All chats' },
    hint: {
      id: 'Termasuk kontak yang tersimpan di ponsel bisnis.',
      en: 'Includes contacts saved on the business phone.',
    },
  },
  {
    value: 'unsaved',
    label: { id: 'Hanya nomor baru', en: 'Unsaved numbers only' },
    hint: {
      id: 'Kontak tersimpan tidak dibaca atau dibalas AI; balas langsung dari WhatsApp.',
      en: 'Saved contacts are not read or answered; reply from WhatsApp.',
    },
  },
] as const;

/** AI Inbox access and reply scope. The open-source core has no consent gate. */
export function InboxAiSettings() {
  const { t, locale } = useT();
  const en = locale === 'en';
  const plan = useQuery({
    queryKey: ['inbox-access-status', 'owner'],
    retry: false,
    staleTime: 0,
    queryFn: async ({ signal }) => {
      const value = await apiFetch<unknown>('/api/inbox/status', { signal });
      if (!value || typeof value !== 'object') throw new Error('Invalid access status');
      const item = value as Record<string, unknown>;
      if (typeof item.entitled !== 'boolean') throw new Error('Invalid access status');
      return { entitled: item.entitled };
    },
  });
  const biz = useBusinessSettings();
  const scopePatch = usePatchBusinessSettings();
  // Saved value; while saving, the choice being saved. Only the toast reports the outcome.
  const scope = scopePatch.isPending ? scopePatch.variables?.inbox_reply_scope : biz.data?.inbox_reply_scope ?? 'all';
  function saveScope(value: 'all' | 'unsaved') {
    if (scopePatch.isPending || value === scope) return;
    scopePatch.mutate({ inbox_reply_scope: value }, {
      onSuccess: () => toast.success(en ? 'AI reply setting saved.' : 'Pengaturan balasan AI disimpan.'),
      onError: (error) => toast.error(apiErrorMessage(error, t.common.httpError)),
    });
  }

  return (
    <Card className="shadow-none" data-testid="inbox-ai-settings">
      <CardContent className="p-5 xl:p-6">
        <SectionHead
          icon={MessageSquareText}
          title="AI Inbox"
          className="mb-4"
        />

        {plan.data ? (
          <p className="mb-4 text-xs text-muted-foreground" data-testid="inbox-access-status">
            {plan.data.entitled
              ? (en ? 'AI Inbox is enabled.' : 'AI Inbox aktif.')
              : (en ? 'AI Inbox is not enabled for this install.' : 'AI Inbox belum diaktifkan untuk instalasi ini.')}
          </p>
        ) : null}

        {plan.data?.entitled && biz.data ? (
          <fieldset className="mb-4 min-w-0 space-y-2 border-b border-border pb-4" aria-describedby="inbox-scope-note" aria-busy={scopePatch.isPending} data-testid="inbox-reply-scope">
            <legend className="mb-2 text-sm font-medium">{en ? 'Chats the AI replies to' : 'Chat yang dibalas AI'}</legend>
            <div className="grid gap-2 sm:grid-cols-2">
              {REPLY_SCOPES.map((option) => (
                <label key={option.value} className={`flex min-h-11 cursor-pointer items-start gap-2.5 rounded-lg border px-3 py-2.5 text-sm ${scope === option.value ? 'border-primary bg-accent' : 'border-border bg-card'}`}>
                  <input type="radio" name="inbox-reply-scope" value={option.value} checked={scope === option.value}
                    onChange={() => saveScope(option.value)} className="mt-0.5 size-4 shrink-0 rounded-full accent-[hsl(var(--primary))] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
                    data-testid={`inbox-reply-scope-${option.value}`} />
                  <span className="min-w-0">
                    <span className="block text-[13px] font-medium">{option.label[locale]}</span>
                    <span className="mt-0.5 block text-xs text-muted-foreground">{option.hint[locale]}</span>
                  </span>
                </label>
              ))}
            </div>
            <p id="inbox-scope-note" className="text-xs text-muted-foreground">
              {en ? 'Groups, status and channels are never auto-replied. Saved immediately.' : 'Grup, status, dan kanal tidak pernah dibalas AI. Langsung tersimpan.'}
              {' '}<span role="status">{scopePatch.isPending ? (en ? 'Saving…' : 'Menyimpan…') : ''}</span>
            </p>
          </fieldset>
        ) : null}
      </CardContent>
    </Card>
  );
}

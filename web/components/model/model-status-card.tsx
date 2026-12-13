'use client';

import Link from 'next/link';
import { Bot } from 'lucide-react';
import { useT } from '@/lib/i18n/use-t';
import { modelSourceLabel, modelStateLabel, modelTone } from '@/lib/model/labels';
import { useModelStatus } from '@/lib/model/use-model-status';

/**
 * One compact owner-facing AI model status card on the Dashboard. It reads the
 * same effective resolver as the form and links to the persistent Settings
 * section; it never writes configuration.
 */
export function ModelStatusCard() {
  const { t } = useT();
  const v3 = t.dashboard.v3;
  const copy = t.onboarding.start;
  const query = useModelStatus();
  const status = query.data ?? null;
  const verified = status?.state === 'verified';
  const tone = modelTone(status?.state);
  const pillTone = tone === 'success' ? 'success' : tone === 'danger' ? 'danger' : tone === 'warning' ? 'warning' : 'neutral';

  return (
    <section className="panel" data-testid="dash-model">
      <div className="panel-head">
        <div className="panel-head__text">
          <h2 className="panel-title flex items-center gap-2">
            <Bot size={16} aria-hidden />
            {v3.modelTitle}
          </h2>
          <p className="panel-sub">{v3.modelSub}</p>
        </div>
        <Link href="/settings#set-model" className="btn btn--quiet btn--sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:translate-y-px">{v3.modelManage}</Link>
      </div>
      <div className="panel-body">
        {query.isPending ? (
          <p role="status" className="panel-pad text-sm text-muted-foreground">{v3.modelLoading}</p>
        ) : query.isError || !status ? (
          <div className="panel-pad flex flex-wrap items-center gap-3">
            <p role="alert" className="text-sm">{v3.modelError}</p>
            <button type="button" className="btn btn--sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:translate-y-px" onClick={() => void query.refetch()}>
              {t.common.actions.retry}
            </button>
          </div>
        ) : (
          <div className="panel-pad space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="min-w-0 break-words font-mono text-sm tabular-nums">
                {status.model || copy.modelNotSet}
              </span>
              <span className="pill" data-tone={pillTone}>
                {modelStateLabel(status.state, copy)}
              </span>
            </div>
            <p className="text-xs leading-relaxed text-muted-foreground">
              {copy.modelSourceLabel}: {modelSourceLabel(status.source, copy)}
              {status.provider_label && status.source !== 'bundled' ? ` · ${status.provider_label}` : ''}
            </p>
            {!verified ? (
              <p className="text-xs leading-relaxed text-muted-foreground">
                {status.state === 'not_configured' ? v3.modelNotConfigured : copy.modelSkipNote}
              </p>
            ) : null}
            {!verified ? (
              <Link href="/settings#set-model" className="btn btn--sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:translate-y-px">{v3.modelSetUp}</Link>
            ) : null}
          </div>
        )}
      </div>
    </section>
  );
}

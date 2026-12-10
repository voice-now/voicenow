'use client';

import { useT } from '@/lib/i18n/use-t';

/** The one publish path for the page: flush local edits, then publish. */
export function ConfigActions({
  dirty,
  hasPending,
  publishing,
  instructionsLoading,
  onInstructions,
  onDiscard,
  onPublish,
}: {
  dirty: boolean;
  hasPending: boolean;
  publishing: boolean;
  instructionsLoading: boolean;
  onInstructions: () => void;
  onDiscard: () => void;
  onPublish: () => void;
}) {
  const { t } = useT();
  const c = t.agentConfig;

  return (
    <div className="sticky bottom-0 z-10 mt-1 rounded-[var(--radius-md)] border border-[hsl(var(--border))] bg-[hsl(var(--surface)/0.96)] px-4 py-2.5 backdrop-blur">
      <div className="flex flex-wrap items-center justify-end gap-2 sm:pr-14">
        {dirty ? <p className="mr-auto text-xs text-muted-foreground">{c.header.dirty}</p> : null}
        <button
          type="button"
          className="btn btn--sm"
          onClick={onInstructions}
          disabled={instructionsLoading}
          data-testid="see-instructions-btn"
        >
          {instructionsLoading ? t.common.state.loading : c.footer.seeInstructions}
        </button>
        {hasPending ? (
          <button type="button" data-testid="discard-btn" className="btn btn--quiet btn--sm" onClick={onDiscard}>
            {c.header.discard}
          </button>
        ) : null}
        <button
          type="button"
          className="btn btn--primary btn--sm"
          onClick={onPublish}
          disabled={publishing}
          data-testid="publish-btn"
        >
          {publishing ? c.header.publishing : c.header.publish}
        </button>
      </div>
    </div>
  );
}

'use client';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { TriangleAlert } from 'lucide-react';

import type { ServerError } from '@/lib/flow/graph-types';
import { useT } from '@/lib/i18n/use-t';

import type { MappedErrors } from './model';

/**
 * The count and the jump list. The same messages also sit under the field that
 * owns them; this banner is how a tenant sees, at a glance, that saving was
 * attempted and the server refused the document.
 */
export function ValidationBanner({
  errors,
  mapped,
  onSelect,
}: {
  errors: ServerError[];
  mapped: MappedErrors | null;
  onSelect: (id: string) => void;
}) {
  const { t } = useT();
  const g = t.graphEditor.validation;
  if (errors.length === 0) {
    return (
      <p className="text-xs text-muted-foreground" data-testid="graph-validation-clean">
        {g.none}
      </p>
    );
  }
  const perNode = Object.entries(mapped?.byNode ?? {});
  return (
    <Alert variant="destructive" data-testid="graph-validation-banner">
      <TriangleAlert className="h-4 w-4" aria-hidden />
      <AlertTitle>{g.count.replace('{n}', String(errors.length))}</AlertTitle>
      <AlertDescription>
        <p className="text-xs">{g.saveHint}</p>
        {perNode.length ? (
          <ul className="mt-1 space-y-0.5">
            {perNode.map(([id, items]) => (
              <li key={id}>
                <button
                  type="button"
                  className="text-left underline underline-offset-2 hover:no-underline"
                  onClick={() => onSelect(id)}
                >
                  {id} · {g.count.replace('{n}', String(items.length))}
                </button>
              </li>
            ))}
          </ul>
        ) : null}
        {(mapped?.graph ?? []).map((error, index) => (
          <p key={index} className="mt-1 text-xs">
            {error.path ? `${error.path}: ` : ''}
            {error.message}
          </p>
        ))}
      </AlertDescription>
    </Alert>
  );
}

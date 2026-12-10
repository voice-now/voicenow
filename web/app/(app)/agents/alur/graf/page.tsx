'use client';

import { RefreshCw } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';

import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Skeleton } from '@/components/ui/skeleton';
import { GraphEditorShell } from '@/components/flow/graph-editor/GraphEditorShell';
import { fetchFlowGraph } from '@/lib/flow/graph-api';
import type { GraphView } from '@/lib/flow/graph-types';
import { apiErrorMessage } from '@/lib/i18n/errors';
import { useT } from '@/lib/i18n/use-t';

/**
 * Alur agen — graph editor (`/agents/alur/graf`).
 *
 * The step-list editor at `/agents/alur` is untouched; this route is the form
 * view of the version-2 graph the engine now runs by default. It reads with
 * `?format=graph`, so a tenant that has not been migrated sees the converter's
 * dry-run and can apply it deliberately, and it writes only the document the
 * engine reads (`agent_config.flow_graph`).
 */
export default function GraphEditorPage() {
  const { t } = useT();
  const g = t.graphEditor;
  const [view, setView] = useState<GraphView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setView(await fetchFlowGraph());
    } catch (reason) {
      setError(apiErrorMessage(reason, t.common.httpError));
    } finally {
      setLoading(false);
    }
  }, [t.common.httpError]);

  useEffect(() => {
    void load();
  }, [load]);

  if (loading) {
    return (
      <div className="flex flex-col gap-3" aria-busy="true">
        <Skeleton className="h-10 w-64" />
        <Skeleton className="h-20 w-full" />
        <Skeleton className="h-72 w-full" />
      </div>
    );
  }

  if (error) {
    return (
      <Card>
        <CardContent className="flex flex-col items-start gap-3 p-6">
          <p className="text-sm text-muted-foreground">{error}</p>
          <Button type="button" variant="outline" onClick={() => void load()}>
            <RefreshCw className="mr-2 h-4 w-4" aria-hidden />
            {g.reload}
          </Button>
        </CardContent>
      </Card>
    );
  }

  if (!view) return null;
  return <GraphEditorShell initial={view} />;
}

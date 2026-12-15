'use client';

import { useState } from 'react';
import { Plus } from 'lucide-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';

import { ToolEditor } from '@/components/agents/tools/ToolEditor';
import { ToolsTable } from '@/components/agents/tools/ToolsTable';
import { Pane, PaneBody } from '@/components/layout/prototype-workspace';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import {
  createAgentTool,
  deleteAgentTool,
  fetchAgentTools,
  toolErrorField,
  updateAgentTool,
  type AgentTool,
  type AgentToolDraft,
} from '@/lib/agent-tools-api';
import { useT } from '@/lib/i18n/use-t';

const QUERY_KEY = ['agent-tools'] as const;

/**
 * Tools (Run 4b): the tenant's HTTP tools list and editor side by side, full
 * width. Every write is the server's answer; the page never decides a tool is
 * valid. The old MCP and system placeholder tabs are gone because this build
 * only serves HTTP tools here.
 */
export default function AgentToolsPage() {
  const { t } = useT();
  const c = t.tools;
  const queryClient = useQueryClient();
  const list = useQuery({ queryKey: QUERY_KEY, queryFn: fetchAgentTools });
  const tools = list.data?.tools ?? [];
  const activeCount = tools.filter((tool) => tool.enabled).length;
  const activeLabel = (activeCount === 1 ? c.activeCountOne : c.activeCount).replace('{n}', String(activeCount));

  const [creating, setCreating] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [serverError, setServerError] = useState<{ field: string; status: number } | null>(null);

  const editing = editingId ? (tools.find((tool) => tool.id === editingId) ?? null) : null;
  const panelOpen = creating || editing !== null;

  function closePanel() {
    setCreating(false);
    setEditingId(null);
    setServerError(null);
  }

  function startCreate() {
    setServerError(null);
    setEditingId(null);
    setCreating(true);
  }

  function startEdit(tool: AgentTool) {
    setServerError(null);
    setCreating(false);
    setEditingId(tool.id);
  }

  const invalidate = () => queryClient.invalidateQueries({ queryKey: QUERY_KEY });

  const saveMutation = useMutation({
    mutationFn: (input: { tool: AgentTool | null; draft: AgentToolDraft }) =>
      input.tool ? updateAgentTool(input.tool.id, input.draft) : createAgentTool(input.draft),
    onSuccess: async (_saved, input) => {
      await invalidate();
      closePanel();
      toast.success(input.tool ? c.toast.saved : c.toast.created);
    },
    onError: (error) => setServerError(toolErrorField(error) ?? { field: '', status: 0 }),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => deleteAgentTool(id),
    onSuccess: async () => {
      await invalidate();
      closePanel();
      toast.success(c.toast.deleted);
    },
    onError: (error) => {
      setServerError(toolErrorField(error) ?? { field: '', status: 0 });
      toast.error(c.errors.remove);
    },
  });

  function requestDelete() {
    if (!editing) return;
    if (typeof window !== 'undefined' && !window.confirm(c.editor.deleteConfirm)) return;
    deleteMutation.mutate(editing.id);
  }

  return (
    <div
      className="flex min-h-0 flex-1 flex-col gap-3 xl:h-[calc(100dvh-76px)] xl:overflow-hidden"
      data-testid="tools-workspace"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-baseline gap-3">
          <h1 className="text-base font-semibold">{c.title}</h1>
          <p className="text-sm text-muted-foreground tabular-nums" data-testid="tools-active-count">
            {activeLabel}
          </p>
        </div>
        {tools.length > 0 ? (
          <Button
            size="sm"
            onClick={startCreate}
            data-testid="add-tool"
            className="shadow-none focus-visible:ring-2 active:translate-y-px disabled:cursor-not-allowed disabled:opacity-60"
          >
            <Plus className="h-3.5 w-3.5" aria-hidden />
            {c.addTool}
          </Button>
        ) : null}
      </div>

      <div className={panelOpen ? 'grid min-h-0 gap-4 xl:grid-cols-[minmax(0,1fr)_380px] flex-1' : 'grid min-h-0 gap-4 flex-1'}>
        <Pane label={c.title} testId="tools-list" className="min-h-0">
          <PaneBody>
            {list.isLoading ? (
              <div className="space-y-2 p-4">
                <p className="sr-only" role="status">
                  {c.state.loading}
                </p>
                <Skeleton className="h-9 w-full" />
                <Skeleton className="h-9 w-full" />
                <Skeleton className="h-9 w-full" />
              </div>
            ) : list.isError ? (
              <div className="space-y-3 p-4">
                <p className="text-sm text-muted-foreground">{c.state.loadFailed}</p>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => void list.refetch()}
                  className="focus-visible:ring-2 active:translate-y-px disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {c.state.retry}
                </Button>
              </div>
            ) : tools.length === 0 ? (
              <div className="flex flex-col items-start gap-3 p-6">
                <p className="text-sm text-muted-foreground">{c.empty.title}</p>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={startCreate}
                  className="focus-visible:ring-2 active:translate-y-px disabled:cursor-not-allowed disabled:opacity-60"
                >
                  <Plus className="h-3.5 w-3.5" aria-hidden />
                  {c.addTool}
                </Button>
              </div>
            ) : (
              <ToolsTable tools={tools} onOpen={startEdit} />
            )}
          </PaneBody>
        </Pane>

        {panelOpen ? (
          <ToolEditor
            key={editing?.id ?? 'new'}
            tool={editing}
            saving={saveMutation.isPending}
            deleting={deleteMutation.isPending}
            serverError={serverError}
            onSave={(draft) => {
              setServerError(null);
              saveMutation.mutate({ tool: editing, draft });
            }}
            onDelete={requestDelete}
            onClose={closePanel}
          />
        ) : null}
      </div>
    </div>
  );
}

'use client';

import { useState } from 'react';
import { Plus } from 'lucide-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';

import { ToolEditor } from '@/components/agents/tools/ToolEditor';
import { ToolKindNotBuilt } from '@/components/agents/tools/ToolKindNotBuilt';
import { ToolsTable } from '@/components/agents/tools/ToolsTable';
import { Pane, PaneBody, PaneHeader } from '@/components/layout/prototype-workspace';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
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
const TAB_CLASS =
  'rounded-none border-b-2 border-transparent px-0 pb-2 pt-1 text-sm font-medium text-muted-foreground data-[state=active]:border-[hsl(var(--foreground))] data-[state=active]:bg-transparent data-[state=active]:text-[hsl(var(--foreground))] data-[state=active]:shadow-none';

/**
 * Tools (Run 4b). Three tabs, one built: the tenant's HTTP tools. The list and
 * the editor sit side by side like the graph editor's list and inspector, and
 * every write is the server's answer — the page never decides a tool is valid.
 */
export default function AgentToolsPage() {
  const { t } = useT();
  const c = t.tools;
  const queryClient = useQueryClient();
  const list = useQuery({ queryKey: QUERY_KEY, queryFn: fetchAgentTools });
  const tools = list.data?.tools ?? [];
  const activeCount = tools.filter((tool) => tool.enabled).length;
  const activeLabel = (activeCount === 1 ? c.activeCountOne : c.activeCount).replace('{n}', String(activeCount));

  const [tab, setTab] = useState<'tools' | 'mcp' | 'system'>('tools');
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
    setTab('tools');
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
    <Tabs
      value={tab}
      onValueChange={(value) => setTab(value as typeof tab)}
      className="flex min-h-0 flex-col gap-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-baseline gap-3">
          <h1 className="text-base font-semibold">{c.title}</h1>
          {tab === 'tools' ? (
            <p className="text-sm text-muted-foreground" data-testid="tools-active-count">
              {activeLabel}
            </p>
          ) : null}
        </div>
        {tab === 'tools' ? (
          <Button size="sm" onClick={startCreate} data-testid="add-tool">
            <Plus className="h-3.5 w-3.5" aria-hidden />
            {c.addTool}
          </Button>
        ) : null}
      </div>

      <TabsList
        aria-label={c.tabs.label}
        className="h-auto w-full justify-start gap-5 rounded-none border-b border-[hsl(var(--border))] bg-transparent px-1 pb-0 pt-1"
      >
        <TabsTrigger value="tools" className={TAB_CLASS}>
          {c.tabs.tools}
        </TabsTrigger>
        <TabsTrigger value="mcp" className={TAB_CLASS}>
          {c.tabs.mcp}
        </TabsTrigger>
        <TabsTrigger value="system" className={TAB_CLASS}>
          {c.tabs.system}
        </TabsTrigger>
      </TabsList>

      <TabsContent value="tools" className="mt-0">
        <div className={panelOpen ? 'grid min-h-0 gap-4 xl:grid-cols-[minmax(0,1fr)_380px]' : ''}>
          <Pane label={c.title} testId="tools-list" className="min-h-0">
            <PaneHeader title={c.title} />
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
                  <Button size="sm" variant="outline" onClick={() => void list.refetch()}>
                    {c.state.retry}
                  </Button>
                </div>
              ) : tools.length === 0 ? (
                <div className="flex flex-col items-start gap-3 p-6">
                  <p className="text-sm text-muted-foreground">{c.empty.title}</p>
                  <Button size="sm" variant="outline" onClick={startCreate}>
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
      </TabsContent>

      <TabsContent value="mcp" className="mt-0">
        <ToolKindNotBuilt
          title={c.notBuilt.mcpTitle}
          body={c.notBuilt.mcpBody}
          href="/settings"
          linkLabel={c.notBuilt.mcpLink}
        />
      </TabsContent>

      <TabsContent value="system" className="mt-0">
        <ToolKindNotBuilt
          title={c.notBuilt.systemTitle}
          body={c.notBuilt.systemBody}
          href="/agents/alur"
          linkLabel={c.notBuilt.systemLink}
        />
      </TabsContent>
    </Tabs>
  );
}

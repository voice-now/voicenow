'use client';

import { Badge } from '@/components/ui/badge';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import type { AgentTool } from '@/lib/agent-tools-api';
import { useFmt } from '@/lib/i18n/use-fmt';
import { useT } from '@/lib/i18n/use-t';
import { cn } from '@/lib/utils';

/**
 * One row per tool. The whole row is the control that opens the editor, so it
 * is reachable by keyboard and announces which tool it opens; the disabled
 * state stays visible instead of hiding a stored tool.
 */
export function ToolsTable({ tools, onOpen }: { tools: AgentTool[]; onOpen: (tool: AgentTool) => void }) {
  const { t } = useT();
  const c = t.tools;
  const fmt = useFmt();

  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>{c.table.name}</TableHead>
          <TableHead>{c.table.type}</TableHead>
          <TableHead>{c.table.creator}</TableHead>
          <TableHead className="text-right">{c.table.updated}</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {tools.map((tool) => (
          <TableRow
            key={tool.id}
            role="button"
            tabIndex={0}
            aria-label={c.table.open.replace('{name}', tool.name)}
            data-testid={`tool-row-${tool.name}`}
            className={cn(
              'cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))]',
              !tool.enabled && 'opacity-60',
            )}
            onClick={() => onOpen(tool)}
            onKeyDown={(event) => {
              if (event.key !== 'Enter' && event.key !== ' ') return;
              event.preventDefault();
              onOpen(tool);
            }}
          >
            <TableCell className="max-w-[28rem]">
              <span className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{tool.name}</span>
                {!tool.enabled ? <Badge variant="secondary">{c.status.disabled}</Badge> : null}
              </span>
              <span className="block truncate text-xs text-muted-foreground">{tool.description}</span>
            </TableCell>
            <TableCell>
              <Badge variant="outline" className="font-mono text-[11px]">
                {tool.method}
              </Badge>
            </TableCell>
            <TableCell className="text-muted-foreground">{c.table.creatorYou}</TableCell>
            <TableCell className="text-right text-muted-foreground">{fmt.date(tool.updated_at)}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

'use client';

import { useRef, useState } from 'react';
import { Trash2, X } from 'lucide-react';

import { Pane, PaneBody, PaneHeader } from '@/components/layout/prototype-workspace';
import { Button } from '@/components/ui/button';
import { FieldError, focusFirstField } from '@/components/ui/field-error';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import { Textarea } from '@/components/ui/textarea';
import { ToolHeadersField, type HeaderRow } from '@/components/agents/tools/ToolHeadersField';
import {
  TOOL_DESCRIPTION_MAX,
  TOOL_NAME_RE,
  type AgentTool,
  type AgentToolDraft,
  type ToolMethod,
} from '@/lib/agent-tools-api';
import { useT } from '@/lib/i18n/use-t';

const FIELD_CLS =
  'flex h-9 w-full items-center rounded-[var(--radius-sm)] border border-[hsl(var(--border))] bg-[hsl(var(--surface))] px-3 text-[13px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))]';
const URL_RE = /^https?:\/\/[^\s]+$/i;

type FieldErrors = Partial<Record<'name' | 'description' | 'url' | 'headerName' | 'headerDuplicate', string>>;

/**
 * The tool form, in the same right-hand pane the graph editor uses for its
 * inspector. Every refusal is placed on the field it belongs to; the server is
 * still the authority, so its `{field, message}` answer lands at the top of the
 * form when the client-side pass did not catch it.
 */
export function ToolEditor({
  tool,
  saving,
  deleting,
  serverError,
  onSave,
  onDelete,
  onClose,
}: {
  tool: AgentTool | null;
  saving: boolean;
  deleting: boolean;
  serverError: { field: string; status: number } | null;
  onSave: (draft: AgentToolDraft) => void;
  onDelete: () => void;
  onClose: () => void;
}) {
  const { t } = useT();
  const c = t.tools;
  const e = c.editor;

  const [name, setName] = useState(tool?.name ?? '');
  const [description, setDescription] = useState(tool?.description ?? '');
  const [method, setMethod] = useState<ToolMethod>(tool?.method ?? 'GET');
  const [url, setUrl] = useState(tool?.url ?? '');
  const [enabled, setEnabled] = useState(tool?.enabled ?? true);
  const [headers, setHeaders] = useState<HeaderRow[]>(() =>
    Object.entries(tool?.headers ?? {}).map(([key, value], row) => ({ row, key, value })),
  );
  const [errors, setErrors] = useState<FieldErrors>({});

  const serverMessage =
    serverError === null
      ? ''
      : serverError.status === 409
        ? c.errors.duplicate
        : serverError.field === 'name'
          ? c.errors.name
          : serverError.field === 'description'
          ? c.errors.description
          : serverError.field === 'url'
            ? c.errors.url
            : serverError.field === 'headers'
              ? c.errors.headers
              : c.errors.save;

  function validate(): FieldErrors {
    const next: FieldErrors = {};
    if (!TOOL_NAME_RE.test(name)) next.name = c.errors.name;
    const trimmed = description.trim();
    if (trimmed.length === 0 || description.length > TOOL_DESCRIPTION_MAX) next.description = c.errors.description;
    if (!URL_RE.test(url)) next.url = c.errors.url;

    const filled = headers.filter((header) => header.key.trim() || header.value);
    if (filled.some((header) => !header.key.trim())) next.headerName = c.errors.headerName;
    const keys = filled.map((header) => header.key.trim());
    if (new Set(keys).size !== keys.length) next.headerDuplicate = c.errors.headerDuplicate;
    return next;
  }

  function submit() {
    const next = validate();
    setErrors(next);
    if (Object.keys(next).length > 0) {
      focusFirstField(
        Object.keys(next).map((field) =>
          field === 'headerName' || field === 'headerDuplicate' ? 'tool-headers' : `tool-${field}`,
        ),
      );
      return;
    }
    const collected: Record<string, string> = {};
    for (const header of headers) {
      if (header.key.trim()) collected[header.key.trim()] = header.value;
    }
    onSave({ name, description, method, url, headers: collected, enabled });
  }

  return (
    <Pane label={e.editTitle} testId="tool-editor" className="min-h-0">
      <PaneHeader
        title={tool ? e.editTitle : e.createTitle}
        actions={
          <Button type="button" variant="ghost" size="icon" aria-label={e.close} onClick={onClose}>
            <X className="h-4 w-4" aria-hidden />
          </Button>
        }
      />
      <PaneBody>
        <form
          id="tool-form"
          className="space-y-4 p-4"
          onSubmit={(event) => {
            event.preventDefault();
            submit();
          }}
        >
          {serverMessage ? (
            <p role="alert" className="rounded-[var(--radius-sm)] border border-[hsl(var(--danger)/0.3)] bg-[hsl(var(--danger-soft))] px-3 py-2 text-[13px] text-[hsl(var(--danger))]">
              {serverMessage}
            </p>
          ) : null}

          <div>
            <Label htmlFor="tool-name">{e.name}</Label>
            <Input
              id="tool-name"
              value={name}
              maxLength={41}
              autoComplete="off"
              spellCheck={false}
              aria-invalid={Boolean(errors.name)}
              aria-describedby={errors.name ? 'tool-name-error' : 'tool-name-hint'}
              onChange={(event) => {
                setName(event.target.value);
                setErrors((current) => ({ ...current, name: undefined }));
              }}
            />
            {errors.name ? (
              <FieldError id="tool-name-error">{errors.name}</FieldError>
            ) : (
              <p id="tool-name-hint" className="mt-1 text-xs text-muted-foreground">{e.nameHint}</p>
            )}
          </div>

          <div>
            <Label htmlFor="tool-description">{e.description}</Label>
            <Textarea
              id="tool-description"
              rows={3}
              value={description}
              maxLength={TOOL_DESCRIPTION_MAX}
              aria-invalid={Boolean(errors.description)}
              aria-describedby={errors.description ? 'tool-description-error' : 'tool-description-hint'}
              onChange={(event) => {
                setDescription(event.target.value);
                setErrors((current) => ({ ...current, description: undefined }));
              }}
            />
            <div className="mt-1 flex items-start justify-between gap-2">
              {errors.description ? (
                <FieldError id="tool-description-error">{errors.description}</FieldError>
              ) : (
                <p id="tool-description-hint" className="text-xs text-muted-foreground">{e.descriptionHint}</p>
              )}
              <span className="shrink-0 text-xs tabular-nums text-muted-foreground">
                {e.counter.replace('{n}', String(description.length))}
              </span>
            </div>
          </div>

          <div className="grid grid-cols-[96px_minmax(0,1fr)] gap-3">
            <div>
              <Label htmlFor="tool-method">{e.method}</Label>
              <select
                id="tool-method"
                className={FIELD_CLS}
                value={method}
                onChange={(event) => setMethod(event.target.value as ToolMethod)}
              >
                <option value="GET">GET</option>
                <option value="POST">POST</option>
              </select>
            </div>
            <div>
              <Label htmlFor="tool-url">{e.url}</Label>
              <Input
                id="tool-url"
                value={url}
                inputMode="url"
                autoComplete="off"
                spellCheck={false}
                aria-invalid={Boolean(errors.url)}
                aria-describedby={errors.url ? 'tool-url-error' : 'tool-url-hint'}
                onChange={(event) => {
                  setUrl(event.target.value);
                  setErrors((current) => ({ ...current, url: undefined }));
                }}
              />
            </div>
          </div>
          {errors.url ? (
            <FieldError id="tool-url-error">{errors.url}</FieldError>
          ) : (
            <p id="tool-url-hint" className="text-xs text-muted-foreground">{e.urlHint}</p>
          )}

          <ToolHeadersField
            headers={headers}
            onChange={setHeaders}
            error={errors.headerName ?? errors.headerDuplicate ?? ''}
          />

          <div className="flex items-center justify-between gap-3 border-t border-[hsl(var(--hairline))] pt-3">
            <div>
              <p className="text-[13px] font-medium">{e.enabled}</p>
              <p className="text-xs text-muted-foreground">{e.enabledHint}</p>
            </div>
            <Switch checked={enabled} aria-label={e.enabled} onCheckedChange={setEnabled} />
          </div>
        </form>
      </PaneBody>
      <footer className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-t border-[hsl(var(--border))] px-4 py-3">
        {tool ? (
          <Button type="button" variant="ghost" size="sm" className="text-destructive" loading={deleting} onClick={onDelete}>
            <Trash2 className="h-3.5 w-3.5" aria-hidden />
            {deleting ? e.deleting : e.delete}
          </Button>
        ) : (
          <span />
        )}
        <div className="flex items-center gap-2">
          <Button type="button" variant="outline" size="sm" onClick={onClose}>
            {e.cancel}
          </Button>
          <Button type="submit" form="tool-form" size="sm" loading={saving}>
            {saving ? e.saving : e.save}
          </Button>
        </div>
      </footer>
    </Pane>
  );
}

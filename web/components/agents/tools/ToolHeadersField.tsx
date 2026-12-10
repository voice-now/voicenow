'use client';

import { useRef } from 'react';
import { Plus, Trash2 } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { FieldError } from '@/components/ui/field-error';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { useT } from '@/lib/i18n/use-t';

export type HeaderRow = { row: number; key: string; value: string };

/**
 * Header rows for the tool editor. Values are typed into password inputs so a
 * saved credential is carried by the browser but never shown as plain text.
 * The parent form validates the rows with the same rules the server enforces.
 */
export function ToolHeadersField({
  headers,
  onChange,
  error,
}: {
  headers: HeaderRow[];
  onChange: (rows: HeaderRow[]) => void;
  error: string;
}) {
  const { t } = useT();
  const e = t.tools.editor;
  const nextRow = useRef(headers.reduce((max, header) => Math.max(max, header.row + 1), 0));

  function patch(row: number, change: Partial<HeaderRow>) {
    onChange(headers.map((header) => (header.row === row ? { ...header, ...change } : header)));
  }

  return (
    <div>
      <div className="flex items-center justify-between gap-2">
        <Label>{e.headers}</Label>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={() => onChange([...headers, { row: nextRow.current++, key: '', value: '' }])}
        >
          <Plus className="h-3.5 w-3.5" aria-hidden />
          {e.addHeader}
        </Button>
      </div>
      <div id="tool-headers" className="space-y-2">
        {headers.length === 0 ? <p className="text-xs text-muted-foreground">{e.headersHint}</p> : null}
        {headers.map((header) => (
          <div key={header.row} className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)_32px] items-center gap-2">
            <Input
              value={header.key}
              placeholder={e.headerName}
              aria-label={e.headerName}
              autoComplete="off"
              spellCheck={false}
              onChange={(event) => patch(header.row, { key: event.target.value })}
            />
            <Input
              type="password"
              value={header.value}
              placeholder={e.headerValue}
              aria-label={e.headerValue}
              autoComplete="off"
              spellCheck={false}
              onChange={(event) => patch(header.row, { value: event.target.value })}
            />
            <Button
              type="button"
              variant="ghost"
              size="icon"
              aria-label={e.removeHeader.replace('{name}', header.key || e.headerName)}
              onClick={() => onChange(headers.filter((row) => row.row !== header.row))}
            >
              <Trash2 className="h-3.5 w-3.5" aria-hidden />
            </Button>
          </div>
        ))}
      </div>
      {error ? <FieldError id="tool-header-error">{error}</FieldError> : null}
    </div>
  );
}

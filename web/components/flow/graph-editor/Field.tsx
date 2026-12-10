'use client';

import type { ReactNode } from 'react';

import { FieldError } from '@/components/ui/field-error';
import { Label } from '@/components/ui/label';

/**
 * One labelled form row: label, control, optional hint, and the server's
 * messages for exactly this field. The graph editor never invents its own
 * validation copy, so every error under a field comes from the validator.
 */
export function Field({
  id,
  label,
  hint,
  errors = [],
  children,
  className = '',
}: {
  id: string;
  label: string;
  hint?: string;
  errors?: string[];
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={`space-y-1.5 ${className}`}>
      <Label htmlFor={id}>{label}</Label>
      {children}
      {hint ? <p className="text-xs leading-relaxed text-muted-foreground">{hint}</p> : null}
      {errors.map((message, index) => (
        <FieldError key={`${id}-${index}`} id={`${id}-error-${index}`}>
          {message}
        </FieldError>
      ))}
    </div>
  );
}

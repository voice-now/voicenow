'use client';

import { useRef } from 'react';

import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import { useT } from '@/lib/i18n/use-t';

/**
 * The left column: the two texts the agent actually speaks from. The greeting
 * keeps the one placeholder the prompt renderer replaces (`{agent_name}`), and
 * the chip inserts it where the caret is instead of rewriting the sentence.
 */
export function ConfigPromptColumn({
  persona,
  greeting,
  onPersona,
  onGreeting,
}: {
  persona: string;
  greeting: string;
  onPersona: (value: string) => void;
  onGreeting: (value: string) => void;
}) {
  const { t } = useT();
  const c = t.agentConfig;
  const greetingRef = useRef<HTMLTextAreaElement>(null);

  function insertAgentName() {
    const token = '{agent_name}';
    const el = greetingRef.current;
    if (!el) {
      onGreeting(greeting + token);
      return;
    }
    const start = el.selectionStart ?? greeting.length;
    const end = el.selectionEnd ?? greeting.length;
    onGreeting(greeting.slice(0, start) + token + greeting.slice(end));
    requestAnimationFrame(() => {
      el.focus();
      el.setSelectionRange(start + token.length, start + token.length);
    });
  }

  return (
    <section className="panel flex min-w-0 flex-col" aria-label={c.prompt.systemPrompt} data-testid="config-prompt-column">
      <div className="panel-pad flex min-h-0 flex-1 flex-col gap-5">
        <div className="flex min-h-0 flex-1 flex-col">
          <Label htmlFor="persona" className="mb-1.5 block text-[13px] font-semibold">
            {c.prompt.systemPrompt}
          </Label>
          <Textarea
            id="persona"
            data-testid="persona-input"
            className="min-h-[240px] flex-1 resize-y"
            value={persona}
            maxLength={4000}
            aria-describedby="persona-hint"
            onChange={(event) => onPersona(event.target.value)}
          />
          <p id="persona-hint" className="mt-1 text-xs text-muted-foreground">
            {c.prompt.systemPromptHint}
          </p>
        </div>

        <div>
          <div className="flex items-center justify-between gap-2">
            <Label htmlFor="greeting" className="mb-1.5 block text-[13px] font-semibold">
              {c.prompt.firstMessage}
            </Label>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="font-mono text-[11px]"
              title={c.prompt.variableHint}
              aria-label={c.prompt.insertVariable}
              onClick={insertAgentName}
            >
              {'{agent_name}'}
            </Button>
          </div>
          <Textarea
            id="greeting"
            ref={greetingRef}
            data-testid="greeting-input"
            rows={3}
            value={greeting}
            maxLength={2000}
            aria-describedby="greeting-hint"
            onChange={(event) => onGreeting(event.target.value)}
          />
          <p id="greeting-hint" className="mt-1 text-xs text-muted-foreground">
            {c.prompt.firstMessageHint}
          </p>
        </div>
      </div>
    </section>
  );
}

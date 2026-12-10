'use client';

import { Badge } from '@/components/ui/badge';
import { Switch } from '@/components/ui/switch';
import type { VoiceItem } from '@/lib/queries';
import { useT } from '@/lib/i18n/use-t';
import { cn } from '@/lib/utils';

export type VoiceStyle = 'ramah' | 'profesional' | 'santai';
export type AgentLanguage = 'id' | 'en' | 'auto';
export type AddressRegister = 'kak' | 'netral' | 'profesional' | 'bapak_ibu';
export type CollectKey = 'name' | 'phone' | 'pax';

const VOICE_STYLES: VoiceStyle[] = ['ramah', 'profesional', 'santai'];
const LANGUAGES: AgentLanguage[] = ['id', 'en', 'auto'];
const REGISTERS: AddressRegister[] = ['kak', 'netral', 'profesional', 'bapak_ibu'];
const COLLECT_KEYS: CollectKey[] = ['name', 'phone', 'pax'];

const SELECT_CLS =
  'mt-2 flex h-9 w-full items-center rounded-[var(--radius-sm)] border border-[hsl(var(--border))] bg-[hsl(var(--surface))] px-2.5 text-[13px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))]';

/**
 * The right column: how the agent sounds and behaves, one fact per row. Each
 * control edits the same draft the left column does and is published by the
 * single button at the bottom, so nothing here writes on its own.
 */
export function ConfigSettingsColumn({
  previewName,
  previewGreeting,
  style,
  onStyle,
  voices,
  voiceId,
  onVoiceId,
  language,
  onLanguage,
  register,
  onRegister,
  model,
  collect,
  onCollect,
}: {
  previewName: string;
  previewGreeting: string;
  style: VoiceStyle;
  onStyle: (value: VoiceStyle) => void;
  voices: VoiceItem[];
  voiceId: string;
  onVoiceId: (value: string) => void;
  language: AgentLanguage;
  onLanguage: (value: AgentLanguage) => void;
  register: AddressRegister;
  onRegister: (value: AddressRegister) => void;
  model: string;
  collect: Record<CollectKey, boolean>;
  onCollect: (key: CollectKey, value: boolean) => void;
}) {
  const { t } = useT();
  const c = t.agentConfig;
  const voiceInCatalogue = voices.some((voice) => voice.id === voiceId);

  return (
    <aside className="panel min-w-0" aria-label={c.preview.title} data-testid="config-settings-column">
      <div className="panel-pad space-y-4">
        <div>
          <h2 className="panel-title">{c.preview.title}</h2>
          <div className="well mt-2 space-y-1">
            <p className="text-xs font-medium text-muted-foreground">{previewName || c.preview.noVoice}</p>
            <blockquote className="text-sm leading-relaxed text-foreground" data-testid="rail-live-preview">
              {previewGreeting}
            </blockquote>
          </div>
        </div>

        <div className="space-y-4 border-t border-[hsl(var(--hairline))] pt-3">
          <div>
            <p className="set-row__label">{c.voice.modeTitle}</p>
            <div
              role="group"
              aria-label={c.voice.modeTitle}
              className="mt-2 grid grid-cols-3 gap-1 rounded-[var(--radius-sm)] border border-[hsl(var(--border))] bg-[hsl(var(--muted))] p-1"
            >
              {VOICE_STYLES.map((mode) => {
                const active = mode === style;
                return (
                  <button
                    key={mode}
                    type="button"
                    aria-pressed={active}
                    data-testid={`voice-style-${mode}`}
                    className={cn(
                      'h-7 rounded-[calc(var(--radius-sm)-2px)] text-[12px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))]',
                      active
                        ? 'bg-[hsl(var(--surface))] text-[hsl(var(--foreground))] shadow-sm'
                        : 'text-muted-foreground hover:text-[hsl(var(--foreground))]',
                    )}
                    onClick={() => onStyle(mode)}
                  >
                    {c.voice.modes[mode]}
                  </button>
                );
              })}
            </div>
            <p className="mt-1 text-xs text-muted-foreground">{c.voice.modeHint}</p>
          </div>

          <div>
            <div className="flex items-center justify-between gap-2">
              <p className="set-row__label">{c.voice.voicesTitle}</p>
              <Badge variant="secondary">{c.voice.primary}</Badge>
            </div>
            {voices.length > 0 ? (
              <select
                className={SELECT_CLS}
                value={voiceId}
                aria-label={c.voice.voicesTitle}
                data-testid="agent-voice"
                onChange={(event) => onVoiceId(event.target.value)}
              >
                {voiceId ? null : (
                  <option value="" disabled>
                    {c.voice.chooseVoice}
                  </option>
                )}
                {voiceId && !voiceInCatalogue ? <option value={voiceId}>{voiceId}</option> : null}
                {voices.map((voice) => (
                  <option key={voice.id} value={voice.id}>
                    {voice.label}
                  </option>
                ))}
              </select>
            ) : (
              <p className="mt-1 text-xs text-muted-foreground">{voiceId || c.voice.voiceEmpty}</p>
            )}
            <p className="mt-1 text-xs text-muted-foreground">{c.voice.voiceHint}</p>
          </div>

          <div>
            <div className="flex items-center justify-between gap-2">
              <label className="set-row__label" htmlFor="agent-language">
                {c.voice.languageTitle}
              </label>
              {language === 'auto' ? <Badge variant="secondary">{c.voice.defaultBadge}</Badge> : null}
            </div>
            <select
              id="agent-language"
              data-testid="agent-language"
              className={SELECT_CLS}
              value={language}
              onChange={(event) => onLanguage(event.target.value as AgentLanguage)}
            >
              {LANGUAGES.map((value) => (
                <option key={value} value={value}>
                  {c.voice.languageOptions[value]}
                </option>
              ))}
            </select>
            <p className="mt-1 text-xs text-muted-foreground">{c.voice.languageHint}</p>
          </div>

          <div>
            <label className="set-row__label" htmlFor="agent-register">
              {c.voice.registerTitle}
            </label>
            <select
              id="agent-register"
              data-testid="agent-register"
              className={SELECT_CLS}
              value={register}
              onChange={(event) => onRegister(event.target.value as AddressRegister)}
            >
              {REGISTERS.map((value) => (
                <option key={value} value={value}>
                  {c.voice.registers[value]}
                </option>
              ))}
            </select>
          </div>

          <div className="set-row">
            <div>
              <p className="set-row__label">{c.voice.modelTitle}</p>
              <p className="set-row__desc">{model || c.voice.modelManaged}</p>
            </div>
          </div>

          <div className="border-t border-[hsl(var(--hairline))] pt-3">
            <p className="set-row__label">{c.behavior.title}</p>
            <div
              className="mt-2 divide-y divide-[hsl(var(--hairline))] border-y border-[hsl(var(--hairline))]"
              data-testid="agent-data-collection"
            >
              {COLLECT_KEYS.map((key) => (
                <div key={key} className="flex items-center justify-between gap-3 py-2 text-[13px]">
                  <span>{c.behavior[key]}</span>
                  <Switch
                    checked={Boolean(collect[key])}
                    aria-label={c.behavior[key]}
                    data-testid={`collect-${key}`}
                    onCheckedChange={(next) => onCollect(key, next)}
                  />
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </aside>
  );
}

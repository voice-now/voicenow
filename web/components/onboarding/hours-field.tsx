'use client';
import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from 'react';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import { useT } from '@/lib/i18n/use-t';
import {
  DAY_NAMES,
  HOURS_ZONES,
  formatHours,
  hoursAnswer,
  parseHours,
  validateTimeSegments,
  type Hours,
} from '@/lib/business-hours';

function splitHHMM(v: string): [string, string] {
  const [h = '', m = ''] = v.split(':');
  return [h, m];
}

function clampStep(v: string, max: number, dir: 1 | -1): string {
  const n = /^\d{1,2}$/.test(v) ? Number(v) : dir === 1 ? -1 : 0;
  return String((n + dir + max + 1) % (max + 1)).padStart(2, '0');
}

export type HoursValidity = { valid: boolean; firstInvalidId: string | null };
export type HoursFieldHandle = { revealErrorsAndFocus: () => void };

const HoursField = forwardRef<HoursFieldHandle, {
  id: string;
  label: string;
  value: string;
  onChange: (v: string) => void;
  defaultZone?: string;
  onValidityChange?: (v: HoursValidity) => void;
}>(function HoursField({ id, label, value, onChange, defaultZone, onValidityChange }, ref) {
  const { t, locale } = useT();
  const th = t.onboarding.hours;
  const [h, setH] = useState<Hours>(() => {
    const parsed = parseHours(value);
    if (!value.trim() && defaultZone && (HOURS_ZONES as readonly string[]).includes(defaultZone)) {
      return { ...parsed, zone: defaultZone };
    }
    return parsed;
  });
  const [openH, setOpenH] = useState(() => splitHHMM(parseHours(value).open)[0]);
  const [openM, setOpenM] = useState(() => splitHHMM(parseHours(value).open)[1]);
  const [closeH, setCloseH] = useState(() => splitHHMM(parseHours(value).close)[0]);
  const [closeM, setCloseM] = useState(() => splitHHMM(parseHours(value).close)[1]);
  const [touched, setTouched] = useState(false);

  const validity = h.mode === 'schedule' ? validateTimeSegments(openH, openM, closeH, closeM) : { valid: true as const };
  const sameTime =
    h.mode === 'schedule' && validity.valid && `${openH.padStart(2, '0')}:${openM.padStart(2, '0')}` === `${closeH.padStart(2, '0')}:${closeM.padStart(2, '0')}`;
  const invalid = h.mode === 'always' ? false : !validity.valid || sameTime || !h.days.length;
  const segOk = (v: string, max: number) => /^\d{1,2}$/.test(v) && Number(v) <= max;
  function sideFirstInvalid(side: 'open' | 'close'): string {
    const hh = side === 'open' ? openH : closeH;
    return segOk(hh, 23) ? `${id}-${side}-minute` : `${id}-${side}-hour`;
  }
  const firstInvalidId: string | null =
    h.mode === 'always'
      ? null
      : !validity.valid
        ? sideFirstInvalid((validity as { which?: 'open' | 'close' }).which === 'close' ? 'close' : 'open')
        : sameTime
          ? `${id}-close-hour`
          : !h.days.length
            ? `${id}-days-preset`
            : null;
  const showError = touched && invalid;

  const onValidityChangeRef = useRef(onValidityChange);
  onValidityChangeRef.current = onValidityChange;
  useEffect(() => {
    onValidityChangeRef.current?.({ valid: !invalid, firstInvalidId });
  }, [invalid, firstInvalidId]);

  useImperativeHandle(ref, () => ({
    revealErrorsAndFocus: () => {
      setTouched(true);
      requestAnimationFrame(() => {
        const el = firstInvalidId ? document.getElementById(firstInvalidId) : null;
        el?.focus();
      });
    },
  }), [firstInvalidId]);

  function emit(next: Hours, oh: string, om: string, ch: string, cm: string) {
    setH(next);
    if (next.mode === 'always' || validateTimeSegments(oh, om, ch, cm).valid) {
      onChange(formatHours({ ...next, open: `${oh.padStart(2, '0')}:${om.padStart(2, '0')}`, close: `${ch.padStart(2, '0')}:${cm.padStart(2, '0')}` }));
    }
  }

  function setMode(mode: 'schedule' | 'always') {
    setTouched(true);
    emit({ ...h, mode }, openH, openM, closeH, closeM);
  }

  function segProps(
    key: 'openH' | 'openM' | 'closeH' | 'closeM',
    get: () => string,
    setSeg: (v: string) => void,
    max: number,
    ariaLabel: string,
    testId: string,
  ) {
    return {
      id: testId,
      'data-testid': testId,
      type: 'text' as const,
      inputMode: 'numeric' as const,
      pattern: '[0-9]{1,2}',
      maxLength: 2,
      autoComplete: 'off',
      spellCheck: false,
      placeholder: max === 23 ? (locale === 'en' ? 'HH' : 'JJ') : 'MM',
      'aria-label': ariaLabel,
      'aria-describedby': `${id}-time-error`,
      'aria-invalid': showError && !validity.valid && (validity as { which?: string }).which === (key.startsWith('open') ? 'open' : 'close'),
      value: get(),
      className: 'w-full min-w-0 text-center tabular-nums',
      onChange: (e: React.ChangeEvent<HTMLInputElement>) => {
        setSeg(e.target.value.replace(/\D/g, '').slice(0, 2));
      },
      onBlur: () => {
        setTouched(true);
        const v = get();
        if (/^\d{1,2}$/.test(v) && Number(v) <= max) {
          const norm = v.padStart(2, '0');
          setSeg(norm);
          const vals = { openH, openM, closeH, closeM, [key]: norm };
          emit(h, vals.openH, vals.openM, vals.closeH, vals.closeM);
        }
      },
      onKeyDown: (e: React.KeyboardEvent<HTMLInputElement>) => {
        if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
          e.preventDefault();
          const norm = clampStep(get(), max, e.key === 'ArrowUp' ? 1 : -1);
          setSeg(norm);
          const vals = { openH, openM, closeH, closeM, [key]: norm };
          emit({ ...h }, vals.openH, vals.openM, vals.closeH, vals.closeM);
        }
      },
    };
  }

  const set = (patch: Partial<Hours>) => {
    const next = { ...h, ...patch };
    setH(next);
    onChange(formatHours(next));
  };

  return (
    <div role="group" aria-labelledby={`${id}-label`} className="space-y-3">
      <Label id={`${id}-label`}>{label}</Label>
      <div className="grid grid-cols-2 gap-2" role="group" aria-label={th.hoursMode}>
        {(['schedule', 'always'] as const).map((m) => (
          <button
            key={m}
            type="button"
            data-testid={`${id}-mode-${m}`}
            aria-pressed={h.mode === m}
            onClick={() => setMode(m)}
            className={`min-h-[44px] rounded-lg border px-3 text-sm font-medium ${h.mode === m ? 'border-primary bg-primary/10 text-primary' : 'border-input'}`}
          >
            {m === 'schedule' ? th.scheduled : th.always}
          </button>
        ))}
      </div>

      {h.mode === 'schedule' ? (
        <>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <span id={`${id}-open-label`} className="mb-1 block text-xs text-muted-foreground">{th.open}</span>
              <div className="flex items-center gap-1" role="group" aria-labelledby={`${id}-open-label`}>
                <Input {...segProps('openH', () => openH, setOpenH, 23, `${th.open} — ${th.hourUnit}`, `${id}-open-hour`)} />
                <span aria-hidden>:</span>
                <Input {...segProps('openM', () => openM, setOpenM, 59, `${th.open} — ${th.minuteUnit}`, `${id}-open-minute`)} />
              </div>
            </div>
            <div>
              <span id={`${id}-close-label`} className="mb-1 block text-xs text-muted-foreground">{th.close}</span>
              <div className="flex items-center gap-1" role="group" aria-labelledby={`${id}-close-label`}>
                <Input {...segProps('closeH', () => closeH, setCloseH, 23, `${th.close} — ${th.hourUnit}`, `${id}-close-hour`)} />
                <span aria-hidden>:</span>
                <Input {...segProps('closeM', () => closeM, setCloseM, 59, `${th.close} — ${th.minuteUnit}`, `${id}-close-minute`)} />
              </div>
            </div>
          </div>
          <p className="text-xs text-muted-foreground">{th.typeHint}</p>
          <div id={`${id}-time-error`} data-testid={`${id}-time-error`} role="alert" className="min-h-[1.25rem] text-xs text-destructive">
            {showError && !validity.valid ? (validity.code === 'incomplete' ? th.segmentIncomplete : th.segmentRange) : ''}
            {showError && validity.valid && sameTime ? th.sameTime : ''}
            {showError && validity.valid && !sameTime && !h.days.length ? th.noDays : ''}
          </div>
        </>
      ) : null}

      <div className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-2">
        <div>
          <span id={`${id}-days-label`} className="mb-1 block text-xs text-muted-foreground">{th.days}</span>
          <div className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-2">
            <select
              id={`${id}-days-preset`}
              data-testid={`${id}-days-preset`}
              aria-labelledby={`${id}-days-label`}
              className="h-11 rounded-md border border-input bg-background px-2 text-sm"
              value={h.days.length === 7 ? 'all' : h.days.join(',') === '0,1,2,3,4' ? 'weekdays' : 'custom'}
              onChange={(e) => {
                const v = e.target.value;
                if (v === 'all') set({ days: [0, 1, 2, 3, 4, 5, 6] });
                else if (v === 'weekdays') set({ days: [0, 1, 2, 3, 4] });
                else {
                  const isPreset = h.days.length === 7 || h.days.join(',') === '0,1,2,3,4';
                  set({ days: isPreset ? [] : h.days });
                }
              }}
            >
              <option value="all">{th.everyDay}</option>
              <option value="weekdays">{th.weekdays}</option>
              <option value="custom">{th.customDays}</option>
            </select>
            <select
              data-testid={`${id}-zone`}
              aria-label={th.zone}
              className="h-11 rounded-md border border-input bg-background px-2 text-sm"
              value={h.zone}
              onChange={(e) => set({ zone: e.target.value })}
            >
              {HOURS_ZONES.map((z) => <option key={z} value={z}>{z}</option>)}
            </select>
          </div>
        </div>
      </div>

      {(h.days.length === 7 || h.days.join(',') === '0,1,2,3,4' ? false : true) && (
        <ToggleGroup
          type="multiple"
          aria-label={th.days}
          className="grid grid-cols-7 gap-1"
          value={h.days.map(String)}
          onValueChange={(v) => set({ days: v.map(Number).sort((a, b) => a - b) })}
        >
          {DAY_NAMES.map((_, i) => (
            <ToggleGroupItem
              key={i}
              value={String(i)}
              data-testid={`${id}-day-${i}`}
              aria-label={th.dayFull[i]}
              className="h-11 border border-input px-0 text-xs data-[state=on]:border-primary data-[state=on]:bg-primary/10 data-[state=on]:text-primary"
            >
              {th.dayShort[i]}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
      )}

      <div className="rounded-xl border bg-muted/40 p-3 text-sm leading-relaxed" role="status">
        <p className="mb-0.5 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">{th.answerPreview}</p>
        <p data-testid={`${id}-answer`}>{hoursAnswer({ ...h, open: openH && openM ? `${openH.padStart(2, '0')}:${openM.padStart(2, '0')}` : '', close: closeH && closeM ? `${closeH.padStart(2, '0')}:${closeM.padStart(2, '0')}` : '' }, locale)}</p>
      </div>
    </div>
  );
});

export default HoursField;

export function isHoursComplete(h: Hours): boolean {
  if (!h.days.length) return false;
  if (h.mode === 'always') return true;
  return !!h.open && !!h.close && h.open !== h.close;
}

'use client';

import { useEffect, useState } from 'react';
import { Check } from 'lucide-react';
import { cn } from '@/lib/utils';
import {
  avatarSrc,
  initialOf,
  resolveAvatarSrc,
} from '@/lib/persona-avatar';

type PersonaAvatarProps = {
  avatarKey?: string | null;
  /** PERS-02: relative `avatar_path` from the API; wins when safe. */
  avatarPath?: string | null;
  name?: string | null;
  size?: 32 | 40 | 48;
  className?: string;
  // Accepted while older call sites migrate; photos are never a fallback.
  allowLegacyPhoto?: boolean;
};

// Omni avatar fallback: portrait/vector → neutral → initial. Setiap <img> yang gagal (404/asset rusak) maju satu
// tahap; state broken di-RESET saat input berubah (avatarKey/avatarPath/name) sehingga
// asset baru tidak dianggap rusak gara-gara key lama pernah 404. Netral yang
// ikut 404 berakhir di inisial — selalu ada visual valid.
type FallbackStage = 'primary' | 'neutral' | 'initial';

// Shared renderer (UI-A02/PERS-02): static <img>, never innerHTML from DB.
export function PersonaAvatar({
  avatarKey,
  avatarPath,
  name,
  size = 40,
  className,
  allowLegacyPhoto = false,
}: PersonaAvatarProps) {
  const [stage, setStage] = useState<FallbackStage>('primary');

  // FUP-05: reset chain saat identitas berubah — tanpa ini, key lama yang
  // pernah 404 membuat key baru ikut "broken" (bug "menyimpan broken tanpa reset").
  useEffect(() => {
    setStage('primary');
  }, [avatarKey, avatarPath, name, allowLegacyPhoto]);

  const primary = resolveAvatarSrc({ avatarKey, avatarPath, personaName: name, allowLegacyPhoto });
  const label = name?.trim() || 'Persona';

  let src: string;
  let showInitial = false;
  if (stage === 'primary') {
    src = primary.src;
  } else if (stage === 'neutral') {
    src = avatarSrc(null);
  } else {
    showInitial = true;
    src = '';
  }

  return (
    <span
      role="img"
      aria-label={label}
      style={{ width: size, height: size }}
      className={cn(
        'vn-avatar inline-flex shrink-0 items-center justify-center overflow-hidden rounded-[10px] bg-[#EDF8EF] text-[#173B32]',
        className,
      )}
    >
      {showInitial ? (
        <span aria-hidden="true" className="text-[13px] font-semibold">
          {initialOf(name)}
        </span>
      ) : (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          key={`${src}`}
          src={src}
          alt=""
          width={size}
          height={size}
          loading="lazy"
          onError={() => {
            // Broken portrait/vector → neutral → initial; no retired photo source.
            setStage((s) => {
              if (s === 'primary') return primary.kind === 'neutral' ? 'initial' : 'neutral';
              return 'initial'; // netral pun 404 → inisial (netral404)
            });
          }}
        />
      )}
    </span>
  );
}

export type AvatarOption = {
  id: string;
  label: string;
  src: string;
  /** Relative catalog path from the API; optional for legacy test fixtures. */
  path?: string;
};

type PersonaAvatarPickerProps = {
  options: AvatarOption[];
  value: string | null;
  onChange: (id: string) => void;
  labelledBy: string;
};

// Picker grid: one active choice, border+tint+check+label/ARIA.
// FUP-05: roving tabindex + Arrow/Home/End — operasi keyboard NYATA (bukan
// sekadar native Tab/Space), sesuai acceptance UI-A06.
export function PersonaAvatarPicker({
  options,
  value,
  onChange,
  labelledBy,
}: PersonaAvatarPickerProps) {
  const [activeIdx, setActiveIdx] = useState(() => {
    const i = options.findIndex((o) => o.id === value);
    return i >= 0 ? i : 0;
  });

  // Sinkron saat value berubah dari luar (pilihan lain/preview audio).
  useEffect(() => {
    const i = options.findIndex((o) => o.id === value);
    if (i >= 0) setActiveIdx(i);
  }, [value, options]);

  const move = (next: number) => {
    if (options.length === 0) return;
    const wrapped = (next + options.length) % options.length;
    setActiveIdx(wrapped);
    const btn = document.getElementById(`persona-avatar-opt-${options[wrapped].id}`);
    btn?.focus();
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    switch (e.key) {
      case 'ArrowRight':
      case 'ArrowDown':
        e.preventDefault();
        move(activeIdx + 1);
        break;
      case 'ArrowLeft':
      case 'ArrowUp':
        e.preventDefault();
        move(activeIdx - 1);
        break;
      case 'Home':
        e.preventDefault();
        move(0);
        break;
      case 'End':
        e.preventDefault();
        move(options.length - 1);
        break;
      default:
        break;
    }
  };

  return (
    <div
      role="radiogroup"
      aria-labelledby={labelledBy}
      onKeyDown={onKeyDown}
      className="grid grid-cols-4 gap-2 sm:grid-cols-6"
    >
      {options.map((opt, idx) => {
        const selected = value === opt.id;
        const focused = idx === activeIdx;
        return (
          <button
            key={opt.id}
            id={`persona-avatar-opt-${opt.id}`}
            type="button"
            role="radio"
            aria-checked={selected}
            aria-label={opt.label}
            title={opt.label}
            tabIndex={focused ? 0 : -1}
            onClick={() => onChange(opt.id)}
            onFocus={() => setActiveIdx(idx)}
            className={cn(
              'flex min-h-[44px] min-w-[44px] flex-col items-center gap-1 rounded-[10px] border p-2 outline-none transition-colors',
              'focus-visible:outline-3 focus-visible:outline-ring focus-visible:outline-offset-2',
              selected
                ? 'border-primary bg-accent'
                : 'border-border bg-card hover:border-primary/60',
            )}
          >
            <span className="relative inline-flex">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={opt.src}
                alt=""
                width={40}
                height={40}
                loading="lazy"
                className="rounded-[10px]"
              />
              {selected && (
                <span
                  aria-hidden="true"
                  className="absolute -right-1 -top-1 inline-flex h-5 w-5 items-center justify-center rounded-full bg-primary text-primary-foreground"
                >
                  <Check size={12} strokeWidth={3} />
                </span>
              )}
            </span>
            <span
              aria-hidden="true"
              className={cn(
                'text-[10px] leading-tight',
                selected ? 'font-semibold text-primary' : 'text-muted-foreground',
              )}
            >
              {selected ? `✓ ${opt.label}` : opt.label}
            </span>
          </button>
        );
      })}
    </div>
  );
}

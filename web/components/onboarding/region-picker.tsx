'use client';
import { useEffect, useRef, useState } from 'react';
import { Check, ChevronDown, Search, X } from 'lucide-react';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { useT } from '@/lib/i18n/use-t';
import {
  findCity,
  findProvince,
  getCities,
  searchCities,
  searchProvinces,
  shortCityName,
  type City,
  type Province,
} from '@/lib/regions';

export type RegionValue = { provinceId: string; cityId: string };

type Kind = 'province' | 'city';

function matchesFor(kind: Kind, provinceId: string, query: string): Array<Province | City> {
  return kind === 'province' ? searchProvinces(query) : searchCities(provinceId, query);
}

function rowName(row: Province | City): string {
  return 'provinceId' in row ? shortCityName(row.name) : row.name;
}

export default function RegionPicker({
  value,
  onChange,
}: {
  value: RegionValue;
  onChange: (v: RegionValue) => void;
}) {
  const { t } = useT();
  const tr = t.onboarding.business.region;
  const [open, setOpen] = useState<Kind | null>(null);
  const [query, setQuery] = useState('');
  const [active, setActive] = useState(0);
  const wrapRef = useRef<HTMLDivElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

  const province = value.provinceId ? findProvince(value.provinceId) : undefined;
  const city = value.provinceId && value.cityId ? findCity(value.provinceId, value.cityId) : undefined;
  const matches = open ? matchesFor(open, value.provinceId, query) : [];
  const selectedId = open === 'province' ? value.provinceId : value.cityId;

  useEffect(() => {
    if (!open) return;
    setQuery('');
    setActive(0);
    const id = setTimeout(() => searchRef.current?.focus({ preventScroll: true }), 0);
    function onDoc(e: MouseEvent) {
      if (!wrapRef.current?.contains(e.target as Node)) setOpen(null);
    }
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        e.preventDefault();
        close(true);
      }
    }
    document.addEventListener('mousedown', onDoc);
    document.addEventListener('keydown', onKey);
    return () => {
      clearTimeout(id);
      document.removeEventListener('mousedown', onDoc);
      document.removeEventListener('keydown', onKey);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  useEffect(() => {
    setActive((a) => {
      if (!matches.length) return 0;
      const i = matches.findIndex((m) => m.id === selectedId);
      return i >= 0 ? i : 0;
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, open]);

  useEffect(() => {
    listRef.current?.querySelector('[data-active="true"]')?.scrollIntoView({ block: 'nearest' });
  }, [active]);

  function close(refocus: boolean) {
    const kind = open;
    setOpen(null);
    if (refocus && kind) {
      document.getElementById(kind === 'province' ? 'province-trigger' : 'city-trigger')?.focus({ preventScroll: true });
    }
  }

  function choose(id: string) {
    if (open === 'province') {
      onChange({ provinceId: id, cityId: id === value.provinceId ? value.cityId : '' });
    } else if (open === 'city') {
      if (id && !getCities(value.provinceId).some((c) => c.id === id)) return;
      onChange({ provinceId: value.provinceId, cityId: id });
    }
    close(true);
  }

  function clearAll() {
    if (open === 'province') onChange({ provinceId: '', cityId: '' });
    else onChange({ provinceId: value.provinceId, cityId: '' });
    searchRef.current?.focus({ preventScroll: true });
  }

  const countLabel =
    open === 'province'
      ? tr.provinceCount.replace('{n}', String(matches.length))
      : tr.cityCount.replace('{n}', String(matches.length)).replace('{p}', province?.name || '');

  return (
    <div ref={wrapRef} className="grid gap-4 md:grid-cols-2">
      <div className="space-y-2">
        <Label id="province-label">{tr.province}</Label>
        <button
          id="province-trigger"
          type="button"
          data-testid="province-trigger"
          aria-labelledby="province-label province-trigger-text"
          aria-haspopup="listbox"
          aria-expanded={open === 'province'}
          onClick={() => setOpen(open === 'province' ? null : 'province')}
          className="flex min-h-[44px] w-full items-center justify-between gap-2 rounded-md border border-input bg-background px-3 text-sm"
        >
          <span id="province-trigger-text" className="truncate">
            {province ? province.name : tr.chooseProvince}
          </span>
          <ChevronDown className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
        </button>
      </div>
      <div className="space-y-2">
        <Label id="city-label">
          {tr.city} <span className="font-normal text-muted-foreground">({tr.optional})</span>
        </Label>
        <button
          id="city-trigger"
          type="button"
          data-testid="city-trigger"
          disabled={!province}
          aria-labelledby="city-label city-trigger-text"
          aria-haspopup="listbox"
          aria-expanded={open === 'city'}
          title={!province ? tr.cityNeedProvince : city?.name || ''}
          onClick={() => province && setOpen(open === 'city' ? null : 'city')}
          className="flex min-h-[44px] w-full items-center justify-between gap-2 rounded-md border border-input bg-background px-3 text-sm disabled:opacity-50"
        >
          <span id="city-trigger-text" className="truncate">
            {city ? shortCityName(city.name) : province ? tr.chooseCity : tr.cityNeedProvince}
          </span>
          <ChevronDown className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
        </button>
      </div>

      {open ? (
        <div className="md:col-span-2" role="presentation">
          <div
            role="dialog"
            aria-modal="false"
            aria-label={open === 'province' ? tr.pickProvince : tr.pickCity}
            className="rounded-xl border bg-card p-3 shadow-lg"
          >
            <div className="flex items-center gap-2">
              <div className="relative flex-1">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
                <Input
                  ref={searchRef}
                  role="combobox"
                  aria-expanded="true"
                  aria-controls="region-options"
                  aria-activedescendant={matches.length ? `region-option-${active}` : undefined}
                  aria-label={open === 'province' ? tr.searchProvince : tr.searchCity}
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
                      e.preventDefault();
                      if (!matches.length) return;
                      setActive((a) => (a + (e.key === 'ArrowDown' ? 1 : -1) + matches.length) % matches.length);
                    } else if (e.key === 'Enter') {
                      e.preventDefault();
                      if (matches[active]) choose(matches[active].id);
                    }
                  }}
                  placeholder={open === 'province' ? tr.searchProvince : tr.searchCity}
                  className="pl-9"
                />
              </div>
              {(value.provinceId || value.cityId) && (
                <button
                  type="button"
                  onClick={clearAll}
                  className="flex min-h-[44px] min-w-[44px] items-center justify-center gap-1 rounded-md border border-input px-3 text-sm text-muted-foreground"
                >
                  <X className="h-4 w-4" aria-hidden />
                  {tr.clear}
                </button>
              )}
            </div>
            <p className="mt-2 text-xs text-muted-foreground" role="status">
              {countLabel}
            </p>
            <div
              id="region-options"
              ref={listRef}
              role="listbox"
              aria-label={open === 'province' ? tr.provinceList : tr.cityList}
              className="mt-1 max-h-[300px] overflow-y-auto"
            >
              {query === '' && (
                <button
                  id="region-option-empty"
                  type="button"
                  role="option"
                  aria-selected={!selectedId}
                  data-active={false}
                  onClick={() => choose('')}
                  className="flex w-full items-center justify-between gap-2 rounded-md px-3 py-2 text-left text-sm text-muted-foreground hover:bg-accent"
                >
                  <span>{tr.leaveEmpty}</span>
                  {!selectedId && <Check className="h-4 w-4" aria-hidden />}
                </button>
              )}
              {matches.map((m, i) => (
                <button
                  id={`region-option-${i}`}
                  key={m.id}
                  type="button"
                  role="option"
                  aria-selected={m.id === selectedId}
                  data-active={i === active}
                  onClick={() => choose(m.id)}
                  onMouseMove={() => setActive(i)}
                  className={`flex w-full items-center justify-between gap-2 rounded-md px-3 py-2 text-left text-sm hover:bg-accent ${i === active ? 'bg-accent' : ''}`}
                >
                  <span className="truncate">{rowName(m)}</span>
                  {m.id === selectedId && <Check className="h-4 w-4 shrink-0 text-primary" aria-hidden />}
                </button>
              ))}
              {matches.length === 0 && (
                <p className="px-3 py-6 text-center text-sm text-muted-foreground" role="status">
                  {tr.noResult}
                </p>
              )}
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}

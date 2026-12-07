'use client';
import regionsData from '@/public/data/indonesia-regions.json';

export type Province = { id: string; name: string };
export type City = { id: string; provinceId: string; name: string };

const provinces = regionsData.provinces as Province[];
const cities = regionsData.cities as City[];

export function getProvinces(): Province[] {
  return provinces;
}

export function getCities(provinceId: string): City[] {
  if (!provinceId) return [];
  return cities.filter((c) => c.provinceId === provinceId);
}

export function findProvince(id: string): Province | undefined {
  return provinces.find((p) => p.id === id);
}

export function findCity(provinceId: string, id: string): City | undefined {
  return cities.find((c) => c.provinceId === provinceId && c.id === id);
}

export function shortCityName(name: string): string {
  return name.replace(/^Kabupaten /, 'Kab. ').replace(/^Kota Administrasi /, '');
}

function norm(s: string): string {
  return s
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim();
}

const PROVINCE_ALIASES: Record<string, string> = {
  '31': 'dki jakarta',
  '34': 'di yogyakarta diy jogja',
};

export function searchProvinces(query: string): Province[] {
  const terms = norm(query).split(/\s+/).filter(Boolean);
  return provinces
    .filter((p) =>
      terms.every((t) => norm(`${p.name} ${p.id} ${PROVINCE_ALIASES[p.id] || ''}`).includes(t)),
    )
    .sort((a, b) => a.name.localeCompare(b.name, 'id'));
}

export function searchCities(provinceId: string, query: string): City[] {
  const terms = norm(query).split(/\s+/).filter(Boolean);
  return getCities(provinceId)
    .filter((c) => terms.every((t) => norm(`${c.name} ${c.id}`).includes(t)))
    .sort((a, b) => a.name.localeCompare(b.name, 'id'));
}

const WITA_IDS = new Set(['51', '52', '53', '63', '64', '65', '71', '72', '73', '74', '75', '76']);
const WIT_IDS = new Set(['81', '82', '91', '92', '93', '94', '95', '96']);

export function defaultZoneForProvince(provinceId: string): 'WIB' | 'WITA' | 'WIT' {
  if (WITA_IDS.has(provinceId)) return 'WITA';
  if (WIT_IDS.has(provinceId)) return 'WIT';
  return 'WIB';
}

export function displayLocation(provinceId: string, cityId: string): string {
  const p = provinceId ? findProvince(provinceId) : undefined;
  const c = provinceId && cityId ? findCity(provinceId, cityId) : undefined;
  return [c ? shortCityName(c.name) : '', p ? p.name : ''].filter(Boolean).join(', ');
}

/** Migrasi kota teks lama → id: cocok persis dulu, lalu cocok + provinsi bila unik. */
export function matchLegacyCity(legacy: string): { provinceId: string; cityId: string } | null {
  const old = norm(legacy);
  if (!old) return null;
  const prov = provinces.find((p) => old.includes(norm(p.name)));
  const first = old
    .split(',')[0]
    .replace(/^(kabupaten|kab\.|kota administrasi|kota)\s+/, '')
    .trim();
  const strip = (s: string) => norm(s).replace(/^(kabupaten|kota administrasi|kota)\s+/, '');
  const cands = cities.filter(
    (c) => (!prov || c.provinceId === prov.id) && strip(c.name) === first,
  );
  if (cands.length === 1) return { provinceId: cands[0].provinceId, cityId: cands[0].id };
  if (prov) return { provinceId: prov.id, cityId: '' };
  return null;
}

'use client';
import { useEffect, useState } from 'react';

// Pratinjau peta untuk input alamat bisnis (onboarding, settings).
// Embed iframe Google Maps dari query alamat — tanpa dependency/key baru dan
// tanpa panggilan server: browser memuat peta langsung. Debounce 600ms agar
// iframe tidak reload pada tiap ketikan; <6 karakter dianggap belum alamat.
const MIN_CHARS = 6;
const DEBOUNCE_MS = 600;

function mapQuery(address: string): string {
  const trimmed = address.trim();
  return trimmed.length >= MIN_CHARS ? trimmed : '';
}

export default function AddressMapPreview({
  address,
  title,
  className = '',
}: {
  address: string;
  title: string;
  className?: string;
}) {
  const [query, setQuery] = useState(() => mapQuery(address));

  useEffect(() => {
    const next = mapQuery(address);
    const timer = setTimeout(() => setQuery(next), DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [address]);

  if (!query) return null;
  return (
    <iframe
      title={title}
      src={`https://maps.google.com/maps?q=${encodeURIComponent(query)}&output=embed`}
      loading="lazy"
      referrerPolicy="no-referrer-when-downgrade"
      className={`h-40 w-full rounded-md border bg-muted ${className}`}
    />
  );
}

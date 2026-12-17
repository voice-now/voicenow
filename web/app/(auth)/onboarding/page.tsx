'use client';

import { useEffect } from 'react';
import { useRouter } from 'next/navigation';

/**
 * Retired route: the first-run wizard lives at `/start` (4 steps).
 * Keep this path as a client redirect for bookmarks and old links.
 */
export default function OnboardingPage() {
  const router = useRouter();
  useEffect(() => {
    router.replace('/start');
  }, [router]);
  return null;
}

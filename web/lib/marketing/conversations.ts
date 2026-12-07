import { useEffect, useState } from 'react';

export type TurnEmotion = 'neutral' | 'happy';

export type ConversationTurn = {
  at: number;
  role: 'caller' | 'agent';
  text: string;
  emotion?: TurnEmotion;
};

/** Last spoken turn at this playback time, including out-of-order timestamps. */
export function activeTurnIndex(turns: ConversationTurn[], seconds: number): number {
  let index = -1;
  let latest = -Infinity;
  for (let i = 0; i < turns.length; i++) {
    const { at } = turns[i];
    if (at <= seconds && at >= latest) {
      latest = at;
      index = i;
    }
  }
  return index;
}

export type Conversation = {
  slug: string;
  useCase: string;
  audioSrc: string;
  durationSec: number;
  locale: 'id' | 'en';
  isSample: boolean;
  title: string;
  turns: ConversationTurn[];
};

type MarketingRow = {
  slug: string;
  use_case: string;
  audio_url: string | null;
  duration_sec: number | null;
  locale: 'id' | 'en';
  is_sample: boolean;
  title: string;
  turns: ConversationTurn[] | null;
};

const canonical: Record<Conversation['locale'], Record<string, string>> = {
  en: { hospitality: 'hospitality-availability-check' },
  id: {
    hospitality: 'hospitality-cek-ketersediaan',
    restoran: 'restoran-penuh-tawarkan-alternatif',
    klinik: 'klinik-jadwal-dan-appointment',
    retail: 'retail-status-pesanan',
    properti: 'properti-survei-unit',
    logistik: 'logistik-lacak-kiriman',
  },
};

// These prefixes are reserved for QA records in the existing staging CMS.
const qaRecording = /^(qa-|fup[0-9]+-uji-)/i;

export function selectConversation(rows: Conversation[], useCase: string, locale: Conversation['locale']) {
  const matches = rows.filter(row => row.useCase === useCase && row.locale === locale && row.audioSrc.trim() && !row.isSample && !qaRecording.test(row.slug));
  return matches.find(row => row.slug === canonical[locale][useCase]) ?? matches[0];
}

let cached: Promise<Conversation[]> | undefined;

function fetchConversations() {
  if (!cached) {
    cached = (async () => {
      const { getSupabase } = await import('@/lib/supabase');
      const { data, error } = await getSupabase()
        .from('marketing_conversations')
        .select('slug,use_case,audio_url,duration_sec,locale,is_sample,title,turns')
        .order('slug')
        .retry(false)
        .abortSignal(AbortSignal.timeout(6500));
      if (error) throw error;
      return ((data ?? []) as MarketingRow[]).map(row => ({
        slug: row.slug,
        useCase: row.use_case,
        audioSrc: row.audio_url ?? '',
        durationSec: row.duration_sec ?? 0,
        locale: row.locale,
        isSample: row.is_sample,
        title: row.title,
        turns: row.turns ?? [],
      }));
    })().catch(error => {
      cached = undefined;
      throw error;
    });
  }
  return cached;
}

type Catalog =
  | { status: 'loading' | 'failed'; rows: Conversation[] }
  | { status: 'ready'; rows: Conversation[] };

export function useConversationCatalog() {
  const [catalog, setCatalog] = useState<Catalog>({ status: 'loading', rows: [] });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let subscribed = true;
    fetchConversations().then(
      rows => { if (subscribed) setCatalog({ status: 'ready', rows }); },
      () => { if (subscribed) setCatalog({ status: 'failed', rows: [] }); },
    );
    return () => { subscribed = false; };
  }, [attempt]);

  function retry() {
    setCatalog({ status: 'loading', rows: [] });
    setAttempt(n => n + 1);
  }

  return { ...catalog, retry };
}

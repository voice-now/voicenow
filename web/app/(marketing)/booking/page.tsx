import type { Metadata } from 'next';
import { pageMeta } from '@/lib/seo';
import { enDict } from '@/lib/i18n/dictionaries/en';
import BookingView from '@/components/marketing/booking-view';

export const metadata: Metadata = pageMeta({
  title: enDict.bookingPage.metaTitle,
  description: enDict.bookingPage.metaDesc,
  path: '/booking',
});

export default function BookingPage() {
  return <BookingView />;
}

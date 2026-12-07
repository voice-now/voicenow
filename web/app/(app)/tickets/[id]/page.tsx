import { redirect } from 'next/navigation';

/** Deep link prototype /tickets/[id] → sheet reservasi yang sudah ada. */
export default async function TicketDeepLink({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  redirect(`/reservations?ticket=${encodeURIComponent(id)}`);
}

import { redirect } from 'next/navigation';

// LF-034: one reservation console. /operations duplicated /reservations (and its bulk
// cancel had no confirmation); old links land on the same request in the console the
// navigation uses.
export default async function OperationsPage({ searchParams }: { searchParams: Promise<{ ticket?: string | string[] }> }) {
  const ticket = Number((await searchParams).ticket);
  redirect(Number.isInteger(ticket) && ticket > 0 ? `/reservations?ticket=${ticket}` : '/reservations');
}

'use client';
import { useQuery } from '@tanstack/react-query';
import { Card, CardContent, CardHeader } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Logo } from '@/components/brand/logo';
import { ApiError } from '@/lib/api';
import { waitForPayment } from '@/lib/checkout';
import { useT } from '@/lib/i18n/use-t';

/** Recovery only: never creates an invoice or publishes/provisions the agent. */
export default function PaymentReturn({ invoiceId, userId, onContinue, onLogout, loggingOut, logoutError }: {
  invoiceId: string; userId: string; onContinue: () => void; onLogout: () => void;
  loggingOut: boolean; logoutError: string;
}) {
  const { t } = useT();
  const copy = t.onboarding.paymentReturn;
  const payment = useQuery({
    queryKey: ['onboarding-payment-return', userId, invoiceId],
    queryFn: async () => {
      // One check per visit; retries are explicit. Keep an in-flight check cached
      // across remounts instead of cancelling a POST which may already be running.
      const status = await waitForPayment(invoiceId, 0, 0, AbortSignal.timeout(15_000));
      if (!['paid', 'pending', 'expired'].includes(status)) throw new Error('unknown invoice status');
      return status;
    },
    staleTime: Infinity,
    gcTime: 5 * 60_000,
    retry: false,
    retryOnMount: false,
    refetchOnMount: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });
  const denied = payment.error instanceof ApiError && [401, 403, 404].includes(payment.error.status);
  const message = payment.isFetching ? copy.checking : payment.isError ? (denied ? copy.denied : copy.failed)
    : payment.data === 'paid' ? copy.paid : payment.data === 'expired' ? copy.expired : copy.pending;
  const verified = payment.data === 'paid' && !payment.isError;

  return (
    <Card data-testid="onboarding-payment-return">
      <CardHeader className="px-6 pb-4 pt-6 sm:px-8 sm:pt-7">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Logo className="h-7 w-auto object-contain" />
          <Button type="button" variant="ghost" onClick={onLogout} disabled={loggingOut} className="min-h-[44px]">{loggingOut ? t.onboarding.nav.loggingOut : t.onboarding.nav.logout}</Button>
        </div>
        <h1 className="text-xl font-semibold">{copy.title}</h1>
      </CardHeader>
      <CardContent className="space-y-4 px-6 pb-7 sm:px-8">
        <p role={payment.isError ? 'alert' : 'status'} aria-live="polite" data-testid="payment-return-status" className="text-sm">{message}</p>
        {logoutError && <p role="alert" className="text-sm text-destructive">{logoutError}</p>}
        <p className="text-sm text-muted-foreground">{copy.note}</p>
        <div className="flex flex-wrap gap-3">
          <Button type="button" variant={verified ? 'outline' : 'default'} onClick={() => void payment.refetch({ cancelRefetch: false })} disabled={payment.isFetching || loggingOut} className="min-h-[44px]">{payment.isFetching ? copy.checking : copy.retry}</Button>
          <Button type="button" variant={verified ? 'default' : 'outline'} onClick={onContinue} disabled={payment.isFetching || loggingOut} className="min-h-[44px]">{copy.continue}</Button>
        </div>
        <a href="/support" target="_blank" rel="noopener noreferrer" className="inline-flex min-h-[44px] items-center text-sm text-primary underline">{copy.support}</a>
      </CardContent>
    </Card>
  );
}

'use client';

// Tindak lanjut WhatsApp satu permintaan — dipakai Reservasi (drawer tinjau) dan
// drawer Operasional. Kejujuran status (docs/16 Trust & Control):
// - keputusan (status tiket) dan pengiriman (status pesan) adalah dua hal;
// - "kirim" hanya membuat intent di antrean; "diteruskan" = klik kirim WA Web
//   selesai, BUKAN bukti diterima/dibaca di HP;
// - hasil `unknown` tidak pernah dikirim ulang otomatis — staf meninjau;
// - penerima = identitas yang di-resolve server pengirim (draft), bukan input UI.
import { Button } from '@/components/ui/button';
import { Textarea } from '@/components/ui/textarea';
import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';
import { toast } from 'sonner';
import { AlertTriangle, CheckCircle2, Clock, MessageCircle } from 'lucide-react';
import { StatusBadge, type StatusBadgeVariant } from '@/components/vn/status-badge';
import {
  useCreateTicketWaIntent,
  useResolveTicketWaIntent,
  useTicketWaDraft,
  useTicketWaIntents,
  type TicketWaIntent,
} from '@/lib/queries';
import { apiErrorDetail, apiErrorMessage } from '@/lib/i18n/errors';
import { randomUuid } from '@/lib/uuid';
import { useT } from '@/lib/i18n/use-t';
import { useFmt } from '@/lib/i18n/use-fmt';
import { ManualCallFollowups } from './manual-call-followups';
import { MessageTemplates } from './message-templates';

type Choice = 'confirm' | 'clarify' | 'propose_change';

const COPY = {
  id: {
    title: 'Tindak lanjut pelanggan',
    decision: 'Keputusan',
    message: 'Pesan WhatsApp',
    decisions: { open: 'Menunggu keputusan tim', escalated: 'Menunggu keputusan tim (dieskalasi)', confirmed: 'Dikonfirmasi tim', completed: 'Selesai', cancelled: 'Dibatalkan' } as Record<string, string>,
    msg: { none: 'Belum ada pesan', pending: 'Dalam antrean pengiriman', sending: 'Sedang dikirim — menunggu konfirmasi WhatsApp Web', sent: 'Diteruskan ke WhatsApp Web · penerimaan di HP belum terverifikasi', failed: 'Gagal sebelum terkirim', unknown: 'Hasil pengiriman belum pasti — perlu ditinjau' } as Record<string, string>,
    confirmedNotSent: 'Tim sudah mengonfirmasi, tetapi pesan konfirmasi belum terbukti diteruskan.',
    awaiting: (t: string) => `Menunggu balasan pelanggan sejak ${t}.`,
    replied: (t: string) => `Pelanggan membalas ${t}.`,
    openInbox: 'Buka percakapan',
    replyUnknown: 'Balasan pelanggan tidak dapat diperiksa di sini — periksa WhatsApp bisnis Anda.',
    to: 'Penerima',
    verified: 'nomor WhatsApp terverifikasi untuk pengiriman',
    checking: 'Memeriksa penerima…',
    draftError: 'Draf dan penerima tidak dapat dimuat.',
    retry: 'Coba lagi',
    blockedTitle: 'Pengiriman otomatis belum tersedia',
    blocked: {
      label_only: (l: string) => `Panggilan hanya mencatat nama tampilan WhatsApp “${l}”, bukan nomor. VoiceNow tidak mengirim ke nama atau nomor tebakan.`,
      number_unverified: (n: string) => `Nomor ${n} tercatat, tetapi percakapan WhatsApp-nya belum terverifikasi untuk pengiriman otomatis.`,
      missing: 'Kontak pelanggan tidak tercatat pada permintaan ini.',
    },
    blockedSteps: 'Hubungi pelanggan dari WhatsApp atau telepon bisnis Anda, lalu catat hasilnya di bawah. Ubah status permintaan setelah ada keputusan.',
    choose: 'Pilih tindakan',
    choices: {
      confirm: { label: 'Konfirmasi', hint: 'Status menjadi Dikonfirmasi saat pesan masuk antrean. Status pesan tetap mengikuti hasil pengiriman.' },
      clarify: { label: 'Minta klarifikasi', hint: 'Pelanggan diminta memastikan detail. Status tetap menunggu keputusan.' },
      propose_change: { label: 'Ajukan perubahan', hint: 'Tulis usulan konkret (mis. jam lain). Status tetap menunggu sampai pelanggan menjawab.' },
    } as Record<Choice, { label: string; hint: string }>,
    cannotConfirm: 'Konfirmasi belum bisa dikirim:',
    reasons: { tanggal: 'tanggal belum pasti', lewat: 'tanggal sudah lewat', jam: 'jam belum tercatat', outside: 'waktu di luar jam operasional', unknown: 'jam operasional tidak dapat diperiksa' } as Record<string, string>,
    messageLabel: 'Isi pesan',
    messageHelp: 'Anda dapat mengubah isi pesan. Pesan dikirim persis seperti yang ditinjau.',
    proposeHelp: 'Tambahkan usulan Anda setelah kalimat pembuka.',
    review: 'Tinjau sebelum kirim',
    reviewTitle: 'Kirim pesan ini?',
    reviewNote: 'Pesan WhatsApp tidak dapat ditarik kembali dari sini.',
    back: 'Ubah',
    send: { confirm: 'Kirim konfirmasi', clarify: 'Kirim permintaan klarifikasi', propose_change: 'Kirim usulan' } as Record<Choice, string>,
    sending: 'Memasukkan ke antrean…',
    queued: 'Pesan masuk antrean. Status diperbarui otomatis.',
    queuedClarify: 'Server menilai pesan ini sebagai klarifikasi — status permintaan tetap menunggu.',
    conflict: 'Masih ada pesan yang sedang diproses untuk permintaan ini. Tunggu hasilnya dulu.',
    datePassed: 'Tanggal permintaan ini sudah lewat — konfirmasi tidak dikirim. Draf diperbarui untuk menanyakan tanggal baru.',
    uncertainCreate: 'Hasil permintaan tidak pasti. Menekan kirim lagi memakai permintaan yang sama — tidak membuat pesan ganda.',
    activeBlock: 'Ada pesan yang masih diproses atau perlu ditinjau. Selesaikan dulu sebelum mengirim pesan baru.',
    senderOff: 'Pengirim WhatsApp tidak aktif untuk bisnis ini — pesan akan menunggu di antrean.',
    waOff: 'WhatsApp tidak terhubung — pesan menunggu di antrean sampai terhubung kembali.',
    history: 'Riwayat pesan',
    historyEmpty: 'Belum ada pesan untuk permintaan ini.',
    kinds: { confirm: 'Konfirmasi', clarify: 'Permintaan klarifikasi', propose_change: 'Usulan perubahan' } as Record<Choice, string>,
    status: { pending: 'Antre', sending: 'Dikirim…', sent: 'Diteruskan', failed: 'Gagal', unknown: 'Belum pasti' } as Record<string, string>,
    unknownHelp: 'Buka percakapan pelanggan di WhatsApp bisnis. Bila pesan ini terlihat terkirim, tandai diteruskan. Bila tidak ada, tandai tidak terkirim lalu kirim ulang secara sadar.',
    unknownWait: (t: string) => `Pengirim mungkin masih memproses. Peninjauan dapat disimpan setelah ${t}.`,
    markSent: 'Terlihat terkirim',
    markFailed: 'Tidak terkirim',
    confirmSent: 'Anda sudah melihat pesan ini terkirim di WhatsApp bisnis? Ini tidak memastikan diterima di HP pelanggan.',
    confirmFailed: 'Tandai tidak terkirim? Pesan tidak dikirim ulang otomatis.',
    resolved: 'Hasil peninjauan disimpan.',
    resolveConflict: 'Belum dapat disimpan — pengiriman mungkin masih berjalan. Coba lagi sebentar lagi.',
    resend: 'Kirim ulang',
    failedHelp: 'Pesan belum terkirim (ditolak sebelum dikirim). Aman dikirim ulang.',
  },
  en: {
    title: 'Customer follow-up',
    decision: 'Decision',
    message: 'WhatsApp message',
    decisions: { open: 'Waiting for team decision', escalated: 'Waiting for team decision (escalated)', confirmed: 'Confirmed by team', completed: 'Completed', cancelled: 'Cancelled' } as Record<string, string>,
    msg: { none: 'No message yet', pending: 'Queued for sending', sending: 'Sending — waiting for WhatsApp Web confirmation', sent: 'Handed to WhatsApp Web · phone receipt not verified', failed: 'Failed before sending', unknown: 'Send result uncertain — review needed' } as Record<string, string>,
    confirmedNotSent: 'Your team confirmed, but the confirmation message has not been shown as dispatched.',
    awaiting: (t: string) => `Waiting for the customer's reply since ${t}.`,
    replied: (t: string) => `The customer replied ${t}.`,
    openInbox: 'Open conversation',
    replyUnknown: "Customer replies can't be checked here — check your business WhatsApp.",
    to: 'Recipient',
    verified: 'WhatsApp number verified for sending',
    checking: 'Checking recipient…',
    draftError: 'Draft and recipient could not be loaded.',
    retry: 'Try again',
    blockedTitle: 'Automatic sending is not available',
    blocked: {
      label_only: (l: string) => `The call only recorded the WhatsApp display name “${l}”, not a number. VoiceNow never sends to a name or a guessed number.`,
      number_unverified: (n: string) => `Number ${n} is recorded, but its WhatsApp conversation is not verified for automatic sending.`,
      missing: 'No customer contact was recorded for this request.',
    },
    blockedSteps: 'Contact the customer from your business WhatsApp or phone, then record the outcome below. Change the request status once decided.',
    choose: 'Choose an action',
    choices: {
      confirm: { label: 'Confirm', hint: 'Status becomes Confirmed when the message is queued. The message status still follows the real send result.' },
      clarify: { label: 'Ask to clarify', hint: 'The customer is asked to confirm details. Status stays waiting for a decision.' },
      propose_change: { label: 'Propose a change', hint: 'Write a concrete proposal (e.g. another time). Status stays waiting until the customer answers.' },
    } as Record<Choice, { label: string; hint: string }>,
    cannotConfirm: "A confirmation can't be sent yet:",
    reasons: { tanggal: 'the date is not certain', lewat: 'the date has passed', jam: 'no time was recorded', outside: 'the time is outside business hours', unknown: "business hours can't be checked" } as Record<string, string>,
    messageLabel: 'Message',
    messageHelp: 'You can edit the message. It is sent exactly as reviewed.',
    proposeHelp: 'Add your proposal after the opening sentence.',
    review: 'Review before sending',
    reviewTitle: 'Send this message?',
    reviewNote: "WhatsApp messages can't be recalled from here.",
    back: 'Edit',
    send: { confirm: 'Send confirmation', clarify: 'Send clarification request', propose_change: 'Send proposal' } as Record<Choice, string>,
    sending: 'Queuing…',
    queued: 'Message queued. Status updates automatically.',
    queuedClarify: 'The server treated this as a clarification — the request stays waiting.',
    conflict: 'Another message for this request is still being processed. Wait for its result first.',
    datePassed: "This request's date has passed — the confirmation was not sent. The draft now asks for a new date.",
    uncertainCreate: 'The result is uncertain. Pressing send again reuses the same request — it will not create a duplicate.',
    activeBlock: 'A message is still being processed or needs review. Resolve it before sending a new one.',
    senderOff: 'WhatsApp sending is off for this business — the message will wait in the queue.',
    waOff: 'WhatsApp is disconnected — the message waits in the queue until it reconnects.',
    history: 'Message history',
    historyEmpty: 'No messages for this request yet.',
    kinds: { confirm: 'Confirmation', clarify: 'Clarification request', propose_change: 'Change proposal' } as Record<Choice, string>,
    status: { pending: 'Queued', sending: 'Sending…', sent: 'Dispatched', failed: 'Failed', unknown: 'Uncertain' } as Record<string, string>,
    unknownHelp: "Open the customer's chat in your business WhatsApp. If this message shows as sent, mark it dispatched. If not, mark it not sent and resend deliberately.",
    unknownWait: (t: string) => `The sender may still be working. You can save a review after ${t}.`,
    markSent: 'Shows as sent',
    markFailed: 'Not sent',
    confirmSent: "Did you see this message sent in your business WhatsApp? This doesn't confirm it reached the customer's phone.",
    confirmFailed: 'Mark as not sent? It will not be resent automatically.',
    resolved: 'Review saved.',
    resolveConflict: "Can't save yet — sending may still be in progress. Try again shortly.",
    resend: 'Send again',
    failedHelp: 'Not sent (rejected before sending). Safe to send again.',
  },
};

function kindOf(i: Pick<TicketWaIntent, 'action' | 'clarification'>): Choice {
  if (i.action === 'follow_up') return 'propose_change';
  return i.clarification ? 'clarify' : 'confirm';
}

const STATUS_VARIANT: Record<string, StatusBadgeVariant> = { pending: 'blue', sending: 'blue', sent: 'green', failed: 'red', unknown: 'amber' };

// unknown + lease pengirim masih berjalan = attempt sedang berlangsung, bukan
// hasil tidak pasti; setelah lease lewat baru perlu ditinjau staf.
function shownStatus(i: TicketWaIntent, now: number): string {
  return i.status === 'unknown' && i.reconcile_after && Date.parse(i.reconcile_after) > now ? 'sending' : i.status;
}

export function WaMessagesPanel({ ticketId, ticketStatus }: { ticketId: number; ticketStatus?: string | null }) {
  const { t, locale } = useT();
  const c = COPY[locale === 'en' ? 'en' : 'id'];
  const kindLabel = (intent: TicketWaIntent) => intent.idempotency_key?.startsWith('promise:')
    ? (locale === 'en' ? 'Promised answer' : 'Jawaban janji kabar') : c.kinds[kindOf(intent)];
  const fmt = useFmt();
  const id = String(ticketId);

  const [choice, setChoice] = useState<Choice | null>(null);
  const [edits, setEdits] = useState<Partial<Record<Choice, string>>>({});
  const [reviewing, setReviewing] = useState(false);
  const [uncertain, setUncertain] = useState(false);
  const [now, setNow] = useState(() => Date.now());
  const tokenRef = useRef('');

  const confirmDraft = useTicketWaDraft(id, 'confirm');
  const proposeDraft = useTicketWaDraft(id, 'follow_up', '', choice === 'propose_change');
  const list = useTicketWaIntents(id);
  const intents = [...(list.data?.intents ?? [])].sort((a, b) => b.id - a.id);
  const sender = list.data?.sender;
  const create = useCreateTicketWaIntent();
  const resolve = useResolveTicketWaIntent();

  // Antrean hidup: refetch cepat selama ada pengiriman yang belum pasti.
  const hasOpen = intents.some((i) => i.status === 'pending' || i.status === 'unknown');
  const { refetch } = list;
  useEffect(() => {
    if (!hasOpen) return;
    const iv = setInterval(() => { setNow(Date.now()); void refetch(); }, 3000);
    return () => clearInterval(iv);
  }, [hasOpen, refetch]);

  const draft = confirmDraft.data;
  const recipientStatus = draft?.recipient_status ?? (draft?.recipient ? 'number_unverified' : 'missing');
  const canSend = recipientStatus === 'verified' && !draft?.send_blocker;
  const latest = intents[0];
  const latestKind = latest ? kindOf(latest) : null;
  const decision = c.decisions[ticketStatus ?? 'open'] ?? ticketStatus ?? c.decisions.open;
  const confirmSent = intents.some((i) => kindOf(i) === 'confirm' && i.status === 'sent');
  const replyAt = list.data?.customer_last_message_at;
  const sentAt = latest?.updated_at || latest?.created_at;
  const replied = !!(latest && latest.status === 'sent' && replyAt && sentAt && Date.parse(replyAt) > Date.parse(sentAt));
  const awaiting = !!(latest && latest.status === 'sent' && latestKind !== 'confirm' && !latest.idempotency_key?.startsWith('promise:') && replyAt !== undefined && !replied);
  const conversation = draft?.recipient ? draft.recipient.replace(/\D/g, '') : '';

  const reasons = [
    ...(draft?.missing ?? []),
    ...(draft?.hours_state === 'outside' ? ['outside'] : draft?.hours_state === 'unknown' && !(draft?.missing ?? []).length ? ['unknown'] : []),
  ];
  const confirmBlocked = !!draft?.clarification;
  const defaults: Record<Choice, string> = {
    confirm: confirmBlocked ? '' : draft?.message ?? '',
    clarify: draft?.clarify_message ?? (draft?.clarification ? draft.message : ''),
    propose_change: proposeDraft.data?.message ? `${proposeDraft.data.message} ` : '',
  };
  const text = choice ? edits[choice] ?? defaults[choice] : '';
  const proposeEmpty = choice === 'propose_change' && text.trim() === (proposeDraft.data?.message ?? '').trim();
  const active = intents.some((i) => i.status === 'pending' || i.status === 'unknown');

  const pick = (next: Choice) => {
    // LF-067: selama kiriman sebelumnya belum pasti, pilihan dikunci — mengganti
    // pilihan dulu membuang token idempoten sehingga pesan kedua yang
    // bertentangan bisa terkirim. Selesaikan dulu (kirim ulang = intent sama).
    if (uncertain || sendingRef.current) return;
    setChoice(next);
    setReviewing(false);
    setUncertain(false);
    tokenRef.current = '';
  };

  const sendingRef = useRef(false); // klik ganda: state isPending belum ter-render
  const send = async () => {
    if (!choice || create.isPending || sendingRef.current) return;
    sendingRef.current = true;
    if (!tokenRef.current) tokenRef.current = randomUuid();
    try {
      const res = await create.mutateAsync({
        id: ticketId,
        action: choice === 'propose_change' ? 'follow_up' : 'confirm',
        message: text.trim(),
        idempotencyKey: tokenRef.current,
        clarification: choice === 'clarify' ? true : undefined,
      });
      tokenRef.current = '';
      setUncertain(false);
      setReviewing(false);
      setChoice(null);
      setEdits({});
      toast.success(choice === 'confirm' && res?.clarification ? c.queuedClarify : c.queued);
    } catch (e: unknown) {
      const status = (e as { status?: number })?.status;
      if (status === 422 && apiErrorDetail(e).includes('date_passed')) {
        tokenRef.current = '';
        setReviewing(false);
        toast.error(c.datePassed);
        void confirmDraft.refetch();
      } else if (status === 409) {
        tokenRef.current = '';
        toast.error(c.conflict);
        void list.refetch(); // intent lain sudah aktif — tampilkan statusnya
      } else if (status && status >= 400 && status < 500) {
        tokenRef.current = '';
        toast.error(apiErrorMessage(e, t.common.httpError), { description: apiErrorDetail(e) || undefined });
      } else {
        // jaringan/5xx: hasil tidak pasti — token DIPERTAHANKAN agar klik ulang
        // mengenai intent yang sama (idempoten), bukan pesan ganda.
        setUncertain(true);
        toast.error(c.uncertainCreate);
        void list.refetch(); // bila server sempat mencatat, status aktif muncul
      }
    } finally {
      sendingRef.current = false;
    }
  };

  // Kirim ulang intent `failed` (pasti belum terkirim) — token per intent
  // dipertahankan pada hasil tidak pasti (REVIEW-02 R6).
  const resendTokens = useRef<Map<number, string>>(new Map());
  const resendBusy = useRef<Set<number>>(new Set());
  const resend = async (intent: TicketWaIntent) => {
    if (resendBusy.current.has(intent.id) || create.isPending) return;
    resendBusy.current.add(intent.id);
    const token = resendTokens.current.get(intent.id) ?? randomUuid();
    resendTokens.current.set(intent.id, token);
    try {
      await create.mutateAsync({
        id: ticketId,
        action: intent.action === 'follow_up' ? 'follow_up' : 'confirm',
        message: intent.message,
        idempotencyKey: token,
        clarification: intent.clarification || undefined,
      });
      resendTokens.current.delete(intent.id);
      toast.success(c.queued);
    } catch (e: unknown) {
      const status = (e as { status?: number })?.status;
      if (status === 422 && apiErrorDetail(e).includes('date_passed')) {
        resendTokens.current.delete(intent.id);
        toast.error(c.datePassed);
        void confirmDraft.refetch();
      } else if (status === 409) { toast.error(c.conflict); void list.refetch(); }
      else if (status && status >= 400 && status < 500) {
        resendTokens.current.delete(intent.id);
        toast.error(apiErrorMessage(e, t.common.httpError), { description: apiErrorDetail(e) || undefined });
      } else toast.error(c.uncertainCreate);
    } finally {
      resendBusy.current.delete(intent.id);
    }
  };

  const reconcile = async (intent: TicketWaIntent, outcome: 'sent' | 'failed') => {
    if (resolve.isPending || !window.confirm(outcome === 'sent' ? c.confirmSent : c.confirmFailed)) return;
    try {
      await resolve.mutateAsync({ id: ticketId, intentId: intent.id, outcome });
      toast.success(c.resolved);
    } catch (e: unknown) {
      toast.error((e as { status?: number })?.status === 409 ? c.resolveConflict : apiErrorMessage(e, t.common.httpError));
      void refetch();
    }
  };

  const msgState = latest ? shownStatus(latest, now) : 'none';

  return (
    <section className="space-y-4" aria-label={c.title} data-testid="followup-panel">
      <dl className="grid gap-3 rounded-xl border bg-muted/30 p-3 text-sm sm:grid-cols-2">
        <div>
          <dt className="text-xs text-muted-foreground">{c.decision}</dt>
          <dd className="mt-0.5 font-medium" data-testid="followup-decision">{decision}</dd>
        </div>
        <div>
          <dt className="text-xs text-muted-foreground">{c.message}</dt>
          <dd className="mt-0.5 font-medium" data-testid="followup-message-status">
            {list.isPending ? '…' : list.isError ? '—' : (latest ? `${kindLabel(latest)}: ` : '') + c.msg[msgState]}
          </dd>
        </div>
        {ticketStatus === 'confirmed' && !confirmSent && <p className="text-xs text-warning sm:col-span-2" data-testid="wa-confirmed-not-sent">{c.confirmedNotSent}</p>}
        {(awaiting || replied || (latest?.status === 'sent' && latestKind !== 'confirm' && replyAt === undefined)) && (
          <p className="flex flex-wrap items-center gap-x-2 text-xs sm:col-span-2" data-testid={replied ? 'wa-customer-replied' : 'wa-awaiting-customer'}>
            {replied ? <CheckCircle2 className="size-3.5 text-brand" aria-hidden /> : <Clock className="size-3.5 text-muted-foreground" aria-hidden />}
            <span>{replied ? c.replied(fmt.dateTime(replyAt)) : awaiting ? c.awaiting(fmt.dateTime(sentAt)) : c.replyUnknown}</span>
            {conversation && (replied || awaiting) && <Link className="font-medium text-primary underline underline-offset-4" href={`/inbox?c=${conversation}`}>{c.openInbox}</Link>}
          </p>
        )}
      </dl>

      {confirmDraft.isPending ? (
        <p role="status" className="text-sm text-muted-foreground">{c.checking}</p>
      ) : confirmDraft.isError ? (
        <div role="alert" className="text-sm">
          <p>{c.draftError} <span className="text-muted-foreground">{apiErrorMessage(confirmDraft.error, t.common.httpError)}</span></p>
          <Button variant="outline" className="mt-2 min-h-11" onClick={() => confirmDraft.refetch()}>{c.retry}</Button>
        </div>
      ) : !canSend ? (
        <div className="space-y-3 rounded-xl border border-warning-solid/30 bg-warning-soft p-3 text-sm" data-testid="wa-recipient-blocked">
          <p className="flex items-center gap-2 font-medium text-warning"><AlertTriangle className="size-4" aria-hidden />{c.blockedTitle}</p>
          <p>{recipientStatus === 'label_only' ? c.blocked.label_only(draft?.recipient_label ?? '') : recipientStatus === 'number_unverified' ? c.blocked.number_unverified(draft?.recipient ?? '') : c.blocked.missing}</p>
          <p className="text-muted-foreground">{c.blockedSteps}</p>
          <div className="rounded-lg bg-background"><ManualCallFollowups ticketId={ticketId} /></div>
        </div>
      ) : (
        <div className="space-y-3">
          <p className="text-sm">
            <span className="text-muted-foreground">{c.to}: </span>
            <span className="font-medium tabular-nums" data-testid="wa-recipient">{draft?.recipient}</span>
            <span className="text-muted-foreground"> · {c.verified}</span>
          </p>
          {sender && !sender.enabled && <p className="text-xs text-warning" data-testid="wa-sender-disabled">{c.senderOff}</p>}
          {draft?.send_blocker === 'official_window_closed' && <p className="text-xs text-warning">{locale === 'en' ? 'The 24-hour WhatsApp service window has ended.' : 'Jendela layanan WhatsApp 24 jam sudah berakhir.'}</p>}
          {sender?.enabled && !['logged_in','official'].includes(sender.wa_status) && <p className="text-xs text-warning">{c.waOff}</p>}
          {active ? (
            <p className="rounded-lg bg-muted px-3 py-2 text-sm">{c.activeBlock}</p>
          ) : (
            <fieldset className="space-y-2">
              <legend className="mb-2 text-sm font-medium">{c.choose}</legend>
              <div className="grid gap-2 sm:grid-cols-3">
                {(['confirm', 'clarify', 'propose_change'] as Choice[]).map((option) => {
                  const disabled = (option === 'confirm' && confirmBlocked) || uncertain || create.isPending;
                  return (
                    <button
                      key={option}
                      type="button"
                      aria-pressed={choice === option}
                      disabled={disabled}
                      onClick={() => pick(option)}
                      data-testid={`wa-choice-${option}`}
                      className={`min-h-11 rounded-lg border px-3 py-2 text-left text-sm font-medium transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring disabled:cursor-not-allowed disabled:opacity-50 ${choice === option ? 'border-primary bg-success-soft text-brand-strong' : 'bg-background hover:bg-accent'}`}
                    >
                      {c.choices[option].label}
                    </button>
                  );
                })}
              </div>
              {confirmBlocked && (
                <p className="text-xs text-warning" data-testid="wa-clarification">{c.cannotConfirm} {reasons.map((r) => c.reasons[r] ?? r).join(', ')}.</p>
              )}
              {choice && <p className="text-xs text-muted-foreground">{c.choices[choice].hint}</p>}
            </fieldset>
          )}

          {choice && !active && !reviewing && (
            <div className="space-y-2">
              <label htmlFor={`wa-message-${ticketId}`} className="text-sm font-medium">{c.messageLabel}</label>
              <Textarea
                id={`wa-message-${ticketId}`}
                value={text}
                rows={5}
                className="text-base sm:text-sm"
                data-testid="wa-message"
                onChange={(e) => { setEdits({ ...edits, [choice]: e.target.value }); tokenRef.current = ''; setUncertain(false); }}
              />
              <p className="text-xs text-muted-foreground">{choice === 'propose_change' ? c.proposeHelp : c.messageHelp}</p>
              {choice !== 'confirm' && <MessageTemplates onUse={(body) => { setEdits({ ...edits, [choice]: body }); tokenRef.current = ''; }} />}
              <Button className="min-h-11 w-full sm:w-auto" disabled={!text.trim() || proposeEmpty || (choice === 'propose_change' && proposeDraft.isPending)} onClick={() => setReviewing(true)} data-testid="wa-review">
                {c.review}
              </Button>
            </div>
          )}

          {choice && !active && reviewing && (
            <div className="space-y-3 rounded-xl border p-3" data-testid="wa-review-panel">
              <p className="font-medium">{c.reviewTitle}</p>
              <p className="text-sm"><span className="text-muted-foreground">{c.to}: </span><span className="font-medium tabular-nums">{draft?.recipient}</span></p>
              <p className="whitespace-pre-wrap break-words rounded-lg bg-muted/50 p-3 text-sm">{text.trim()}</p>
              <p className="text-xs text-muted-foreground">{c.choices[choice].hint} {c.reviewNote}</p>
              {uncertain && <p role="alert" className="text-xs text-warning">{c.uncertainCreate}</p>}
              <div className="flex flex-wrap gap-2">
                <Button className="min-h-11" onClick={send} loading={create.isPending} disabled={create.isPending} data-testid="wa-send">
                  <MessageCircle aria-hidden />{create.isPending ? c.sending : c.send[choice]}
                </Button>
                <Button variant="outline" className="min-h-11" disabled={create.isPending} onClick={() => setReviewing(false)}>{c.back}</Button>
              </div>
            </div>
          )}
        </div>
      )}

      <div className="space-y-2">
        <h3 className="text-sm font-medium">{c.history}</h3>
        {list.isError ? (
          <div role="alert" className="text-sm" data-testid="wa-list-error">
            <p>{apiErrorMessage(list.error, t.common.httpError)}</p>
            <Button variant="outline" className="mt-2 min-h-11" onClick={() => refetch()}>{c.retry}</Button>
          </div>
        ) : list.isPending ? (
          <p className="text-sm text-muted-foreground">…</p>
        ) : intents.length === 0 ? (
          <p className="text-sm text-muted-foreground">{c.historyEmpty}</p>
        ) : (
          <ul className="space-y-2">
            {intents.map((i) => {
              const wait = i.status === 'unknown' && i.reconcile_after && Date.parse(i.reconcile_after) > now;
              return (
                <li key={i.id} className="space-y-2 rounded-lg border px-3 py-2" data-testid={`wa-intent-${i.id}`}>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-sm font-medium">{kindLabel(i)}</span>
                    <StatusBadge variant={STATUS_VARIANT[shownStatus(i, now)] ?? 'gray'}>{c.status[shownStatus(i, now)] ?? i.status}</StatusBadge>
                  </div>
                  <p className="line-clamp-3 whitespace-pre-wrap break-words text-sm text-muted-foreground">{i.message}</p>
                  <p className="text-xs text-muted-foreground">{fmt.dateTime(i.created_at)}</p>
                  {i.status === 'unknown' && (
                    <div className="space-y-2">
                      <p className="text-xs text-warning">{wait ? c.unknownWait(fmt.time(i.reconcile_after)) : c.unknownHelp}</p>
                      <div className="flex flex-wrap gap-2">
                        <Button size="sm" variant="outline" className="min-h-11" disabled={!!wait || resolve.isPending} onClick={() => reconcile(i, 'sent')} data-testid={`wa-resolve-sent-${i.id}`}>{c.markSent}</Button>
                        <Button size="sm" variant="outline" className="min-h-11" disabled={!!wait || resolve.isPending} onClick={() => reconcile(i, 'failed')} data-testid={`wa-resolve-failed-${i.id}`}>{c.markFailed}</Button>
                      </div>
                    </div>
                  )}
                  {i.status === 'failed' && !i.idempotency_key?.startsWith('promise:') && i === latest && canSend && (
                    <div className="space-y-1">
                      <p className="text-xs text-muted-foreground">{c.failedHelp}</p>
                      <Button size="sm" variant="outline" className="min-h-11" onClick={() => resend(i)} disabled={create.isPending || active} data-testid={`wa-resend-${i.id}`}>{c.resend}</Button>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </section>
  );
}

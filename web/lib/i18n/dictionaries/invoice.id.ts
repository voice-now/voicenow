/** Kamus invoice/kwitansi — ID adalah sumber copy; tipe di file ini dijaga parity-nya oleh invoice.en.ts. */
export type InvoiceDict = {
  /** Judul dokumen belum lunas; dokumen lunas memakai receiptTitle. */
  title: string;
  receiptTitle: string;
  back: string;
  download: string;
  downloadHint: string;
  loading: string;
  loadError: string;
  notFoundTitle: string;
  notFoundDesc: string;
  number: string;
  issuedAt: string;
  paidAt: string;
  provider: string;
  reference: string;
  customer: string;
  /** key = nilai invoices.status */
  status: { paid: string; pending: string; failed: string; expired: string };
  item: { subscription: string; plan: string; topup: string };
  /** key = nilai invoices.billing_cycle */
  cycle: { monthly: string; annual: string };
  quotaPerCycle: string;
  minutes: string;
  validity: string;
  colDescription: string;
  colAmount: string;
  subtotal: string;
  discount: string;
  total: string;
  totalPaid: string;
  notTaxInvoice: string;
  help: string;
  /** Tautan per baris di Riwayat tagihan. */
  view: string;
  viewAria: string;
  /** Tagihan: server menolak invoice baru — 503 {code:'prelaunch'} selama pendaftaran ditutup,
   *  409 {code:'no_slot'} selama bisnis masih draft (belum ada slot WhatsApp). */
  gate: { prelaunch: string; noSlot: string };
};

export const invoiceId: InvoiceDict = {
  title: 'Invoice',
  receiptTitle: 'Kwitansi',
  back: 'Kembali ke Tagihan',
  download: 'Unduh PDF',
  downloadHint: 'Di jendela cetak, pilih “Simpan sebagai PDF”.',
  loading: 'Memuat invoice…',
  loadError: 'Invoice tidak dapat dimuat. Periksa koneksi Anda dan coba lagi.',
  notFoundTitle: 'Invoice tidak ditemukan',
  notFoundDesc: 'Invoice ini tidak ada atau bukan milik bisnis Anda. Lihat daftar invoice Anda di Riwayat tagihan.',
  number: 'Nomor',
  issuedAt: 'Tanggal terbit',
  paidAt: 'Tanggal bayar',
  provider: 'Penyedia pembayaran',
  reference: 'Referensi pembayaran',
  customer: 'Pelanggan',
  status: { paid: 'Lunas', pending: 'Menunggu pembayaran', failed: 'Gagal', expired: 'Kedaluwarsa' },
  item: { subscription: 'Langganan Voice Now', plan: 'Paket {plan}', topup: 'Menit tambahan Voice Now' },
  cycle: { monthly: 'Bulanan', annual: 'Tahunan' },
  quotaPerCycle: '{n} menit per 30 hari',
  minutes: '{n} menit',
  validity: 'berlaku {n} hari',
  colDescription: 'Deskripsi',
  colAmount: 'Jumlah',
  subtotal: 'Subtotal',
  discount: 'Diskon',
  total: 'Total',
  totalPaid: 'Total dibayar',
  notTaxInvoice: 'Dokumen ini bukan faktur pajak.',
  help: 'Pertanyaan tentang dokumen ini? Hubungi {email}.',
  view: 'Lihat',
  viewAria: 'Lihat invoice {number}',
  gate: {
    prelaunch: 'Pembelian paket dan menit tambahan belum dibuka — Voice Now sedang dalam persiapan peluncuran.',
    noSlot: 'Hubungkan WhatsApp dulu — pembayaran dibuka setelah agen aktif.',
  },
};

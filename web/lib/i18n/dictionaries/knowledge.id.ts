/** Kamus knowledge — ID adalah sumber copy; tipe di file ini yang dijaga parity-nya oleh knowledge.en.ts. */
export type KnowledgeDict = {
  title: string;
  subtitle: string;
  hours: {
    title: string;
    label: string;
    placeholder: string;
    hint: string;
    servicesLabel: string;
    servicesPlaceholder: string;
    servicesHint: string;
    save: string;
    saving: string;
    saved: string;
    error: string;
  };
  docs: {
    title: string;
    untitled: string;
    emptyTitle: string;
    emptyBody: string;
    failedHint: string;
    deleteLabel: string;
    /** Jumlah dokumen/URL aktif; operator tidak menjual batas ini sebagai paket. */
    count: string;
  };
  status: { processing: string; ready: string; failed: string };
  /** Key = nilai source_type backend (rag_documents). */
  source: { file: string; url: string; paste: string };
  add: {
    cta: string;
    title: string;
    desc: string;
    methodLabel: string;
    titleLabel: string;
    titlePlaceholder: string;
    fileDrop: string;
    fileHint: string;
    urlLabel: string;
    urlPlaceholder: string;
    urlHint: string;
    pasteLabel: string;
    pastePlaceholder: string;
    submit: string;
    processing: string;
    done: string;
    needFile: string;
    needUrl: string;
    needText: string;
    errTooLarge: string;
    errType: string;
    errUnreadable: string;
    errUrl: string;
    errUncertain: string;
  };
  del: { title: string; desc: string; done: string };
  ask: {
    title: string;
    desc: string;
    label: string;
    placeholder: string;
    submit: string;
    found: string;
    none: string;
    needDocs: string;
  };
};

export const knowledgeId: KnowledgeDict = {
  title: 'Basis Pengetahuan',
  subtitle: 'Jam, layanan, dan dokumen jawaban agen.',
  hours: {
    title: 'Jam dan layanan',
    label: 'Jam layanan',
    placeholder: 'Setiap hari 10.00–22.00',
    hint: 'Dipakai agen untuk menjawab pertanyaan jam buka.',
    servicesLabel: 'Layanan',
    servicesPlaceholder: 'Reservasi, antar-jemput bandara',
    servicesHint: 'Pisahkan dengan koma.',
    save: 'Simpan jam dan layanan',
    saving: 'Menyimpan…',
    saved: 'Jam dan layanan tersimpan.',
    error: 'Jam dan layanan belum bisa disimpan. Coba lagi.',
  },
  docs: {
    title: 'Dokumen',
    untitled: 'Dokumen tanpa judul',
    emptyTitle: 'Belum ada dokumen',
    emptyBody: 'Tambahkan menu, harga, atau aturan.',
    failedHint: 'Tidak terbaca. Hapus lalu unggah ulang.',
    deleteLabel: 'Hapus {title}',
    count: '{used} dokumen/URL aktif.',
  },
  status: { processing: 'Diproses', ready: 'Siap', failed: 'Gagal' },
  source: { file: 'File', url: 'Tautan', paste: 'Teks' },
  add: {
    cta: 'Tambah dokumen',
    title: 'Tambah dokumen',
    desc: 'Unggah file, tempel tautan, atau tulis teks.',
    methodLabel: 'Cara menambahkan dokumen',
    titleLabel: 'Judul (opsional)',
    titlePlaceholder: 'Contoh: Menu dan harga',
    fileDrop: 'Seret file ke sini atau klik untuk memilih',
    fileHint: 'PDF, DOCX, TXT, MD, atau HTML · maksimal 10 MB',
    urlLabel: 'Alamat halaman',
    urlPlaceholder: 'https://contoh.id/menu',
    urlHint: 'Dibaca sekali. Tambah ulang jika berubah.',
    pasteLabel: 'Informasi untuk pelanggan',
    pastePlaceholder: 'Contoh: Pemesanan dapat dicatat lewat telepon. Tim kami yang mengonfirmasi.',
    submit: 'Tambahkan',
    processing: 'Diproses di latar belakang.',
    done: '“{title}” siap dipakai agen.',
    needFile: 'Pilih file yang berisi informasi.',
    needUrl: 'Masukkan alamat lengkap yang diawali https://',
    needText: 'Tulis informasinya terlebih dahulu.',
    errTooLarge: 'Ukuran file lebih dari 10 MB. Pilih file yang lebih kecil.',
    errType: 'Jenis file tidak didukung. Gunakan PDF, DOCX, TXT, MD, atau HTML.',
    errUnreadable:
      'Teks tidak terbaca. Unggah PDF/DOCX teks atau tempel.',
    errUrl: 'Halaman tidak terbuka. Cek URL atau tempel teks.',
    errUncertain: 'Simpan belum pasti. Cek daftar dulu.',
  },
  del: {
    title: 'Hapus dokumen?',
    desc: 'Hapus “{title}”? Agen berhenti memakainya.',
    done: 'Dokumen dihapus.',
  },
  ask: {
    title: 'Coba tanya',
    desc: 'Menampilkan bagian dokumen yang cocok (bukan jawaban akhir agen).',
    label: 'Pertanyaan pelanggan',
    placeholder: 'Contoh: Jam berapa buka hari Minggu?',
    submit: 'Cari di dokumen',
    found: 'Bagian dokumen yang paling sesuai',
    none: 'Tidak ada bagian dokumen cocok.',
    needDocs: 'Tambahkan dokumen dulu untuk mencoba.',
  },
};

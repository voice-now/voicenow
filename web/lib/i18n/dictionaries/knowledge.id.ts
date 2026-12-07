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
    /** D-24 — batas dokumen/URL per paket (Starter 5 · Pro 20 · Bisnis lanjutan). */
    limit: string;
    limitAdvanced: string;
    limitReached: string;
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
  subtitle: 'Agen memakai jam, layanan, dan dokumen ini untuk menjawab pertanyaan pelanggan.',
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
    emptyBody: 'Tambahkan menu, daftar harga, atau aturan layanan agar agen bisa menjawab pertanyaan pelanggan.',
    failedHint: 'Agen belum bisa memakai isinya. Hapus, lalu tambahkan lagi bila perlu.',
    deleteLabel: 'Hapus {title}',
    limit: '{used} dari {limit} dokumen/URL untuk paket Anda.',
    limitAdvanced: '{used} dokumen/URL. Paket Bisnis memakai knowledge base lanjutan tanpa batas angka ini.',
    limitReached: 'Batas dokumen paket Anda tercapai. Hapus dokumen lama atau naik paket untuk menambah.',
  },
  status: { processing: 'Diproses', ready: 'Siap', failed: 'Gagal' },
  source: { file: 'File', url: 'Tautan', paste: 'Teks' },
  add: {
    cta: 'Tambah dokumen',
    title: 'Tambah dokumen',
    desc: 'Pilih satu cara: unggah file, tempel tautan halaman, atau tulis teks.',
    methodLabel: 'Cara menambahkan dokumen',
    titleLabel: 'Judul (opsional)',
    titlePlaceholder: 'Contoh: Menu dan harga',
    fileDrop: 'Seret file ke sini atau klik untuk memilih',
    fileHint: 'PDF, DOCX, TXT, MD, atau HTML · maksimal 10 MB',
    urlLabel: 'Alamat halaman',
    urlPlaceholder: 'https://contoh.id/menu',
    urlHint: 'Isi halaman dibaca sekali saat ditambahkan. Jika halaman berubah, tambahkan lagi.',
    pasteLabel: 'Informasi untuk pelanggan',
    pastePlaceholder: 'Contoh: Pemesanan dapat dicatat lewat telepon. Tim kami yang mengonfirmasi.',
    submit: 'Tambahkan',
    processing: 'Dokumen sedang diproses. Jendela ini boleh ditutup, prosesnya tetap berjalan.',
    done: '“{title}” siap dipakai agen.',
    needFile: 'Pilih file yang berisi informasi.',
    needUrl: 'Masukkan alamat lengkap yang diawali https://',
    needText: 'Tulis informasinya terlebih dahulu.',
    errTooLarge: 'Ukuran file lebih dari 10 MB. Pilih file yang lebih kecil.',
    errType: 'Jenis file tidak didukung. Gunakan PDF, DOCX, TXT, MD, atau HTML.',
    errUnreadable:
      'Teksnya tidak terbaca, kemungkinan berupa hasil pindaian atau gambar. Unggah PDF berbasis teks atau DOCX, atau tempel isinya di tab Teks.',
    errUrl: 'Halaman tidak dapat dibuka. Periksa alamatnya, atau salin isinya ke tab Teks.',
    errUncertain: 'Dokumen mungkin tidak tersimpan lengkap. Periksa daftar dokumen sebelum mencoba lagi.',
  },
  del: {
    title: 'Hapus dokumen?',
    desc: 'Dokumen “{title}” akan dihapus. Agen tidak lagi memakai isinya untuk menjawab pelanggan.',
    done: 'Dokumen dihapus.',
  },
  ask: {
    title: 'Coba tanya',
    desc: 'Lihat bagian dokumen yang paling sesuai dengan pertanyaan pelanggan. Ini bukan jawaban akhir agen.',
    label: 'Pertanyaan pelanggan',
    placeholder: 'Contoh: Jam berapa buka hari Minggu?',
    submit: 'Cari di dokumen',
    found: 'Bagian dokumen yang paling sesuai',
    none: 'Belum ada bagian dokumen yang cocok. Tambahkan dokumen yang berisi jawabannya.',
    needDocs: 'Tambahkan dokumen dulu untuk mencoba.',
  },
};

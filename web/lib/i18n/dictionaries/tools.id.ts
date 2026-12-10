/**
 * Kamus halaman Alat (Run 4b) — bahasa Indonesia sebagai sumber bentuk.
 * `tools.en.ts` wajib memenuhi tipe ini, jadi satu kunci tidak bisa tertinggal.
 */
export type ToolsDict = {
  title: string;
  activeCount: string;
  activeCountOne: string;
  addTool: string;
  tabs: { label: string; tools: string; mcp: string; system: string };
  table: {
    name: string;
    type: string;
    creator: string;
    updated: string;
    creatorYou: string;
    open: string;
  };
  empty: { title: string };
  state: { loading: string; loadFailed: string; retry: string };
  status: { disabled: string };
  editor: {
    createTitle: string;
    editTitle: string;
    name: string;
    nameHint: string;
    description: string;
    descriptionHint: string;
    method: string;
    url: string;
    urlHint: string;
    headers: string;
    headersHint: string;
    headerName: string;
    headerValue: string;
    addHeader: string;
    removeHeader: string;
    enabled: string;
    enabledHint: string;
    save: string;
    saving: string;
    cancel: string;
    close: string;
    delete: string;
    deleting: string;
    deleteConfirm: string;
    counter: string;
  };
  errors: {
    name: string;
    description: string;
    url: string;
    headers: string;
    headerName: string;
    headerDuplicate: string;
    duplicate: string;
    save: string;
    remove: string;
  };
  notBuilt: {
    badge: string;
    mcpTitle: string;
    mcpBody: string;
    mcpLink: string;
    systemTitle: string;
    systemBody: string;
    systemLink: string;
  };
  toast: { created: string; saved: string; deleted: string };
};

export const toolsId: ToolsDict = {
  title: 'Alat',
  activeCount: '{n} alat aktif',
  activeCountOne: '{n} alat aktif',
  addTool: 'Tambah alat',
  tabs: { label: 'Jenis alat', tools: 'Alat', mcp: 'MCP', system: 'Alat sistem' },
  table: {
    name: 'Nama',
    type: 'Jenis',
    creator: 'Pembuat',
    updated: 'Diubah',
    creatorYou: 'Anda',
    open: 'Buka {name}',
  },
  empty: { title: 'Belum ada alat' },
  state: {
    loading: 'Memuat alat…',
    loadFailed: 'Daftar alat tidak bisa dimuat.',
    retry: 'Muat ulang',
  },
  status: { disabled: 'Nonaktif' },
  editor: {
    createTitle: 'Alat baru',
    editTitle: 'Ubah alat',
    name: 'Nama',
    nameHint: 'Huruf kecil, angka, dan garis bawah. Dipakai agen untuk memanggil alat ini.',
    description: 'Deskripsi',
    descriptionHint: 'Apa yang dibaca agen untuk memutuskan kapan alat ini dipanggil.',
    method: 'Metode',
    url: 'Alamat',
    urlHint: 'Alamat http atau https yang menerima panggilan alat.',
    headers: 'Header',
    headersHint: 'Dikirim pada setiap panggilan. Nilainya tersembunyi di formulir.',
    headerName: 'Nama header',
    headerValue: 'Nilai',
    addHeader: 'Tambah header',
    removeHeader: 'Hapus header {name}',
    enabled: 'Aktif',
    enabledHint: 'Alat nonaktif tetap tersimpan tetapi tidak dipanggil agen.',
    save: 'Simpan',
    saving: 'Menyimpan…',
    cancel: 'Batal',
    close: 'Tutup panel',
    delete: 'Hapus alat',
    deleting: 'Menghapus…',
    deleteConfirm: 'Hapus alat ini? Tindakan ini tidak bisa dibatalkan.',
    counter: '{n}/280',
  },
  errors: {
    name: 'Pakai 2–41 huruf kecil, angka, atau garis bawah, dimulai dengan huruf.',
    description: 'Tulis 1–280 karakter.',
    url: 'Pakai alamat yang diawali http:// atau https://.',
    headers: 'Nama dan nilai header harus berupa teks.',
    headerName: 'Setiap header butuh nama.',
    headerDuplicate: 'Nama header tidak boleh berulang.',
    duplicate: 'Nama ini sudah dipakai alat lain.',
    save: 'Alat tidak bisa disimpan.',
    remove: 'Alat tidak bisa dihapus.',
  },
  notBuilt: {
    badge: 'Belum dibuat',
    mcpTitle: 'Server MCP belum ada di halaman ini',
    mcpBody:
      'Build ini menyajikan endpoint MCP untuk token agen, tetapi belum punya daftar server MCP yang bisa diatur dari sini.',
    mcpLink: 'Atur token agen di Pengaturan',
    systemTitle: 'Alat sistem belum ada di halaman ini',
    systemBody:
      'Tindakan bawaan agen (serah terima, catat data, kirim kabar) diatur di Alur agen, bukan di sini.',
    systemLink: 'Buka Alur agen',
  },
  toast: {
    created: 'Alat ditambahkan.',
    saved: 'Alat disimpan.',
    deleted: 'Alat dihapus.',
  },
};

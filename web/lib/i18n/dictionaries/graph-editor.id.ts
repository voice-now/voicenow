/**
 * Kamus graphEditor — ID adalah sumber copy; tipe di file ini dijaga parity-nya
 * oleh graph-editor.en.ts. Setiap string yang tampil di editor graf ada di sini.
 */
import type { CaptureKind, ComparisonOp, TimeoutUnit } from '@/lib/flow/graph-types';

export type GraphEditorDict = {
  back: string;
  tab: string;
  title: string;
  subtitle: string;
  sourceGraph: string;
  sourceSteps: string;
  save: string;
  saving: string;
  saved: string;
  reload: string;
  tabs: {
    label: string;
    general: string;
    knowledge: string;
    tests: string;
    edges: string;
  };
  nodeTypes: Record<
    'start' | 'say' | 'wait' | 'prompt_agent' | 'tool' | 'update_state' | 'handoff' | 'end',
    string
  >;
  nodeHints: Record<
    'start' | 'say' | 'wait' | 'prompt_agent' | 'tool' | 'update_state' | 'handoff' | 'end',
    string
  >;
  nodeList: {
    title: string;
    meta: string;
    empty: string;
    moveFirst: string;
    duplicate: string;
    remove: string;
  };
  palette: { label: string; menu: string };
  canvas: {
    label: string;
    zoomIn: string;
    zoomOut: string;
    fit: string;
    undo: string;
    redo: string;
    edgeLabels: {
      always: string;
      ifSentence: string;
      ifExpression: string;
      and: string;
      or: string;
      not: string;
      ops: Record<ComparisonOp, string>;
    };
  };
  inspector: {
    label: string;
    separator: string;
    duplicate: string;
    remove: string;
    knowledge: { title: string; body: string };
    tests: { title: string; body: string };
  };
  problems: {
    title: string;
    none: string;
    count: string;
    hint: string;
    graph: string;
    node: string;
  };
  toolbar: { validationIdle: string; validationClean: string; validationFailed: string };
  reasons: {
    missing: string;
    multiple_outgoing: string;
    terminal_with_incoming: string;
    not_in_chain: string;
    start_node: string;
    default_edge_once: string;
    default_edge_last: string;
  };
  form: {
    title: string;
    noSelection: string;
    noSelectionHint: string;
    idHint: string;
    start: { hint: string };
    say: {
      message: string;
      messagePrompt: string;
      hint: string;
      promptHint: string;
      placeholder: string;
      promptPlaceholder: string;
      mode: { label: string; literal: string; prompt: string; promptUnavailable: string };
      channel: string;
      customer: string;
      team: string;
      wait: string;
      waitHint: string;
    };
    variables: {
      trigger: string;
      title: string;
      hint: string;
      empty: string;
      emptyHint: string;
      insert: string;
    };
    prompt: { prompt: string; hint: string; placeholder: string };
    capture: {
      title: string;
      add: string;
      hint: string;
      empty: string;
      row: string;
      key: string;
      kind: string;
      kinds: Record<CaptureKind, string>;
      label: string;
      ask: string;
      required: string;
      options: string;
      optionsHint: string;
      remove: string;
    };
    tool: {
      tool: string;
      hint: string;
      placeholder: string;
      arguments: string;
      addArgument: string;
      argumentsHint: string;
      noArguments: string;
      argKey: string;
      argValue: string;
      removeArgument: string;
      resultKey: string;
      onError: string;
      continue: string;
      stop: string;
    };
    handoff: { reason: string; reasonPlaceholder: string; summary: string; summaryHint: string };
    update: { title: string; hint: string; key: string; expr: string; add: string; remove: string };
    wait: {
      title: string;
      hint: string;
      amount: string;
      unit: string;
      units: Record<TimeoutUnit, string>;
      target: string;
      targetPlaceholder: string;
      remove: string;
    };
    end: { outcome: string; hint: string; placeholder: string };
  };
  edges: {
    title: string;
    meta: string;
    add: string;
    empty: string;
    endNode: string;
    orderHint: string;
    target: string;
    defaultBadge: string;
    condition: string;
    up: string;
    down: string;
    edit: string;
    remove: string;
    defaultNote: string;
    raw: string;
    rawHint: string;
    editAsBuilder: string;
    cancel: string;
    apply: string;
    unconditional: string;
    llm: string;
    expression: string;
    sentence: string;
    sentencePlaceholder: string;
    joiner: string;
    all: string;
    any: string;
    not: string;
    variable: string;
    variablePlaceholder: string;
    operator: string;
    value: string;
    valuePlaceholder: string;
    addRow: string;
    removeRow: string;
    preview: string;
    ops: Record<ComparisonOp, string>;
  };
  validation: { failedSave: string };
  migration: {
    title: string;
    body: string;
    decisions: string;
    apply: string;
    applying: string;
    confirmTitle: string;
    confirmBody: string;
    cancel: string;
    confirm: string;
    applied: string;
    alreadyGraph: string;
  };
  templates: {
    title: string;
    body: string;
    use: string;
    picked: string;
    names: Record<'receptionist' | 'support' | 'sales' | 'blank', string>;
    descriptions: Record<'receptionist' | 'support' | 'sales' | 'blank', string>;
  };
};

export const graphEditorId: GraphEditorDict = {
  back: 'Alur',
  tab: 'Editor graf',
  title: 'Editor graf',
  subtitle:
    'Susun percakapan sebagai graf: setiap node punya satu pekerjaan, dan setiap edge menentukan ke mana percakapan berlanjut.',
  sourceGraph: 'Tersimpan sebagai graf',
  sourceSteps: 'Masih format langkah lama',
  save: 'Simpan',
  saving: 'Menyimpan…',
  saved: 'Graf tersimpan.',
  reload: 'Muat ulang',
  tabs: {
    label: 'Tab inspektur node',
    general: 'Umum',
    knowledge: 'Pengetahuan',
    tests: 'Tes',
    edges: 'Edge',
  },
  nodeTypes: {
    start: 'Mulai',
    say: 'Ucapan',
    wait: 'Tunggu',
    prompt_agent: 'Prompt agen',
    tool: 'Alat',
    update_state: 'Ubah state',
    handoff: 'Serah ke tim',
    end: 'Selesai',
  },
  nodeHints: {
    start: 'Titik masuk percakapan.',
    say: 'Satu pesan yang diucapkan agen.',
    wait: 'Jeda dengan batas waktu.',
    prompt_agent: 'Agen menyusun balasan dengan instruksi tambahan.',
    tool: 'Memanggil alat dari registri.',
    update_state: 'Menyimpan nilai ke variabel.',
    handoff: 'Percakapan diserahkan ke staf.',
    end: 'Percakapan selesai.',
  },
  nodeList: {
    title: 'Node',
    meta: '{n} node',
    empty: 'Belum ada node.',
    moveFirst: 'Pindahkan ke awal rantai',
    duplicate: 'Duplikat',
    remove: 'Hapus',
  },
  palette: {
    label: 'Tambah node setelah {id}',
    menu: 'Jenis node',
  },
  canvas: {
    label: 'Kanvas alur',
    zoomIn: 'Perbesar',
    zoomOut: 'Perkecil',
    fit: 'Muatkan seluruh graf',
    undo: 'Batalkan',
    redo: 'Ulangi',
    edgeLabels: {
      always: 'Selalu',
      ifSentence: 'Jika {text}',
      ifExpression: 'jika {text}',
      and: 'dan',
      or: 'atau',
      not: 'bukan',
      ops: { eq: '=', neq: '≠', gte: '≥', lte: '≤', has: 'mengandung' },
    },
  },
  inspector: {
    label: 'Inspektur node',
    separator: '·',
    duplicate: 'Duplikat node',
    remove: 'Hapus node',
    knowledge: {
      title: 'Basis pengetahuan belum dibuat',
      body: 'Mesin ini belum punya lampiran basis pengetahuan untuk graf, jadi tidak ada yang bisa diisi di sini. Tidak ada yang disimpan atau dibaca agen dari tab ini.',
    },
    tests: {
      title: 'Tes belum dibuat',
      body: 'Belum ada penjalan tes untuk graf ini. Tab ini tidak berpura-pura menyediakannya.',
    },
  },
  problems: {
    title: 'Masalah',
    none: 'Tidak ada masalah',
    count: '{n} masalah',
    hint: 'Dari validasi server pada penyimpanan terakhir. Perbaiki isian bertanda lalu simpan lagi.',
    graph: 'Seluruh graf',
    node: '{id} · {n}',
  },
  toolbar: {
    validationIdle: 'Validasi server berjalan saat Anda menyimpan.',
    validationClean: 'Server menerima penyimpanan terakhir.',
    validationFailed: 'Server menolak penyimpanan terakhir; tidak ada yang disimpan.',
  },
  reasons: {
    missing: 'Node atau edge itu sudah tidak ada. Muat ulang halaman.',
    multiple_outgoing:
      'Node ini punya lebih dari satu edge keluar, jadi menghapusnya akan membuat percakapan buntu. Hapus atau arahkan ulang edge-nya dulu.',
    terminal_with_incoming:
      'Node ini tidak punya edge keluar, tetapi node lain menunjuk ke sini. Sambungkan node itu dulu sebelum menghapus.',
    not_in_chain: 'Node ini bukan bagian dari rantai lurus, jadi belum bisa dipindahkan.',
    start_node: 'Node mulai tidak bisa dihapus.',
    default_edge_once: 'Satu node hanya boleh punya satu edge bawaan (tanpa syarat).',
    default_edge_last: 'Edge bawaan harus tetap di urutan terakhir.',
  },
  form: {
    title: 'Detail node',
    noSelection: 'Pilih node',
    noSelectionHint: 'Pilih satu node di kiri untuk menyunting isinya.',
    idHint:
      'Id node dipakai mesin untuk menyimpan posisi percakapan. Ganti dengan menghapus lalu menambah node baru; edge yang menunjuk ke sini ikut disambungkan ulang.',
    start: { hint: 'Node mulai tidak punya isian. Percakapan selalu dimulai dari sini.' },
    say: {
      message: 'Pesan literal',
      messagePrompt: 'Prompt',
      hint: '',
      promptHint:
        'Mesin belum menjalankan pesan say mode prompt; menyimpan dokumen ini akan ditolak sampai mode itu tersedia.',
      placeholder: 'Masukkan pesan persis yang akan diucapkan agen',
      promptPlaceholder: 'Jelaskan bagaimana agen seharusnya menjawab',
      mode: {
        label: 'Mode pesan',
        literal: 'Literal',
        prompt: 'Prompt',
        promptUnavailable:
          'Belum tersedia.',
      },
      channel: 'Penerima',
      customer: 'Pelanggan',
      team: 'Tim (notifikasi)',
      wait: 'Tunggu jawaban pelanggan',
      waitHint: 'Jika aktif, percakapan berhenti di sini sampai pelanggan membalas.',
    },
    variables: {
      trigger: 'Ketik { untuk menambah variabel',
      title: 'Sisipkan variabel',
      hint: 'Disisipkan di posisi kursor. Mesin mengisi {name} saat node berjalan.',
      empty: 'Belum ada variabel.',
      emptyHint: 'Tambahkan field tangkapan atau baris ubah state dulu.',
      insert: 'Sisipkan {name}',
    },
    prompt: {
      prompt: 'Instruksi tambahan',
      hint: 'Hanya dipakai untuk giliran node ini, tidak disimpan ke riwayat pesan.',
      placeholder: 'Tanyakan kebutuhan pelanggan satu per satu sebelum menawarkan apa pun.',
    },
    capture: {
      title: 'Data yang dicatat',
      add: 'Tambah data',
      hint: 'Kolom yang dibaca pengambil data dari pesan pelanggan saat node ini dimasuki.',
      empty: 'Belum ada data yang dicatat.',
      row: 'Data {n}',
      key: 'Kunci',
      kind: 'Jenis',
      kinds: {
        text: 'Teks',
        number: 'Angka',
        date: 'Tanggal',
        time: 'Jam',
        choice: 'Pilihan',
        yesno: 'Ya/tidak',
        phone: 'Nomor telepon',
      },
      label: 'Label',
      ask: 'Pertanyaan',
      required: 'Wajib diisi',
      options: 'Pilihan',
      optionsHint: 'Pisahkan dengan koma; minimal dua pilihan.',
      remove: 'Hapus data',
    },
    tool: {
      tool: 'Nama alat',
      hint: 'Nama harus ada di registri alat yang dipasang saat graf dijalankan.',
      placeholder: 'create_ticket',
      arguments: 'Argumen',
      addArgument: 'Tambah argumen',
      argumentsHint: 'Nilai biasa atau $nama untuk mengambil variabel.',
      noArguments: 'Alat ini dipanggil tanpa argumen.',
      argKey: 'Kunci',
      argValue: 'Nilai',
      removeArgument: 'Hapus argumen',
      resultKey: 'Kunci hasil',
      onError: 'Saat gagal',
      continue: 'Lanjutkan',
      stop: 'Hentikan',
    },
    handoff: {
      reason: 'Alasan',
      reasonPlaceholder: 'Pelanggan meminta hal yang tidak bisa diselesaikan agen.',
      summary: 'Ekspresi ringkasan',
      summaryHint: 'Opsional. Nilai ekspresi ini dicatat sebagai ringkasan untuk staf.',
    },
    update: {
      title: 'Nilai yang diubah',
      hint: 'Diterapkan berurutan; baris berikutnya melihat nilai sebelumnya. Gunakan $nama untuk variabel.',
      key: 'Variabel',
      expr: 'Nilai',
      add: 'Tambah baris',
      remove: 'Hapus baris',
    },
    wait: {
      title: 'Batas waktu',
      hint: 'Jeda relatif. Saat waktu habis, percakapan pindah ke node tujuan.',
      amount: 'Jumlah',
      unit: 'Satuan',
      units: { second: 'Detik', minute: 'Menit', hour: 'Jam', day: 'Hari' },
      target: 'Tujuan',
      targetPlaceholder: 'Pilih node tujuan',
      remove: 'Hapus batas waktu',
    },
    end: {
      outcome: 'Hasil',
      hint: 'Dicatat saat percakapan berakhir di node ini.',
      placeholder: 'success',
    },
  },
  edges: {
    title: 'Edge keluar',
    meta: '{n} edge',
    add: 'Tambah edge',
    empty: 'Belum ada edge keluar. Node ini akan buntu.',
    endNode: 'Node selesai tidak punya edge keluar.',
    orderHint: 'Edge diperiksa dari atas ke bawah. Edge bawaan (tanpa syarat) hanya satu dan harus di akhir.',
    target: 'Tujuan',
    defaultBadge: 'Bawaan',
    condition: 'Syarat',
    up: 'Naikkan',
    down: 'Turunkan',
    edit: 'Ubah syarat',
    remove: 'Hapus edge',
    defaultNote: 'Edge bawaan dijalankan bila tidak ada syarat lain yang cocok. Edge ini harus di urutan terakhir.',
    raw: 'Syarat ini di luar bentuk pembangun sederhana',
    rawHint: 'Dokumen tetap seperti apa adanya. Ganti dengan pembangun hanya jika Anda memang ingin menulis ulang syaratnya.',
    editAsBuilder: 'Tulis ulang dengan pembangun',
    cancel: 'Batal',
    apply: 'Terapkan',
    unconditional: 'Bawaan (tanpa syarat)',
    llm: 'Kalimat untuk model',
    expression: 'Ekspresi',
    sentence: 'Kalimat ya/tidak',
    sentencePlaceholder: 'Pelanggan meminta meja untuk makan malam.',
    joiner: 'Gabungkan',
    all: 'Semua benar',
    any: 'Salah satu benar',
    not: 'Ingkari',
    variable: 'Variabel',
    variablePlaceholder: 'detected_need',
    operator: 'Perbandingan',
    value: 'Nilai',
    valuePlaceholder: 'reservasi',
    addRow: 'Tambah baris',
    removeRow: 'Hapus baris',
    preview: 'Pratinjau',
    ops: { eq: 'sama dengan', neq: 'tidak sama', gte: 'lebih atau sama', lte: 'kurang atau sama', has: 'mengandung' },
  },
  validation: {
    failedSave: 'Server menolak graf ini. Tidak ada yang disimpan.',
  },
  migration: {
    title: 'Alur ini masih format langkah lama',
    body: 'Editor ini menampilkan hasil konversi tanpa menulis apa pun. Terapkan migrasi jika hasilnya sudah sesuai; konfigurasi lama disimpan sebagai cadangan.',
    decisions: 'Keputusan yang perlu Anda ambil setelah migrasi',
    apply: 'Terapkan migrasi',
    applying: 'Menerapkan…',
    confirmTitle: 'Terapkan migrasi sekarang?',
    confirmBody:
      'Graf hasil konversi akan disimpan ke konfigurasi yang dibaca mesin. Alur langkah lama tetap disimpan sebagai cadangan, jadi Anda masih bisa membandingkannya.',
    cancel: 'Batal',
    confirm: 'Ya, terapkan',
    applied: 'Migrasi diterapkan dan graf tersimpan.',
    alreadyGraph: 'Graf sudah ada; tidak ada yang ditimpa.',
  },
  templates: {
    title: 'Mulai dari template',
    body: 'Empat titik awal yang kecil dan sudah valid. Memilih template hanya mengisi editor; tidak ada yang tersimpan sampai Anda menekan Simpan.',
    use: 'Pakai template ini',
    picked: 'Template dimuat ke editor. Tekan Simpan untuk menyimpannya.',
    names: {
      receptionist: 'Resepsionis',
      support: 'Dukungan pelanggan',
      sales: 'Penjualan',
      blank: 'Kosong',
    },
    descriptions: {
      receptionist: 'Sapaan, tanya kebutuhan, lalu reservasi atau serahkan ke tim.',
      support: 'Sapaan, kenali kendala, buat tiket atau jawab dari panduan.',
      sales: 'Sapaan, pahami kebutuhan, catat minat, lalu serahkan ke tim.',
      blank: 'Satu sapaan lalu selesai. Mulai dari sini untuk menulis sendiri.',
    },
  },
};

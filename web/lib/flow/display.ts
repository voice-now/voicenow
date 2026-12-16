/**
 * English display labels for the built-in flow catalogue.
 *
 * `shared/flow-catalog.json` stores the canonical Indonesian need/sample/field
 * data (backend prompts and stored flows use it verbatim). The dashboard is
 * bilingual, so English screens show readable English labels for those
 * built-in entries without rewriting tenant-edited names.
 */
export type DisplayLocale = 'id' | 'en';

const NEED_NAMES: Record<string, string> = {
  'Reservasi meja': 'Table reservation',
  'Acara privat': 'Private event',
  'Pemesanan villa': 'Villa booking',
  'Antar-jemput bandara': 'Airport pickup',
  'Janji periksa': 'Appointment',
  'Cek stok': 'Check stock',
  'Status pesanan': 'Order status',
  'Jadwal survei': 'Property viewing',
  'Lacak kiriman': 'Track shipment',
  'Ubah alamat': 'Change address',
  'Keluhan': 'Complaint',
  'Minta dihubungi': 'Callback request',
  'Tanya harga dan paket': 'Pricing and packages',
  'Kirim brosur': 'Send brochure',
};

const NEED_SAMPLES: Record<string, string> = {
  'Saya mau reservasi meja untuk empat orang besok malam.': 'I would like to reserve a table for four tomorrow evening.',
  'Bisa untuk acara ulang tahun kantor?': 'Can you host an office birthday event?',
  'Saya mau sewa villa untuk tiga tamu mulai lusa.': 'I would like to book a villa for three guests starting the day after tomorrow.',
  'Bisa jemput di bandara hari Jumat?': 'Can you pick me up at the airport on Friday?',
  'Saya mau bikin janji periksa besok.': 'I would like to book an appointment for tomorrow.',
  'Sepatu lari ukuran 43 masih ada?': 'Do you still have running shoes in size 43?',
  'Pesanan saya belum sampai.': 'My order has not arrived yet.',
  'Saya mau survei unit di Jimbaran.': 'I would like to view a unit in Jimbaran.',
  'Mau lacak paket saya.': 'I would like to track my package.',
  'Alamat kiriman saya salah.': 'My delivery address is wrong.',
  'Saya mau komplain soal pesanan kemarin.': 'I would like to complain about yesterday’s order.',
  'Tolong hubungi saya nanti.': 'Please call me back later.',
  'Berapa harga paketnya?': 'How much is the package?',
  'Boleh minta daftar menunya?': 'Could you send me the menu?',
};

const FIELD_LABELS: Record<string, string> = {
  jumlah: 'Party size',
  tanggal: 'Date',
  jam: 'Time',
  nama: 'Name',
  area: 'Area',
  catatan: 'Special request',
  malam: 'Nights',
  jemput: 'Airport pickup',
  keluhan: 'Concern',
  waktu: 'Preferred time',
  produk: 'Product',
  varian: 'Size or color',
  nomor_pesanan: 'Order number',
  unit: 'Unit or location',
  resi: 'Tracking number',
  alamat: 'New address',
  isi: 'Complaint details',
  layanan: 'Service',
  'Jumlah orang': 'Party size',
  'Tanggal': 'Date',
  'Jam': 'Time',
  'Nama': 'Name',
  'Area': 'Area',
  'Permintaan khusus': 'Special request',
  'Tanggal check-in': 'Check-in date',
  'Jumlah malam': 'Nights',
  'Jumlah tamu': 'Guests',
  'Antar-jemput bandara': 'Airport pickup',
  'Tanggal tiba': 'Arrival date',
  'Jam mendarat': 'Landing time',
  'Keluhan': 'Concern',
  'Waktu': 'Preferred time',
  'Produk': 'Product',
  'Ukuran atau warna': 'Size or color',
  'Nomor pesanan': 'Order number',
  'Unit atau lokasi': 'Unit or location',
  'Nomor resi': 'Tracking number',
  'Alamat baru': 'New address',
  'Isi keluhan': 'Complaint details',
  'Layanan': 'Service',
};

const FIELD_ASKS: Record<string, string> = {
  'Untuk berapa orang?': 'For how many people?',
  'Untuk tanggal berapa?': 'For which date?',
  'Jam berapa kira-kira?': 'Around what time?',
  'Atas nama siapa?': 'Under what name?',
  'Ada pilihan area, indoor atau outdoor?': 'Do you prefer indoor or outdoor seating?',
  'Bisa untuk acara ulang tahun kantor?': 'Can you host an office birthday event?',
  'Kira-kira berapa orang yang datang?': 'About how many guests will attend?',
  'Ada permintaan khusus, misalnya dekorasi atau kue?': 'Any special requests, such as decoration or cake?',
  'Saya mau sewa villa untuk tiga tamu mulai lusa.': 'I would like to book a villa for three guests starting the day after tomorrow.',
  'Check-in tanggal berapa?': 'What is the check-in date?',
  'Menginap berapa malam?': 'How many nights?',
  'Untuk berapa tamu?': 'For how many guests?',
  'Perlu antar-jemput dari bandara?': 'Do you need an airport pickup?',
  'Bisa jemput di bandara hari Jumat?': 'Can you pick me up at the airport on Friday?',
  'Tiba tanggal berapa?': 'What is the arrival date?',
  'Pesawatnya mendarat jam berapa?': 'What time does the flight land?',
  'Berapa orang yang dijemput?': 'How many people need pickup?',
  'Saya mau bikin janji periksa besok.': 'I would like to book an appointment for tomorrow.',
  'Keluhannya apa?': 'What is the concern?',
  'Lebih enak pagi, siang, atau sore?': 'Is morning, afternoon, or evening better?',
  'Sepatu lari ukuran 43 masih ada?': 'Do you still have running shoes in size 43?',
  'Produk apa yang dicari?': 'Which product are you looking for?',
  'Ukuran atau warnanya apa?': 'Which size or color?',
  'Pesanan saya belum sampai.': 'My order has not arrived yet.',
  'Boleh sebutkan nomor pesanannya?': 'Could you share the order number?',
  'Saya mau survei unit di Jimbaran.': 'I would like to view a unit in Jimbaran.',
  'Unit atau lokasi mana yang ingin dilihat?': 'Which unit or location would you like to see?',
  'Mau lacak paket saya.': 'I would like to track my package.',
  'Nomor resinya berapa?': 'What is the tracking number?',
  'Alamat kiriman saya salah.': 'My delivery address is wrong.',
  'Alamat barunya di mana?': 'What is the new address?',
  'Saya mau komplain soal pesanan kemarin.': 'I would like to complain about yesterday’s order.',
  'Boleh ceritakan apa yang terjadi?': 'Could you tell us what happened?',
  'Tolong hubungi saya nanti.': 'Please call me back later.',
  'Kapan waktu yang enak untuk dihubungi, pagi, siang, atau sore?': 'When is a good time to call you back: morning, afternoon, or evening?',
  'Berapa harga paketnya?': 'How much is the package?',
  'Layanan apa yang ingin Anda ketahui harganya?': 'Which service would you like pricing for?',
  'Boleh minta daftar menunya?': 'Could you send me the menu?',
};

const TEMPLATE_NAMES: Record<string, string> = {
  receptionist: 'Receptionist',
  support: 'Customer support',
  sales: 'Sales',
  blank: 'Start from scratch',
};

const CHECK_TEXT: Record<string, Record<'id' | 'en', string>> = {
  no_active_needs: {
    id: 'Belum ada kebutuhan aktif. Agen hanya menjawab dari Pengetahuan.',
    en: 'No active needs yet. The agent only answers from Knowledge.',
  },
  need_name_missing: {
    id: 'Ada kebutuhan tanpa nama.',
    en: 'A need has no name.',
  },
  need_no_phrases: {
    id: '{name}: tambahkan minimal satu contoh ucapan pelanggan.',
    en: '{name}: add at least one customer utterance example.',
  },
  need_no_required_field: {
    id: '{name}: tentukan minimal satu data wajib untuk dicatat.',
    en: '{name}: set at least one required field to record.',
  },
  field_label_missing: {
    id: '{name}: ada data tanpa nama.',
    en: '{name}: a field has no name.',
  },
  choice_too_few: {
    id: '{name}: pilihan "{label}" butuh minimal dua opsi.',
    en: '{name}: choice "{label}" needs at least two options.',
  },
  link_missing: {
    id: '{name}: isi tautan yang dikirim, diawali https://',
    en: '{name}: fill in the link to send, starting with https://',
  },
  automation_missing: {
    id: '{name}: otomasi yang dipilih sudah dihapus.',
    en: '{name}: the selected automation was deleted.',
  },
  automation_inactive: {
    id: '{name}: otomasi "{automation}" masih {state}, jadi belum berjalan.',
    en: '{name}: automation "{automation}" is still {state}, so it does not run yet.',
  },
  duplicate_phrase: {
    id: 'Ucapan "{phrase}" dipakai dua kebutuhan. Agen bisa salah pilih.',
    en: 'Utterance "{phrase}" is used by two needs. The agent might pick the wrong one.',
  },
  hours_not_set: {
    id: 'Jam layanan belum diisi di Pengetahuan, jadi aturan di luar jam belum berlaku.',
    en: 'Service hours are not set in Knowledge, so after-hours rules are not active yet.',
  },
};

type CheckItemLike = {
  level: 'error' | 'warn';
  text: string;
  code?: string;
  params?: Record<string, string>;
};

/**
 * Server check items carry a stable `code` and its parameters; the UI maps
 * them with the interface locale so an English screen never shows Indonesian
 * server copy (and an Indonesian screen keeps Indonesian).
 */
export function displayCheckText(item: CheckItemLike, locale: DisplayLocale): string {
  const code = item.code;
  if (!code || !(code in CHECK_TEXT)) return item.text;
  const params = { ...(item.params ?? {}) };
  if (locale === 'en') {
    params.name = params.name ? displayNeedName(params.name, 'en') : 'Need';
    if (params.label) params.label = displayFieldLabel('', params.label, 'en');
    if (code === 'automation_inactive' && params.state) {
      params.state = params.state === 'off' ? 'inactive' : 'a draft';
    }
  } else {
    params.name = params.name || 'Kebutuhan';
    if (code === 'automation_inactive' && params.state) {
      params.state = params.state === 'off' ? 'nonaktif' : 'draf';
    }
  }
  return CHECK_TEXT[code][locale].replace(/\{(\w+)\}/g, (_, key: string) => params[key] ?? '');
}

export function displayNeedName(name: string, locale: DisplayLocale): string {
  if (locale !== 'en') return name;
  return NEED_NAMES[name] ?? name;
}

export function displayNeedSample(sample: string, lib: string, locale: DisplayLocale): string {
  if (locale !== 'en') return sample;
  return NEED_SAMPLES[sample] ?? sample ?? lib;
}

export function displayFieldLabel(key: string, label: string, locale: DisplayLocale): string {
  if (locale !== 'en') return label || key;
  return FIELD_LABELS[label] ?? FIELD_LABELS[key] ?? (label || key);
}

export function displayFieldAsk(ask: string, key: string, locale: DisplayLocale): string {
  if (locale !== 'en') return ask;
  return FIELD_ASKS[ask] ?? ask;
}

export function displayTemplateName(id: string, name: string, locale: DisplayLocale): string {
  if (locale !== 'en') return name;
  return TEMPLATE_NAMES[id] ?? name;
}

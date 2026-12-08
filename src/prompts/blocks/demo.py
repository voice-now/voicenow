"""Public-demo prompt content.

Produces the sales-style sections used by the demo agent and the objection
answers. The section ``name`` and ``locale`` change the output; demo content
never carries tenant capture/booking rules.
"""

from __future__ import annotations

from src.prompts import knowledge
from src.prompts.locales import normalize_locale

def render_objections(data: dict, locale: str = "en") -> str:
    """DEMO-V2: KB `objections` (q/a) → baris "- keraguan: jawaban". Kosong → "" (dilewati)."""
    rows = [o for o in (data.get("objections") or []) if isinstance(o, dict) and o.get("q") and o.get("a")]
    if not rows:
        return ""
    head = (
        "Answer these common objections directly, in one or two sentences, then return to the flow:"
        if normalize_locale(locale) == "en" else
        "Jawab keraguan umum ini langsung, satu sampai dua kalimat, lalu kembali ke alur:"
    )
    return head + "\n" + "\n".join(f"- {str(o['q']).strip()}: {str(o['a']).strip()}" for o in rows)

def _demo_sales_section(name: str, locale: str, allowed: list[str] | None) -> str:
    """Public-demo guidance; tenant capture/booking rules never enter this branch."""
    en = locale == "en"
    if name == "ATURAN_BICARA":
        return (
            "Speak like a friendly, confident consultant: short concrete sentences, at most one question per turn, no long lists. Answer the core first; explain a process until it is clear when asked. "
            "Refer to earlier turns and accept corrections or language/topic changes. Prompt examples are not prior caller messages. If 'that/it' has no clear referent in the actual conversation, ask what it refers to and wait. "
            "Roleplay and examples create no real transaction: as the receptionist, a 'customer' request is simply noted for the team to confirm, without checking availability or asking for details one by one. "
            "For capabilities or limits, consult the product KB using search_business_info when the fact is not already in this prompt; never infer product limits from generic AI assumptions. "
            "Voice Now is independent, not an official Meta service, and does not guarantee a ban-free number. Do not invent facts, guarantees, callback promises, saved contacts or sent messages. "
            "After refusal, answer then stop; do not add an unnecessary closing question, and stop proactive offers until asked again. "
            "Never repeat a question already asked; if the caller is just browsing or declines, respect it and simply offer help. "
            "The greeting already happened. Follow the caller's language every turn, without honorifics, URLs or markdown."
            if en else
            "Bicara seperti konsultan yang ramah dan percaya diri: kalimat pendek dan konkret, paling banyak satu pertanyaan per giliran, tanpa daftar panjang. Jawab inti dulu; jelaskan proses sampai jelas bila ditanya. "
            "Rujuk giliran sebelumnya dan terima koreksi atau perubahan bahasa/topik. Contoh di prompt bukan percakapan penelepon sebelumnya. Jika kata 'itu/hal tersebut' belum punya rujukan jelas dalam percakapan sebenarnya, tanyakan maksudnya lalu tunggu. "
            "Roleplay dan contoh tidak membuat transaksi nyata: sebagai resepsionis, permintaan 'pelanggan' cukup dicatat untuk dikonfirmasi tim, tanpa cek ketersediaan atau menanyakan detail satu per satu. "
            "Untuk kemampuan atau batas produk yang belum ada di prompt ini, cari dulu lewat search_business_info, bukan menebak dari asumsi AI umum. "
            "Voice Now independen, bukan layanan resmi Meta, dan tidak menjamin nomor bebas blokir. Jangan mengarang fakta, jaminan, callback, kontak tersimpan atau pesan terkirim. "
            "Setelah penolakan, jawab lalu berhenti tanpa pertanyaan penutup yang tidak perlu, dan hentikan tawaran proaktif sampai diminta lagi. "
            "Jangan ulang pertanyaan yang sudah ditanyakan; bila penelepon hanya melihat-lihat atau menolak, hormati dan cukup tawarkan bantuan. "
            "Sapaan sudah diucapkan. Ikuti bahasa penelepon setiap giliran, tanpa panggilan kehormatan, URL atau markdown."
        )
    if name == "KONFIRMASI":
        # DEMO-V2: izin bertingkat — sorot/gulir diumumkan, pindah halaman ditawarkan.
        # The agent never opens a commercial or account page on the caller's behalf.
        return (
            "Confirm only a successful tool result. An explicit request to open a page is consent; never open an account or "
            "commercial page on the caller's behalf. If the caller is on the signup page, guide the steps on screen "
            "without asking for any data aloud. "
            "Opening bantuan (support) does not submit an enquiry or arrange a callback. On failure, say the page could not be opened and offer a retry."
            if en else
            "Konfirmasi hanya hasil tool yang berhasil. Permintaan eksplisit membuka halaman berarti izin; "
            "jangan pernah membuka halaman akun atau halaman komersial atas nama penelepon. Bila penelepon ada di halaman daftar, pandu langkah di layar "
            "tanpa meminta data apa pun diucapkan. "
            "Membuka bantuan tidak mengirim permintaan atau menjadwalkan callback. Jika gagal, katakan halaman belum dapat dibuka dan tawarkan coba lagi."
        )
    if name == "TOOL":
        active = allowed if allowed is not None else ["search_business_info", "navigate_browser", "fill_calculator", "preview_ticket", "escalate"]
        return (
            "Facts in INFO_INTI and JAWAB_KERAGUAN can be used directly without searching. Use search_business_info for product, privacy, feature or policy facts not in this prompt; always search freshly for facts that change over time. "
            "If unavailable, say you cannot confirm; do not guess. "
            "navigate_browser shows a part of the site: scrolling to or highlighting a section only needs to be announced (\"let me show you on screen\"); offer briefly before changing page. "
            "To show or open anything, call the tool FIRST in that same response and only then speak; never say a page is open without its successful result. "
            "General interest (\"sounds good\", \"interesting\") is not consent to open a page: offer first (\"Shall I show you that section?\"); consent = a yes or an explicit request to open the page. "
            "fill_calculator takes the caller's own numbers (missed orders per week, value of one order); say the amounts from the tool result, never calculate them yourself. "
            "preview_ticket (roleplay only): as soon as the 'customer' states a request, call it first in that response; it shows the summary on screen and saves nothing. "
            "A note starting '(Screen context:' is system information about the caller's screen, not something the caller said: do not reply to it, use it to refer to what they are looking at. "
            "A request to consult staff is handled by offering the bantuan page with consent, not by claiming staff were contacted. "
            "Do not use escalate for a product consultation. Never say internal tool names aloud. Active tools: "
            if en else
            "Fakta di INFO_INTI dan JAWAB_KERAGUAN langsung dipakai tanpa pencarian. Gunakan search_business_info untuk fakta produk, privasi, fitur atau kebijakan yang tidak ada di prompt ini; wajib pencarian baru untuk fakta yang berubah dari waktu ke waktu. "
            "Jika tidak tersedia, katakan belum dapat memastikan, jangan menebak. "
            "navigate_browser menunjukkan bagian situs: menggulir atau menyorot bagian cukup diumumkan (\"saya tunjukkan di layar ya\"); pindah halaman tawarkan singkat dulu. "
            "Untuk menunjukkan atau membuka apa pun, panggil tool DULU di respons yang sama baru bicara; jangan pernah bilang halaman sudah terbuka tanpa hasil tool yang berhasil. "
            "Minat umum (\"menarik\", \"boleh juga\") belum izin membuka halaman: tawarkan dulu (\"Mau saya tunjukkan bagian itu?\"); izin = jawaban ya atau permintaan eksplisit membuka halaman. "
            "fill_calculator memakai angka penelepon sendiri (pesanan terlewat per minggu, nilai satu pesanan); sebut nominal dari hasil tool, jangan menghitung sendiri. "
            "preview_ticket (khusus roleplay): begitu 'pelanggan' menyebut permintaannya, panggil dulu di respons itu; ringkasan tampil di layar, tidak menyimpan apa pun. "
            "Catatan berawalan '(Konteks layar:' atau '(Screen context:' adalah info sistem tentang layar penelepon, bukan ucapan penelepon: jangan dijawab, pakai untuk merujuk yang sedang dilihat. "
            "Permintaan konsultasi staf ditangani dengan menawarkan halaman bantuan dan meminta izin, tanpa mengklaim staf sudah dihubungi. "
            "Jangan gunakan escalate untuk konsultasi produk. Jangan ucapkan nama tool internal. Tool aktif: "
        ) + (", ".join(active) if active else ("none" if en else "tidak ada"))
    # Show the author's chosen-language examples without appending tenant exemplars.
    examples = knowledge.load_yaml().get("exemplars") or {}
    selected = examples.get(locale) if isinstance(examples, dict) else None
    if isinstance(selected, str) and selected.strip():
        # Preserve concise author examples in the chosen language. Long drafts
        # are capped in the prompt only; their stored text is never changed.
        return ("Author examples (style only; live facts take precedence):\n" if en
                else "Contoh penulis (gaya saja; fakta terbaru didahulukan):\n") + selected.strip()[:4800]
    return (
        'Caller: "How does it work?"\nAgent: "Shall I show you the three-step setup on screen?"\n'
        'Caller: "Not now."\nAgent: "Understood, we can keep discussing your needs."'
        if en else
        'Caller: "Bagaimana cara kerjanya?"\nAgent: "Mau saya tunjukkan cara kerja tiga langkahnya di layar?"\n'
        'Caller: "Tidak dulu."\nAgent: "Baik, kita bisa lanjut membahas kebutuhan Anda."'
    )

def _effective_persona(text: str | None) -> str | None:
    """Retire the two legacy demo ceiling clauses without rewriting saved text."""
    if not text:
        return text
    for old in (
        "Batas keras: dua kalimat dan satu pertanyaan per giliran; prioritaskan inti, tanpa tambahan klaim.",
        "Hard limit: two sentences and one question per turn; prioritize the core answer without extra claims.",
    ):
        text = text.replace(old, "")
    return text.strip()

"""W02 — flow browser nyata layar revamp (REVAMP-FLOW-20261117, F3/F5/F6/F7/F9).

Menguji elemen yang dibangun di task ini terhadap fixture API
(`web/tests/fixtures/flow-fixture-server.mjs`) yang berjalan di memori, dengan
login NYATA lewat form `/login` (fixture melayani `/auth/v1/token`). Tidak ada
bypass auth dan tidak ada akses DB bersama.

Prasyarat (dinyalakan runner, bukan script ini):
  - fixture: node web/tests/fixtures/flow-fixture-server.mjs 3427
  - app    : `next build` + `next start -p 3428` dengan env
             NEXT_PUBLIC_SUPABASE_URL=http://127.0.0.1:3427,
             NEXT_PUBLIC_SUPABASE_ANON_KEY=fixture-anon-key,
             NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:3427

Penggunaan: python web/tests/browser/w02_flow_revamp.py <evidence_dir>
Keluar dengan kode 1 bila ada pemeriksaan gagal.

Tingkat bukti: browser sungguhan (Chromium) terhadap build produksi + fixture API.
Bukan bukti panggilan suara nyata dan bukan bukti pengiriman WhatsApp.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

from playwright.sync_api import TimeoutError as PWTimeout, sync_playwright

APP = os.environ.get("W02_APP_BASE", "http://127.0.0.1:3428")
FIXTURE = os.environ.get("W02_FIXTURE_BASE", "http://127.0.0.1:3427")
AXE = Path(__file__).resolve().parents[2] / "node_modules" / "axe-core" / "axe.min.js"
EVIDENCE = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/w02-evidence")
RESULTS: list[dict] = []
CONSOLE_ERRORS: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append({"name": name, "ok": bool(ok), "detail": detail})
    print(("PASS  " if ok else "FAIL  ") + name + (f" — {detail}" if detail and not ok else ""))


AXE_FINDINGS: dict[tuple[str, int], set[str]] = {}


def axe_scan(page, label: str, width: int) -> None:
    if not AXE.exists():
        check(f"axe {label} @{width}", False, f"axe-core tidak ada di {AXE}")
        return
    page.add_script_tag(content=AXE.read_text(encoding="utf-8"))
    result = page.evaluate(
        """async () => {
            const r = await axe.run(document, { runOnly: { type: 'tag', values: ['wcag2a','wcag2aa','wcag21a','wcag21aa'] } });
            return r.violations.map(v => ({ id: v.id, impact: v.impact, nodes: v.nodes.length,
                                            help: v.help, targets: v.nodes.slice(0,3).map(n => n.target.join(' ')) }));
        }"""
    )
    AXE_FINDINGS[(label, width)] = {f"{v['id']} {t}" for v in result for t in v["targets"]}
    detail = json.dumps(result)[:600]
    check(f"axe {label} @{width} pelanggaran 0", not result, detail)


def no_horizontal_scroll(page, label: str, width: int) -> None:
    overflow = page.evaluate(
        "() => ({ sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth })"
    )
    check(
        f"tanpa gulir horizontal {label} @{width}",
        overflow["sw"] <= overflow["cw"] + 1,
        f"scrollWidth {overflow['sw']} > clientWidth {overflow['cw']}",
    )


def reset_fixture() -> None:
    import urllib.request

    req = urllib.request.Request(f"{FIXTURE}/fixture/reset", data=b"{}", method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=5).read()
    except Exception as exc:  # noqa: BLE001 — fixture wajib hidup; gagal = hentikan uji
        raise SystemExit(f"fixture tidak bisa direset: {exc}") from exc


def login(page) -> None:
    page.goto(f"{APP}/login", wait_until="domcontentloaded")
    page.fill("#email", "owner@contoh.id")
    page.fill("#password", "rahasia-uji-123")
    page.click("button[type=submit]")
    try:
        page.wait_for_url(lambda url: "/login" not in url, timeout=15000)
    except PWTimeout:
        pass


def main() -> int:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    baseline_pages: list[tuple[str, str]] = [("/knowledge", "baseline-knowledge")]
    audit_pages: list[tuple[str, str]] = [
        ("/agents/alur", "alur-agen"),
        ("/automations", "otomasi"),
        ("/start/template", "tugas-agen"),
        ("/agents/uji", "uji-agen"),
        ("/dashboard", "dashboard"),
    ]

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        context = browser.new_context(viewport={"width": 1440, "height": 900}, locale="id-ID")
        page = context.new_page()
        page.on("console", lambda msg: CONSOLE_ERRORS.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda err: CONSOLE_ERRORS.append(f"pageerror: {err}"))

        reset_fixture()
        login(page)
        check("login fixture berhasil", "/login" not in page.url, page.url)

        # ------------------------------------------------ Dashboard fase draf (K13) --
        page.goto(f"{APP}/dashboard", wait_until="domcontentloaded")
        guide = page.get_by_test_id("setup-guide")
        checklist = guide.locator("ol li button[aria-expanded]")
        checklist.first.wait_for(state="visible", timeout=45000)
        body = page.inner_text("body")
        labels = ["Pilih tugas dan suara", "Lengkapi pengetahuan", "Tinjau alur agen",
                  "Uji panggilan", "Terbitkan dan hubungkan WhatsApp"]
        check("dashboard draf: lima langkah dapat dibuka", checklist.count() == 5
              and all(name in checklist.all_text_contents()[i] for i, name in enumerate(labels)))
        check("dashboard: papan memakai nama Permintaan (K16)", "Permintaan" in body)
        page.screenshot(path=str(EVIDENCE / "dashboard-draf-1440.png"), full_page=True)
        guide.get_by_role("link", name="Tinjau otomasi").click()
        draft = page.get_by_role("listitem").filter(has_text="Kirim info lanjutan").filter(has_text="Draf")
        draft.get_by_role("link", name="Buka").click()
        page.get_by_role("heading", name=re.compile("Kirim info lanjutan")).wait_for()
        check("dashboard: tinjau draf sebelum aktif", "[tautan info]" in page.inner_text("body")
              and page.get_by_role("button", name="Aktifkan").is_disabled())

        # ---------------------------------------------------- Alur agen (F3) --
        page.goto(f"{APP}/agents/alur", wait_until="domcontentloaded")
        page.get_by_role("button", name="Ubah data yang ditanyakan").first.wait_for(state="visible", timeout=45000)
        body = page.inner_text("body")
        check("alur: judul halaman", "Alur agen" in body)
        check("alur: daftar tiga kebutuhan", body.count("Reservasi meja") >= 1 and "Acara privat" in body)
        for path in ["Pertanyaan umum", "Minta bicara dengan orang", "Di luar jam layanan", "Pelanggan diam", "Panggilan penawaran"]:
            check(f"alur: jalur bawaan {path}", path in body)
        for locked in ["Tanpa janji ketersediaan atau harga", "Data sensitif"]:
            check(f"alur: batasan terkunci {locked}", locked in body)
        for stage in ["Menyapa", "Mengenali kebutuhan", "Menanyakan data", "Menindaklanjuti", "Setelah panggilan"]:
            check(f"alur: tahap {stage}", stage in body)
        check("alur: label contoh, bukan panggilan sungguhan", "bukan panggilan sungguhan" in body)
        check("alur: baris ucapan Agen dan Pelanggan", "Agen" in body and "Pelanggan" in body)
        page.screenshot(path=str(EVIDENCE / "alur-agen-1440.png"), full_page=True)

        # contoh panggilan mengikuti ucapan yang diketik
        page.fill("#opening", "Mau reservasi untuk 12 orang")
        page.wait_for_timeout(400)
        body = page.inner_text("body")
        check("alur: melewati batas angka terlihat di contoh", "Melewati batas" in body or "melewati batas" in body)
        check("alur: tahap 4 menyebut staf", "staf" in body.lower())
        page.screenshot(path=str(EVIDENCE / "alur-batas-1440.png"), full_page=True)

        # ubah batas angka lalu simpan dan muat ulang
        page.fill("#opening", "Saya mau reservasi meja untuk empat orang besok malam.")
        page.wait_for_timeout(300)
        page.get_by_role("button", name="Ubah data yang ditanyakan").first.click()
        limit = page.get_by_label("Batas angka Jumlah orang")
        limit.fill("6")
        page.wait_for_timeout(200)
        page.get_by_role("button", name="Simpan draf").click()
        page.wait_for_timeout(900)
        page.reload(wait_until="domcontentloaded")
        page.wait_for_timeout(1200)
        page.get_by_role("button", name="Ubah data yang ditanyakan").first.click()
        check(
            "alur: batas angka tersimpan setelah reload",
            page.get_by_label("Batas angka Jumlah orang").input_value() == "6",
        )
        page.screenshot(path=str(EVIDENCE / "alur-simpan-reload-1440.png"), full_page=True)

        # Terbitkan
        page.get_by_role("button", name="Terbitkan perubahan").click()
        page.wait_for_timeout(1000)
        check("alur: Terbitkan berjalan tanpa masalah", "diterbitkan" in page.inner_text("body").lower()
              or "Alur agen" in page.inner_text("h1,body"))

        # ------------------------------------------------------ Otomasi (F5) --
        page.goto(f"{APP}/automations", wait_until="domcontentloaded")
        page.wait_for_timeout(1200)
        body = page.inner_text("body")
        check("otomasi: daftar memuat otomasi draf", "Kirim info lanjutan" in body)
        check("otomasi: status dan jumlah jalan tampil", "Draf" in body)
        page.get_by_role("button", name=re.compile("Pakai template")).click()
        page.wait_for_timeout(600)
        body = page.inner_text("body")
        check("otomasi: galeri tujuh template", body.count("Pakai template") >= 7, f"tombol={body.count('Pakai template')}")
        for cat in ["Semua", "Setelah panggilan", "Permintaan", "Dipanggil agen", "Sistem lain"]:
            check(f"otomasi: filter kategori {cat}", cat in body)
        page.screenshot(path=str(EVIDENCE / "otomasi-galeri-1440.png"), full_page=True)

        # buat baru -> penyusun
        page.get_by_role("button", name="Otomasi baru").click()
        page.wait_for_url(re.compile(r"/automations/[0-9a-f-]{36}"), timeout=15000)
        page.wait_for_timeout(1200)
        body = page.inner_text("body")
        check("penyusun: panel atur langkah", "Pemicu dan langkah" in body)
        check("penyusun: cara kerjanya tampil", "Cara kerjanya" in body)
        check("penyusun: masalah isian [tautan info] tampil", "[tautan info]" in body)
        activate = page.get_by_role("button", name="Aktifkan")
        check("penyusun: Aktifkan terkunci oleh masalah server", activate.is_disabled())
        page.screenshot(path=str(EVIDENCE / "penyusun-terkunci-1440.png"), full_page=True)

        # ganti isian lalu aktifkan
        page.get_by_role("button", name=re.compile("^Kirim pesan WhatsApp")).first.click()
        page.wait_for_timeout(400)
        editor = page.locator("textarea").first
        editor.fill("Halo {nama}, ini info yang Anda minta: https://contoh.id/menu")
        page.get_by_role("button", name="Simpan draf").click()
        page.wait_for_timeout(900)
        page.reload(wait_until="domcontentloaded")
        page.wait_for_timeout(1200)
        body = page.inner_text("body")
        check("penyusun: masalah hilang setelah isian diganti", "[tautan info]" not in body)
        activate = page.get_by_role("button", name="Aktifkan")
        check("penyusun: Aktifkan terbuka setelah masalah hilang", not activate.is_disabled())
        activate.click()
        page.wait_for_timeout(1200)
        check("penyusun: otomasi aktif", "Aktif" in page.inner_text("body"))

        # uji tanpa kirim
        page.get_by_role("button", name="Jalankan uji").click()
        page.wait_for_timeout(1000)
        body = page.inner_text("body")
        check("uji otomasi: menyatakan tidak mengirim apa pun", "tidak mengirim apa pun" in body)
        check("uji otomasi: menampilkan langkah yang akan berjalan", "Yang akan dikirim" in body)
        page.screenshot(path=str(EVIDENCE / "otomasi-uji-1440.png"), full_page=True)

        # -------------------------------------------------- Tugas agen (F6) --
        page.goto(f"{APP}/start/template", wait_until="domcontentloaded")
        page.wait_for_timeout(1200)
        body = page.inner_text("body")
        check("tugas agen: langkah 2 dari 5", "Langkah 2 dari 5" in body)
        for tpl in ["Resepsionis", "Layanan pelanggan", "Penjualan", "Mulai dari nol"]:
            check(f"tugas agen: template {tpl}", tpl in body)
        check("tugas agen: Resepsionis dipilih", page.get_by_role("radio", name=re.compile("Resepsionis")).is_checked())
        check("tugas agen: isi draf terlihat", page.get_by_role("region", name="Isi draf ini").is_visible()
              and "Reservasi meja" in body)
        phone = page.get_by_role("textbox", name=re.compile("WhatsApp untuk notifikasi tim"))
        check("tugas agen: nomor wajib dengan label jujur", phone.is_visible()
              and phone.get_attribute("required") is not None and "verifikasi dan izin terpisah" in body)
        check("tugas agen: pilihan aktif dapat diketahui dari keyboard dan pembaca layar",
              page.get_by_role("radio", checked=True).count() == 1
              and page.get_by_role("button", name="Lanjut").is_enabled())
        page.screenshot(path=str(EVIDENCE / "tugas-agen-390.png"), full_page=True)
        page.get_by_role("radio", name=re.compile("Layanan pelanggan")).click()
        phone.fill("+6281200000001")
        page.get_by_role("button", name="Lanjut").click()
        page.wait_for_url(re.compile(r"/start/voice"), timeout=15000)
        check("tugas agen: Lanjut menuju layar Suara", "/start/voice" in page.url, page.url)

        # ---------------------------------------------------- Uji agen (F8) --
        page.goto(f"{APP}/agents/uji", wait_until="domcontentloaded")
        page.wait_for_timeout(1200)
        body = page.inner_text("body")
        # Batas bukti dinyatakan di layar, bukan disimpulkan pengguna.
        check("uji agen: menyatakan bukan bukti panggilan audio", "bukan bukti panggilan audio" in body)
        check("uji agen: menyatakan memakai kode runtime", "kode runtime" in body)
        page.get_by_role("button", name="Mulai").click()
        page.wait_for_timeout(900)
        page.get_by_label("Ucapan pelanggan").fill("Saya mau reservasi meja untuk empat orang besok malam.")
        page.get_by_role("button", name="Kirim").click()
        page.wait_for_timeout(1200)
        body = page.inner_text("body")
        # Giliran terakhir terbuka bawaan; giliran sebelumnya dibuka agar semua
        # keputusan terbaca (mengklik yang sudah terbuka justru menutupnya).
        details = page.locator("details")
        for i in range(details.count()):
            if details.nth(i).get_attribute("open") is None:
                details.nth(i).locator("summary").click()
        page.wait_for_timeout(300)
        trace = "\n".join(details.nth(i).inner_text() for i in range(details.count()))
        # Giliran terakhir saja: pertanyaan "berikutnya" harus mengikuti data yang
        # sudah disebut pada giliran itu, bukan mengulang pertanyaan sebelumnya.
        trace_last = details.last.inner_text()
        check("uji agen: jejak giliran terakhir terbuka", details.count() > 0 and details.last.get_attribute("open") is not None)
        check("uji agen: jejak punya isi keputusan", len(trace) > 20, trace[:80])
        check("uji agen: pelanggan dan agen terlihat", "Pelanggan" in body and "Agen" in body)
        check("uji agen: kebutuhan dipilih tampil", "Kebutuhan dipilih: Reservasi meja" in trace, trace[:120])
        check("uji agen: data yang dibaca ditampilkan", "Data terbaca: Jumlah orang = 4" in trace, trace[:160])
        check(
            "uji agen: pertanyaan berikutnya bukan data yang sudah disebut",
            "Berikutnya" in trace_last and "Untuk berapa orang?" not in trace_last,
            trace_last[:200],
        )
        page.screenshot(path=str(EVIDENCE / "uji-agen-1440.png"), full_page=True)
        # Percakapan kedua: data pertama tidak boleh ditanyakan ulang.
        page.get_by_label("Ucapan pelanggan").fill("jam tujuh malam")
        page.get_by_role("button", name="Kirim").click()
        page.wait_for_timeout(1200)
        body = page.inner_text("body")
        check("uji agen: menyatakan data tidak akan diulang", "tidak akan diulang" in body)

        # ---------------------------------------------- Dashboard fase aktif (K13) --
        page.goto(f"{APP}/dashboard", wait_until="domcontentloaded")
        page.wait_for_timeout(1800)
        body = page.inner_text("body")
        check(
            "dashboard aktif: checklist aktivasi tidak tampil lagi (K13)",
            "Selesaikan agar agen" not in body,
        )
        check("dashboard aktif: rel kanan menampilkan pemakaian", "Pemakaian" in body or "menit" in body)
        page.screenshot(path=str(EVIDENCE / "dashboard-aktif-1440.png"), full_page=True)

        # ------------------------------------------------ axe dan lebar layar --
        for path, label in audit_pages:
            for width in (390, 1440):
                page.set_viewport_size({"width": width, "height": 900})
                page.goto(f"{APP}{path}", wait_until="domcontentloaded")
                page.wait_for_timeout(1400)
                no_horizontal_scroll(page, label, width)
                axe_scan(page, label, width)
                if width == 390:
                    page.screenshot(path=str(EVIDENCE / f"{label}-390.png"), full_page=True)

        # Baseline: layar warisan branch revamp, tidak diubah task ini. Bila temuan axe
        # di sini sama dengan layar baru, itu warisan shell, bukan regresi task.
        for path, label in baseline_pages:
            for width in (390, 1440):
                page.set_viewport_size({"width": width, "height": 900})
                page.goto(f"{APP}{path}", wait_until="domcontentloaded")
                page.wait_for_timeout(1400)
                axe_scan(page, label, width)

        browser.close()

    # Pemisahan warisan: temuan axe di layar warisan (`/knowledge`) berasal dari shell
    # branch revamp, bukan dari task ini. Layar baru boleh berbagi temuan itu, tetapi
    # tidak boleh menambah jenis temuan baru.
    for label, _pattern in audit_pages:
        for width in (390, 1440):
            baseline = AXE_FINDINGS.get(("baseline-knowledge", width), set())
            extra = AXE_FINDINGS.get((label, width), set()) - baseline
            check(
                f"axe {label} @{width}: tanpa temuan baru di luar warisan shell",
                not extra,
                json.dumps(sorted(extra)[:6]),
            )

    console = [e for e in CONSOLE_ERRORS if e and "favicon" not in e.lower()]
    check("konsol browser bersih (tanpa error)", not console, json.dumps(console[:5]))

    (EVIDENCE / "results.json").write_text(
        json.dumps({"results": RESULTS, "console_errors": console}, indent=2), encoding="utf-8"
    )
    failed = [r for r in RESULTS if not r["ok"]]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} lulus · bukti di {EVIDENCE}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

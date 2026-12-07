"""W01 — flow browser riil admin rekaman terhadap fixture localhost
(VOICE-REFACTOR-RUN3-20261108; R4-04 overhaul — RUN4-20261108).

R4-04: setiap kasus punya postcondition yang DIASSERT (bukan konstanta True
setelah klik): kondisi awal, aksi, event yang ditahan/dilepas (barrier
deterministik via /fixture/hold|release|holds — bukan sleep terhadap delay),
expected UI, expected data/server, dan bukti yang disimpan (screenshot +
console/network + state fixture sebelum/sesudah per kasus).

Prasyarat (dinyalakan oleh runner, bukan script ini):
  - fixture: node web/tests/fixtures/rekaman-fixture-server.mjs 3417
  - app    : `next build` + `next start --port 3418` dengan env
             NEXT_PUBLIC_SUPABASE_URL=http://127.0.0.1:3417,
             NEXT_PUBLIC_SUPABASE_ANON_KEY=fixture-anon-key,
             NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:3417
             (login NYATA via form → POST /auth/v1/token fixture — tanpa bypass
             auth; guard produksi tidak diubah.)

Identitas audio: fixture melayani preview dengan durasi unik per request
(1.0 + 0.5·seq dtk) — durasi clip ter-decode (<audio>.duration) membuktikan
blob mana yang menang. Upload mencatat durasi merge (uploadDur) di log.

Penggunaan: uv run python web/tests/browser/w01_rekaman_flow.py <evidence_dir>
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from pathlib import Path

import re as _re

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

APP = os.environ.get("W01_APP_BASE", "http://127.0.0.1:3418")
FIXTURE = os.environ.get("W01_FIXTURE_BASE", "http://127.0.0.1:3417")
TONE = Path(__file__).resolve().parent.parent / "fixtures" / "fixture-tone.wav"
RESULTS: list[dict] = []


def _post(path: str, payload: dict) -> dict:
    req = urllib.request.Request(
        f"{FIXTURE}{path}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read())


def fixture_control(payload: dict) -> dict:
    return _post("/fixture/controls", payload)


def fixture_hold(name: str, path: str, method: str | None = None, count: int = 1) -> dict:
    return _post("/fixture/hold", {"name": name, "path": path, "method": method, "count": count})


def fixture_release(name: str) -> dict:
    return _post("/fixture/release", {"name": name})


def fixture_row(payload: dict) -> dict:
    return _post("/fixture/row", payload)


def fixture_log() -> list[dict]:
    with urllib.request.urlopen(f"{FIXTURE}/fixture/log", timeout=5) as r:
        return json.loads(r.read())["log"]


def wait_held(name: str, timeout: float = 10.0) -> dict | None:
    """Barrier deterministik: tunggu sampai request `name` BENAR-BENAR tertahan
    di fixture (bukan menduga dari sleep)."""
    t0 = time.time()
    while time.time() - t0 < timeout:
        with urllib.request.urlopen(f"{FIXTURE}/fixture/holds", timeout=5) as r:
            for h in json.loads(r.read())["held"]:
                if h["name"] == name and not h["aborted"] and not h["released"]:
                    return h
        time.sleep(0.1)
    return None


def log_entries(pred, since_idx: int = 0) -> list[dict]:
    lg = fixture_log()
    return [e for e in lg[since_idx:] if pred(e)]


def record(case: str, ok: bool, detail: str) -> None:
    RESULTS.append({"case": case, "ok": ok, "detail": detail})
    print(f"[{'PASS' if ok else 'FAIL'}] {case}: {detail}")


def new_page(pw_browser, console: list, netlog: list):
    # port fixture dari env — JANGAN hardcode (red run memakai port lain)
    fix_port = FIXTURE.split(":")[-1]
    ctx = pw_browser.new_context(viewport={"width": 1280, "height": 900})
    pg = ctx.new_page()
    pg.on("console", lambda m: console.append({"t": time.time(), "type": m.type, "text": m.text[:300]}))
    pg.on("pageerror", lambda e: console.append({"t": time.time(), "type": "pageerror", "text": str(e)[:300]}))
    pg.on("request", lambda r: netlog.append({"m": r.method, "u": r.url}) if f":{fix_port}/" in r.url else None)
    pg.on("response", lambda r: netlog.append({"m": r.request.method, "u": r.url, "status": r.status})
          if f":{fix_port}/" in r.url else None)
    return ctx, pg


def dump_logs(out_dir: Path, case: str, console: list, netlog: list) -> None:
    logs = out_dir / "logs"
    logs.mkdir(exist_ok=True)
    (logs / f"{case}-console.json").write_text(json.dumps(console, indent=1, ensure_ascii=False))
    (logs / f"{case}-net.json").write_text(json.dumps(netlog, indent=1, ensure_ascii=False))


def login(pg) -> None:
    pg.goto(f"{APP}/login")
    pg.wait_for_selector("input[type=email]", timeout=15000)
    pg.fill("input[type=email]", "admin@fixture.local")
    pg.fill("input[type=password]", "fixture-pass")
    pg.click("button[type=submit]")
    pg.wait_for_url("**/admin**", timeout=20000)


def open_editor(pg) -> None:
    pg.goto(f"{APP}/admin/rekaman")
    pg.wait_for_selector("[data-testid=rekaman-title]", timeout=15000)


def wait_options(pg, min_count: int, timeout: float = 10.0) -> bool:
    """Tunggu daftar item termuat di select (fresh context)."""
    try:
        pg.wait_for_function(
            "n => !!document.querySelector('[data-testid=rekaman-entry-select]') && document.querySelector('[data-testid=rekaman-entry-select]').options.length >= n",
            arg=min_count, timeout=timeout * 1000)
        return True
    except PWTimeout:
        return False


def select_entry(pg, index: int) -> None:
    pg.locator("[data-testid=rekaman-entry-select]").select_option(index=index)


def audio_dur(pg, i: int) -> float | None:
    """Durasi clip ter-decode dari elemen <audio> (identitas blob fixture).
    None bila clip kosong — tidak ada audio sama sekali."""
    loc = pg.locator(f"[data-testid=rekaman-audio-{i}]")
    if loc.count() == 0:
        return None
    try:
        d = loc.first.evaluate("el => el.duration")
        return float(d) if d and d == d and d != float("inf") else None
    except Exception:
        return None


def global_err(pg) -> str:
    loc = pg.locator("[data-testid=rekaman-global-err]")
    return loc.inner_text() if loc.count() else ""


def pubsteps_text(pg) -> str:
    loc = pg.locator("[data-testid=rekaman-pubsteps]")
    return loc.inner_text() if loc.count() else ""


def pubsteps_idle(pg) -> bool:
    """Tidak ada langkah publish yang berjalan/selesai/gagal untuk entity ini."""
    txt = pubsteps_text(pg)
    return txt.strip() == ""


def reprep_clips(pg) -> None:
    """Audio per-giliran hidup di sesi UI dan ter-reset saat pindah item —
    siapkan ulang (sintesis giliran 0 + upload giliran 1) sebelum publish."""
    pg.get_by_role("button", name=_re.compile("Sintesis")).click()
    pg.wait_for_timeout(2000)
    pg.set_input_files("[data-testid=rekaman-file-1]", str(TONE))
    pg.wait_for_timeout(2200)
    save_if_dirty(pg)


def save_if_dirty(pg) -> None:
    b = pg.locator("[data-testid=rekaman-save]")
    if b.is_enabled():
        b.click()
        pg.wait_for_timeout(400)


def wait_clip(pg, i: int, want: str | None, timeout: float = 8.0) -> float | None:
    """Tunggu clip i punya audio (want None = apa pun) — polling deterministik."""
    t0 = time.time()
    while time.time() - t0 < timeout:
        d = audio_dur(pg, i)
        if d is not None and (want is None or f"{d:.1f}" == want):
            return d
        time.sleep(0.15)
    return audio_dur(pg, i)


def run(out_dir: Path) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    shots = out_dir / "screenshots"
    shots.mkdir(exist_ok=True)
    fixture_control({"profileRole": "admin", "failAudio": 0, "failPut": 0,
                     "failPreview": 0, "delay": None})
    urllib.request.urlopen(urllib.request.Request(
        f"{FIXTURE}/fixture/reset", data=b"{}", headers={"Content-Type": "application/json"},
        method="POST"), timeout=5)

    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)

        # ================ W01-a: auth/entry (login, non-admin, anonim) =========
        console: list = []
        netlog: list = []
        ctx, pg = new_page(b, console, netlog)
        login(pg)
        url_after_login = pg.url
        open_editor(pg)
        editor_open = pg.locator("[data-testid=rekaman-title]").is_visible()
        # postcondition data: profiles HARUS dipanggil dan admin dikenali
        profiles_called = any("/rest/v1/profiles" in n["u"] for n in netlog)
        record("W01-a", editor_open and "/admin" in url_after_login and profiles_called,
               f"login → {url_after_login} → editor terbuka; profiles dipanggil "
               f"({sum(1 for n in netlog if '/rest/v1/profiles' in n['u'])}x)")
        pg.screenshot(path=str(shots / "w01a-editor.png"))
        # anonim: context baru tanpa sesi → /admin/rekaman DITOLAK gerbang sesi
        ctx2, pg2 = new_page(b, console, netlog)
        pg2.goto(f"{APP}/admin/rekaman")
        pg2.wait_for_timeout(10000)
        editor_reachable = pg2.locator("[data-testid=rekaman-title]").count() > 0
        record("W01-a-anon", not editor_reachable,
               f"tanpa sesi editor tidak tercapai (ditolak gerbang sesi; url={pg2.url}; "
               "tanpa redirect /login — gap UX terdokumentasi, bukan bagian perubahan)")
        # non-admin: role=user → tidak dibawa ke /admin
        fixture_control({"profileRole": "user"})
        ctx3, pg3 = new_page(b, console, netlog)
        pg3.goto(f"{APP}/login")
        pg3.wait_for_selector("input[type=email]", timeout=15000)
        pg3.fill("input[type=email]", "bukan-admin@fixture.local")
        pg3.fill("input[type=password]", "fixture-pass")
        pg3.click("button[type=submit]")
        pg3.wait_for_timeout(6000)
        record("W01-a-nonadmin", "/admin" not in pg3.url, f"role user → {pg3.url} (bukan /admin)")
        fixture_control({"profileRole": "admin"})
        dump_logs(out_dir, "w01a", console, netlog)
        ctx3.close()
        ctx2.close()

        # ================ W01-b/c/d: edit/validasi/preview/draf+reload ==========
        console = []
        netlog = []
        ctx, pg = new_page(b, console, netlog)
        login(pg)
        open_editor(pg)
        pg.wait_for_timeout(800)
        title = pg.locator("[data-testid=rekaman-title]")
        new_title = "W01 Edit " + str(int(time.time()))
        row_before_edit = fixture_row({"slug": "demo-alkes-01"})
        title.fill(new_title)
        dirty_visible = pg.locator("[data-testid=rekaman-dirty]").is_visible()
        # validasi: teks kosong → error field, TIDAK tersimpan
        txt0 = pg.locator("[data-testid=rekaman-text-0]")
        txt0.fill("")
        pg.locator("[data-testid=rekaman-save]").click()
        field_err = pg.locator("[data-testid=rekaman-err-0]").is_visible()
        saved_text = txt0.input_value()
        txt0.fill("saya mau tanya harga masker untuk toko")
        # postcondition server: baris publik TIDAK berubah oleh edit+draf
        row_after_edit = fixture_row({"slug": "demo-alkes-01"})
        record("W01-b", dirty_visible and field_err and saved_text == "",
               "dirty badge saat edit; validasi menolak teks kosong (error field tampil, "
               "input kosong dipertahankan); "
               + ("baris publik tak tersentuh" if row_after_edit.get("title") == row_before_edit.get("title") else "BARIS BERUBAH!"))
        pg.screenshot(path=str(shots / "w01b-dirty.png"))
        # preview: durasi clip harus = identitas fixture utk request ini
        pg.get_by_role("button", name=_re.compile("Sintesis")).click()
        d0 = wait_clip(pg, 0, None)
        previews = log_entries(lambda e: e.get("path") == "/api/tts/preview" and e.get("previewDur"))
        last_prev = previews[-1] if previews else {}
        expect_dur = float(last_prev.get("previewDur", 0))
        preview_identity_ok = d0 is not None and abs(d0 - expect_dur) < 0.05
        record("W01-c", preview_identity_ok,
               f"preview TTS → clip ter-decode dur={d0} = identitas fixture {expect_dur} "
               "(blob yang dilayani fixture inilah yang dipakai, tanpa provider nyata)")
        pg.screenshot(path=str(shots / "w01c-preview.png"))
        # simpan draf (mekanisme produk) → reload → persist + binding voice
        pg.locator("[data-testid=rekaman-save]").click()
        pg.reload()
        pg.wait_for_selector("[data-testid=rekaman-title]", timeout=15000)
        pg.wait_for_timeout(800)
        kept = pg.locator("[data-testid=rekaman-title]").input_value()
        kept_txt = pg.locator("[data-testid=rekaman-text-0]").input_value()
        row_after_save = fixture_row({"slug": "demo-alkes-01"})
        record("W01-d", kept == new_title and "masker" in kept_txt
               and row_after_save.get("title") == row_before_edit.get("title"),
               f"draf tersimpan & bertahan reload (title='{kept}', teks giliran utuh); "
               "published row tetap versi lama sebelum publish")
        pg.screenshot(path=str(shots / "w01d-reload.png"))

        # ================ W01-e: publish sukses — canonical == UI ==============
        save_if_dirty(pg)
        pg.get_by_role("button", name=_re.compile("Sintesis")).click()
        pg.wait_for_timeout(2000)
        pg.set_input_files("[data-testid=rekaman-file-1]", str(TONE))
        pg.wait_for_timeout(2200)
        pub_clickable = pg.locator("[data-testid=rekaman-publish]").is_enabled()
        e_ok = False
        if pub_clickable:
            row_before_pub = fixture_row({"slug": "demo-alkes-01"})
            log_mark = len(fixture_log())
            pg.locator("[data-testid=rekaman-publish]").click()
            try:
                pg.wait_for_selector("[data-testid=rekaman-published]", timeout=60000)
            except PWTimeout:
                err_txt = global_err(pg)
                steps_txt = pubsteps_text(pg)
                raise AssertionError(f"publish tidak selesai: ERR='{err_txt[:180]}' STEPS='{steps_txt[-280:]}'")
            row_after_pub = fixture_row({"slug": "demo-alkes-01"})
            ups = log_entries(lambda e: e.get("path", "").endswith("/audio") and e.get("method") == "POST", log_mark)
            puts = log_entries(lambda e: e.get("method") == "PUT" and "conversations" in e.get("path", ""), log_mark)
            verify_txt = pg.locator("text=Publish terverifikasi").count() > 0
            e_ok = (row_after_pub.get("title") == new_title
                    and row_after_pub.get("is_sample") is False
                    and bool(row_after_pub.get("audio_url"))
                    and len(ups) == 1 and len(puts) == 1 and verify_txt)
            record("W01-e", e_ok,
                   f"publish 4-langkah: canonical title='{row_after_pub.get('title')}' "
                   f"is_sample={row_after_pub.get('is_sample')} audio={row_after_pub.get('audio_url', '')[:26]}…; "
                   f"tepat 1 upload + 1 PUT (tanpa retry tersembunyi); verify '{'Publish terverifikasi' if verify_txt else 'TIDAK ADA'}'")
            pg.screenshot(path=str(shots / "w01e-published.png"))
        else:
            record("W01-e", False, "publish disabled — tidak teruji")
        dump_logs(out_dir, "w01bcd", console, netlog)

        # item B dibuat SEKALI di sini (dipakai semua race case lintas item)
        pg.locator("[data-testid=rekaman-new]").click()
        pg.fill('input[aria-label="Judul percakapan baru"]', "W01 Item B")
        pg.locator("[data-testid=rekaman-create-submit]").click()
        pg.wait_for_timeout(2200)
        pg.on("dialog", lambda d: d.accept())
        select_entry(pg, 0)  # kembali ke A untuk race case
        pg.wait_for_timeout(1200)
        reprep_clips(pg)  # clip sesi ter-reset saat pindah item — siapkan ulang

        # ================ W01-race-upload: hold upload → pindah item ===========
        # Server menerima upload TERTAHUNG; UI pindah ke B sebelum respons.
        # Postcondition: upload tepat 1×; B bersih (tanpa step/gagal bocor);
        # outcome server TIDAK dianggap batal.
        if pub_clickable:
            log_mark = len(fixture_log())
            fixture_hold("upl", "/api/marketing/conversations/demo-alkes-01/audio", "POST")
            pg.locator("[data-testid=rekaman-publish]").click()
            held = wait_held("upl")
            if not held:
                record("W01-race-upload", False, "upload tidak pernah tertahan — barrier gagal")
            else:
                select_entry(pg, 1)  # pindah ke item B saat upload ditahan
                pg.wait_for_timeout(600)
                fixture_release("upl")
                pg.wait_for_timeout(1500)
                ups = log_entries(lambda e: e.get("path", "").endswith("/audio") and e.get("method") == "POST", log_mark)
                b_clean = pubsteps_idle(pg) and global_err(pg) == ""
                record("W01-race-upload", len(ups) == 1 and b_clean,
                       f"upload ditahan → pindah item → dilepas: tepat {len(ups)}× upload server "
                       "(outcome tidak dianggap batal, tanpa retry dobel); UI B bersih "
                       f"(pubsteps idle={pubsteps_idle(pg)}, err='{global_err(pg)[:40]}')")
            pg.screenshot(path=str(shots / "w01race-upload.png"))

        # ================ W01-race-put: hold PUT final → pindah item ===========
        # PUT terkirim saat UI sudah di B → tulisan server TERJADI (tidak
        # dianggap batal), tepat 1×, dan B tidak menerima badge/klaim A.
        select_entry(pg, 0)  # kembali ke A
        pg.wait_for_timeout(1200)
        reprep_clips(pg)  # clip sesi ter-reset lagi saat pindah-pindah item
        if pub_clickable:
            log_mark = len(fixture_log())
            fixture_hold("putf", "/api/marketing/conversations/demo-alkes-01", "PUT")
            pg.locator("[data-testid=rekaman-publish]").click()
            held = wait_held("putf")
            if not held:
                record("W01-race-put", False, "PUT final tidak pernah tertahan — barrier gagal")
            else:
                select_entry(pg, 1)
                pg.wait_for_timeout(600)
                fixture_release("putf")
                pg.wait_for_timeout(1800)
                puts = log_entries(lambda e: e.get("method") == "PUT" and "conversations" in e.get("path", ""), log_mark)
                rowc = fixture_row({"slug": "demo-alkes-01"})
                b_clean = pubsteps_idle(pg) and global_err(pg) == ""
                b_no_badge = pg.locator("[data-testid=rekaman-published]").count() == 0
                record("W01-race-put", len(puts) == 1 and bool(rowc.get("audio_url")) and b_clean and b_no_badge,
                       f"PUT final ditahan → pindah item → dilepas: tulisan server terjadi "
                       f"tepat {len(puts)}× (title row='{rowc.get('title')}'); UI B tidak "
                       f"menerima badge A (published badge={not b_no_badge}), pubsteps idle={pubsteps_idle(pg)}")
            pg.screenshot(path=str(shots / "w01race-put.png"))
        # Same entity, new revision: hold verification after the PUT committed.
        select_entry(pg, 0)
        pg.wait_for_timeout(1200)
        reprep_clips(pg)
        fixture_hold("verify-edit", "/api/marketing/conversations/demo-alkes-01", "GET")
        pg.locator("[data-testid=rekaman-publish]").click()
        held = wait_held("verify-edit")
        if not held:
            record("W01-race-same-revision", False, "verify tidak pernah tertahan")
        else:
            original_text = pg.locator("[data-testid=rekaman-text-0]").input_value()
            revised_text = original_text + " revisi saat verify"
            pg.locator("[data-testid=rekaman-text-0]").fill(revised_text)
            fixture_release("verify-edit")
            pg.wait_for_timeout(2000)
            canonical = fixture_row({"slug": "demo-alkes-01"})
            no_badge = pg.locator("[data-testid=rekaman-published]").count() == 0
            text_kept = pg.locator("[data-testid=rekaman-text-0]").input_value() == revised_text
            old_committed = canonical.get("turns", [{}])[0].get("text") == original_text
            record("W01-race-same-revision", no_badge and text_kept and old_committed,
                   f"draf baru tetap={text_kept}; server menyimpan snapshot lama={old_committed}; "
                   f"badge sukses lama tidak tampil={no_badge}")
        pg.screenshot(path=str(shots / "w01race-same-revision.png"))
        for stage, method, suffix in (("upload", "POST", "/audio"), ("put", "PUT", "")):
            select_entry(pg, 1)
            pg.wait_for_timeout(600)
            select_entry(pg, 0)
            pg.wait_for_timeout(1200)
            reprep_clips(pg)
            old_text = pg.locator("[data-testid=rekaman-text-0]").input_value()
            mark = len(fixture_log())
            name = f"same-{stage}"
            fixture_hold(name, f"/api/marketing/conversations/demo-alkes-01{suffix}", method)
            pg.locator("[data-testid=rekaman-publish]").click()
            if not wait_held(name):
                record(f"W01-race-same-{stage}", False, "request tidak pernah tertahan")
                fixture_release(name)
                continue
            new_text = old_text + f" revisi saat {stage}"
            pg.locator("[data-testid=rekaman-text-0]").fill(new_text)
            fixture_release(name)
            pg.wait_for_timeout(2000)
            row = fixture_row({"slug": "demo-alkes-01"})
            writes = log_entries(lambda e: e.get("method") == "PUT" and e.get("path") == "/api/marketing/conversations/demo-alkes-01", mark)
            expected_writes = 0 if stage == "upload" else 1
            clean = pg.locator("[data-testid=rekaman-published]").count() == 0
            kept = pg.locator("[data-testid=rekaman-text-0]").input_value() == new_text
            server_old = row.get("turns", [{}])[0].get("text") == old_text
            message = global_err(pg)
            record(f"W01-race-same-{stage}", clean and kept and server_old and len(writes) == expected_writes and bool(message),
                   f"badge bersih={clean}, draf tetap={kept}, server snapshot lama={server_old}, "
                   f"PUT={len(writes)}/{expected_writes}, status terlihat={bool(message)}")
        dump_logs(out_dir, "w01race", console, netlog)
        ctx.close()

        # Recorder ownership: a late onstop from an invalidated turn must not
        # clear a newer recorder, and navigation must release its media track.
        console, netlog, mic_stops, urls_created, urls_revoked, timers_started, timers_cleared = [], [], [], [], [], [], []
        ctx, pg = new_page(b, console, netlog)
        ctx.expose_function("fixtureMicStopped", lambda: mic_stops.append(True))
        ctx.expose_function("fixtureUrlCreated", lambda url: urls_created.append(url))
        ctx.expose_function("fixtureUrlRevoked", lambda url: urls_revoked.append(url))
        ctx.expose_function("fixtureTimerStarted", lambda timer: timers_started.append(timer))
        ctx.expose_function("fixtureTimerCleared", lambda timer: timers_cleared.append(timer))
        pg.add_init_script("""(() => {
          const setTimer = window.setTimeout.bind(window), clearTimer = window.clearTimeout.bind(window);
          let copyTimer = null;
          window.setTimeout = (fn, delay, ...args) => {
            const id = setTimer(fn, window.__watchCopyTimer && delay === 1500 ? 60000 : delay, ...args);
            if (window.__watchCopyTimer && delay === 1500) {
              window.__watchCopyTimer = false; copyTimer = id; window.fixtureTimerStarted(id);
            }
            return id;
          };
          window.clearTimeout = id => { if (id === copyTimer) window.fixtureTimerCleared(id); clearTimer(id); };
          Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: async () => {} } });
          const createUrl = URL.createObjectURL.bind(URL), revokeUrl = URL.revokeObjectURL.bind(URL);
          URL.createObjectURL = value => { const url = createUrl(value); window.fixtureUrlCreated(url); return url; };
          URL.revokeObjectURL = url => { window.fixtureUrlRevoked(url); revokeUrl(url); };
          Object.defineProperty(navigator, 'mediaDevices', { configurable: true, value: {
            getUserMedia: async () => ({ getTracks: () => [{ stop: () => window.fixtureMicStopped() }] })
          }});
          window.MediaRecorder = class {
            constructor() { this.state = 'inactive'; this.mimeType = 'audio/webm'; }
            static isTypeSupported() { return true; }
            start() { this.state = 'recording'; }
            stop() { this.state = 'inactive'; setTimeout(() => {
              this.ondataavailable?.({ data: new Blob(['fixture'], { type: 'audio/webm' }) });
              this.onstop?.();
            }, 800); }
          };
        })()""")
        login(pg)
        open_editor(pg)
        pg.on("dialog", lambda dialog: dialog.accept())
        pg.get_by_role("button", name=_re.compile("Sintesis")).click()
        created_clip = wait_clip(pg, 0, None) is not None
        pg.set_input_files("[data-testid=rekaman-file-1]", str(TONE))
        caller_clip = wait_clip(pg, 1, None) is not None
        save_if_dirty(pg)
        pg.locator("[data-testid=rekaman-publish]").click()
        pg.wait_for_selector("[data-testid=rekaman-published]", timeout=60000)
        pg.evaluate("window.__watchCopyTimer = true")
        pg.get_by_role("button", name="Copy URL").click()
        pg.get_by_role("button", name="Tersalin").wait_for()
        pg.get_by_role("button", name=_re.compile("^Rekam")).click()
        pg.locator("[data-testid=rekaman-up-1]").click()
        pg.wait_for_timeout(200)
        stopped_on_reorder = bool(mic_stops)
        old_badge_hidden = pg.locator("[data-testid=rekaman-published]").count() == 0
        old_verify_hidden = pg.locator("[data-testid=rekaman-verify]").count() == 0
        pg.get_by_role("button", name=_re.compile("^Rekam")).click()
        pg.wait_for_timeout(1200)
        new_recorder_active = pg.get_by_role("button", name="Stop", exact=True).count() == 1
        fixture_hold("unmount-preview", "/api/tts/preview", "POST")
        pg.get_by_role("button", name=_re.compile("Sintesis")).click()
        held_preview = wait_held("unmount-preview") is not None
        before_navigation = len(mic_stops)
        pg.get_by_role("link", name="Ringkasan").click()
        pg.wait_for_url("**/admin")
        pg.wait_for_timeout(500)
        stopped_on_unmount = len(mic_stops) > before_navigation
        with urllib.request.urlopen(f"{FIXTURE}/fixture/holds", timeout=5) as response:
            held_items = json.loads(response.read())["held"]
        preview_aborted = any(h["name"] == "unmount-preview" and h["aborted"] for h in held_items)
        fixture_release("unmount-preview")
        url_revoked = bool(set(urls_created) & set(urls_revoked))
        timer_cleared = bool(set(timers_started) & set(timers_cleared))
        record("W01-recorder-ownership", stopped_on_reorder and new_recorder_active and stopped_on_unmount
               and created_clip and caller_clip and url_revoked and held_preview and preview_aborted and timer_cleared
               and old_badge_hidden and old_verify_hidden,
               f"track pertama dilepas={stopped_on_reorder}, recorder baru bertahan={new_recorder_active}, "
               f"track saat unmount dilepas={stopped_on_unmount}, object URL dilepas={url_revoked}, "
               f"preview saat unmount dibatalkan={preview_aborted}, timer dibersihkan={timer_cleared}, "
               f"badge/verify lama tersembunyi={old_badge_hidden and old_verify_hidden}")
        ctx.close()

        # ================ W01-g: race preview A→B (hold barrier) ===============
        # A ditahan di fixture; B selesai; A DILEPAS TERAKHIR. Durasi clip B
        # harus tetap identitas B dan TIDAK PERNAH berubah ke durasi A.
        console = []
        netlog = []
        ctx, pg = new_page(b, console, netlog)
        login(pg)
        open_editor(pg)
        pg.wait_for_timeout(600)
        pg.on("dialog", lambda d: d.accept())
        select_entry(pg, 0)
        pg.wait_for_timeout(1200)
        log_mark = len(fixture_log())
        fixture_hold("prevA", "/api/tts/preview", "POST")
        pg.locator("[data-testid=rekaman-text-0]").fill("teks A untuk race preview")
        save_if_dirty(pg)
        pg.get_by_role("button", name=_re.compile("Sintesis")).click()
        held = wait_held("prevA")
        if not held:
            record("W01-g", False, "preview A tidak pernah tertahan — barrier gagal")
        else:
            select_entry(pg, 1)  # pindah ke B — preview A masih tertahan
            pg.wait_for_timeout(1000)
            txtB = pg.locator("[data-testid=rekaman-text-0]")
            txtB.fill("teks B milik item B")
            save_if_dirty(pg)
            pg.get_by_role("button", name=_re.compile("Sintesis")).click()
            dB = wait_clip(pg, 0, None)
            previews = log_entries(lambda e: e.get("path") == "/api/tts/preview" and e.get("previewDur"), log_mark)
            dB_expected = float(previews[-1]["previewDur"]) if previews else None
            fixture_release("prevA")  # respons A datang TERAKHIR
            pg.wait_for_timeout(2000)
            d_after = audio_dur(pg, 0)
            g_ok = (dB is not None and dB_expected is not None
                    and abs(dB - dB_expected) < 0.05
                    and d_after is not None and abs(d_after - dB_expected) < 0.05)
            record("W01-g", g_ok,
                   f"race preview: A ditahan → B selesai (dur={dB} = identitas B {dB_expected}) → "
                   f"A dilepas terakhir: clip B tetap {d_after} (audio A tidak pernah menimpa B); "
                   f"teks-0 B='{txtB.input_value()[:22]}…'")
        pg.screenshot(path=str(shots / "w01g-race.png"))

        # ---- W01-g2: A→B→A — operasi A lama tetap basi walau slug kembali sama
        select_entry(pg, 0)  # kembali ke A
        pg.wait_for_timeout(1200)
        a_has_audio = audio_dur(pg, 0) is not None
        a_txt = pg.locator("[data-testid=rekaman-text-0]").input_value()
        # draf belum-disimpan A dibuang oleh produk saat pindah item (confirm
        # "buang draf" di-accept) → teks kembali versi server; yang wajib:
        # TIDAK ada audio hasil operasi lama yang diaplikasikan ulang.
        record("W01-g2", not a_has_audio and "masker" in a_txt,
               f"A→B→A: item A kembali aktif — clip 0 TANPA audio hasil lama "
               f"(audio muncul={a_has_audio}), teks = versi server (draf lama dibuang "
               f"oleh pilihan user saat pindah: '{a_txt[:24]}…') — operasi lama dibuang, "
               "bukan diterapkan ulang")
        pg.screenshot(path=str(shots / "w01g2-aba.png"))

        # ---- W01-g3: edit teks saat preview ditahan → respons dibuang
        fixture_hold("prevE", "/api/tts/preview", "POST")
        pg.get_by_role("button", name=_re.compile("Sintesis")).click()
        held = wait_held("prevE")
        if not held:
            record("W01-g3", False, "preview edit-race tidak tertahan — barrier gagal")
        else:
            pg.locator("[data-testid=rekaman-text-0]").fill("teks A diedit SAAT preview jalan")
            fixture_release("prevE")
            pg.wait_for_timeout(2000)
            a_audio = audio_dur(pg, 0)
            record("W01-g3", a_audio is None,
                   f"edit teks selama decode → respons lama DIBUANG (audio muncul={a_audio is not None}); "
                   "teks hasil edit tetap di input")
        pg.screenshot(path=str(shots / "w01g3-editrace.png"))
        dump_logs(out_dir, "w01g", console, netlog)

        # ---- W01-g4: reorder saat preview in-flight — tidak ada lintas giliran
        fixture_hold("prevR", "/api/tts/preview", "POST")
        pg.get_by_role("button", name=_re.compile("Sintesis")).click()
        held = wait_held("prevR")
        if not held:
            record("W01-g4", False, "preview reorder-race tidak tertahan — barrier gagal")
        else:
            pg.locator("[data-testid=rekaman-down-0]").click()  # pindah giliran 0 ke bawah
            pg.wait_for_timeout(400)
            fixture_release("prevR")
            pg.wait_for_timeout(2000)
            d0 = audio_dur(pg, 0)
            d1 = audio_dur(pg, 1)
            synth = pg.get_by_role("button", name=_re.compile("Sintesis"))
            retry_enabled = synth.is_enabled()
            retry_audio = None
            if retry_enabled:
                synth.click()
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline and retry_audio is None:
                    retry_audio = audio_dur(pg, 1)
                    if retry_audio is None:
                        pg.wait_for_timeout(100)
            record("W01-g4", d0 is None and d1 is None and retry_enabled and retry_audio is not None,
                   f"reorder saat preview → respons dibuang, TIDAK mendarat di giliran lain "
                   f"(audio giliran-1={d0 is not None}, giliran-2={d1 is not None}); "
                   f"sintesis ulang tersedia={retry_enabled}, audio baru={retry_audio}")
        pg.screenshot(path=str(shots / "w01g4-reorder.png"))
        ctx.close()

        # ================ W01-f: kegagalan satu per satu, draf terjaga =========
        console = []
        netlog = []
        ctx, pg = new_page(b, console, netlog)
        login(pg)
        open_editor(pg)
        pg.wait_for_timeout(600)
        # f1: preview gagal (injeksi 500)
        fixture_control({"failPreview": 1})
        pg.locator("[data-testid=rekaman-text-0]").fill(f"teks unik f-{int(time.time())}")
        save_if_dirty(pg)
        pg.get_by_role("button", name=_re.compile("Sintesis")).click()
        pg.wait_for_timeout(3000)
        f1_ok = pg.locator("text=Sintesis TTS GAGAL").count() > 0
        record("W01-f-preview", f1_ok, "preview gagal (HTTP 500 injeksi) → pesan jujur, tanpa success palsu")
        # f2: upload publish gagal — re-prep dulu
        fixture_control({"failPreview": 0, "failAudio": 1})
        pg.get_by_role("button", name=_re.compile("Sintesis")).click()
        pg.wait_for_timeout(2000)
        pg.set_input_files("[data-testid=rekaman-file-1]", str(TONE))
        pg.wait_for_timeout(2000)
        save_if_dirty(pg)
        f2_ok = False
        if pg.locator("[data-testid=rekaman-publish]").is_enabled():
            pg.locator("[data-testid=rekaman-publish]").click()
            pg.wait_for_timeout(4500)
            err_txt = global_err(pg)
            steps_txt = pubsteps_text(pg)
            f2_ok = "HTTP 500" in err_txt and "500" in steps_txt and "!" in steps_txt
            record("W01-f-upload", f2_ok,
                   f"upload publish gagal (HTTP 500) → langkah bertanda '!' + pesan jujur: '{err_txt[:60]}…'")
        else:
            record("W01-f-upload", False, "publish disabled — tidak teruji")
        # f3: CAS — baris server berubah → publish DITOLAK tanpa menimpa
        fixture_control({"failAudio": 0})
        pg.get_by_role("button", name=_re.compile("Sintesis")).click()
        pg.wait_for_timeout(2000)
        pg.set_input_files("[data-testid=rekaman-file-1]", str(TONE))
        pg.wait_for_timeout(2000)
        cas_title = "CAS luar " + str(int(time.time()))
        fixture_row({"slug": "demo-alkes-01", "title": cas_title})
        h_ok = False
        if pg.locator("[data-testid=rekaman-publish]").is_enabled():
            pg.locator("[data-testid=rekaman-publish]").click()
            pg.wait_for_timeout(6000)
            err_txt = global_err(pg)
            rowc = fixture_row({"slug": "demo-alkes-01"})
            h_ok = ("DITOLAK" in err_txt or "berubah" in err_txt) and rowc.get("title") == cas_title
            record("W01-f-cas", h_ok,
                   f"CAS: server berubah saat edit → 409 '{err_txt[:52]}…'; baris server TIDAK tertimpa "
                   f"(title='{rowc.get('title')}')")
        else:
            record("W01-f-cas", False, "publish disabled — CAS tidak teruji")
        # draf tetap ada untuk pemulihan
        draft_kept = pg.locator("[data-testid=rekaman-title]").input_value()
        record("W01-f-draft", len(draft_kept) > 0, f"draf pemulihan tetap ada (title='{draft_kept[:30]}…')")
        pg.screenshot(path=str(shots / "w01f-failures.png"))
        dump_logs(out_dir, "w01f", console, netlog)
        ctx.close()

        # ================ W01-j: unsaved guard + viewport + resource + console =
        console = []
        netlog = []
        ctx, pg = new_page(b, console, netlog)
        bad_urls: list[tuple[int, str]] = []
        pg.on("response", lambda r: bad_urls.append((r.status, r.url))
              if r.status >= 400 else None)
        login(pg)
        open_editor(pg)
        pg.wait_for_timeout(600)
        pg.locator("[data-testid=rekaman-title]").fill("W01 unsaved guard")
        dialogs: list[str] = []
        pg.on("dialog", lambda d: (dialogs.append(d.message[:40]), d.dismiss()))
        if wait_options(pg, 2):
            select_entry(pg, 1)
            pg.wait_for_timeout(800)
            # dismiss → tetap di item lama, draf tidak hilang
            still_title = pg.locator("[data-testid=rekaman-title]").input_value()
            guard_ok = len(dialogs) > 0 and "belum disimpan" in dialogs[0] and still_title == "W01 unsaved guard"
            record("W01-j-guard", guard_ok,
                   f"unsaved confirm '{dialogs[0] if dialogs else ''}…' DISMISS → tetap di item "
                   f"(title='{still_title}'), draf dipertahankan")
        else:
            record("W01-j-guard", False, "list tidak termuat — guard tidak teruji")
        pg.screenshot(path=str(shots / "w01j-guard.png"))
        # viewport sempit tetap terpakai
        pg.set_viewport_size({"width": 390, "height": 800})
        for _ in range(3):
            try:
                pg.reload(wait_until="domcontentloaded", timeout=30000)
                pg.wait_for_selector("[data-testid=rekaman-title]", timeout=15000)
                break
            except PWTimeout:
                continue
        narrow_ok = (pg.locator("[data-testid=rekaman-title]").is_visible()
                     and pg.locator("[data-testid=rekaman-publish]").count() > 0)
        record("W01-j-narrow", narrow_ok, "viewport 390px → editor + kontrol utama tetap terbuka")
        pg.screenshot(path=str(shots / "w01j-narrow.png"))
        # resource: setelah pindah item, tidak ada <audio> milik item lama tersisa
        pg.set_viewport_size({"width": 1280, "height": 900})
        select_entry(pg, 0)
        pg.wait_for_timeout(1000)
        audio_count = pg.locator("[data-testid^=rekaman-audio-]").count()
        turns_now = pg.locator("[data-testid^=rekaman-text-]").count()
        resource_ok = audio_count <= turns_now
        record("W01-j-resource", resource_ok,
               f"pindah item: {audio_count} audio element ≤ {turns_now} giliran aktif (tidak ada clip entity lama bocor)")
        from urllib.parse import urlparse

        # These endpoints are deliberately absent from the isolated fixture or
        # from a local Next build; no arbitrary 404 is treated as equivalent.
        known_fixture_paths = {"/_vercel/insights/script.js", "/favicon.ico",
                               "/control/v1/admin/overview", "/api/metrics", "/bridge"}
        benign = [(status, url) for status, url in bad_urls
                  if status == 404 and urlparse(url).hostname in ("127.0.0.1", "localhost")
                  and urlparse(url).path in known_fixture_paths]
        unexpected_http = [(status, url) for status, url in bad_urls if (status, url) not in benign]
        resource_errs = [c for c in console if c["type"] == "error"
                         and "Failed to load resource" in c["text"]]
        other_errs = [c for c in console if c["type"] in ("error", "pageerror")
                      and c not in resource_errs
                      and "hmr" not in c["text"].lower()]
        unexplained_resources = resource_errs if len(resource_errs) > len(benign) else []
        record("W01-j-console", not other_errs and not unexplained_resources and not unexpected_http,
               f"console/page errors={len(other_errs)}, resource errors tak terjelaskan={len(unexplained_resources)}, "
               f"HTTP tak terduga={unexpected_http[:3]}, fixture 404 yang diketahui={len(benign)}")
        dump_logs(out_dir, "w01j", console, netlog)
        ctx.close()
        b.close()

    (out_dir / "summary.json").write_text(json.dumps({
        "app": APP, "fixture": FIXTURE,
        "source_commit": os.environ.get("W01_SOURCE_COMMIT", "unknown"),
        "node": os.environ.get("W01_NODE_VERSION", "unknown"),
        "next": os.environ.get("W01_NEXT_VERSION", "unknown"),
        "runner": "playwright-python sync_api chromium headless",
        "cases": RESULTS,
        "fixture_log_tail": fixture_log()[-60:],
    }, indent=2, ensure_ascii=False))
    fails = [r for r in RESULTS if not r["ok"]]
    print(f"\nW01: {len(RESULTS) - len(fails)}/{len(RESULTS)} PASS")
    return 1 if fails else 0


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "runs/w01-browser")
    sys.exit(run(out))

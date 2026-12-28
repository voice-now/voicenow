"""Paket kanal omnichannel D-24.

Isi:

* :mod:`src.channels.base` — kontrak `ChannelAdapter` (tanpa import vendor).
* :mod:`src.channels.whatsapp_meta` — implementasi aktif Meta WhatsApp Cloud API
  (Messaging + Coexistence + kendali Calling yang masih fail-closed).
* :mod:`src.channels.meta_social` — helper bersama Meta-social (signature,
  dedup, echo, jendela 24 jam, Send API) untuk Messenger dan Instagram DM.
* :mod:`src.channels.messenger` — adapter aktif setup manual Meta Page.
* :mod:`src.channels.instagram` — adapter aktif Instagram DM (akun Professional
  yang tertaut ke Meta Page).
* :mod:`src.channels.tiktok` — seam non-aktif ("Segera Hadir").
* :mod:`src.channels.registry` — lookup adapter + katalog kanal untuk UI.
* :mod:`src.channels.gate` — usage gate + concurrency cap (fail-closed).

Submodul sengaja **tidak** diimpor otomatis di sini: pemanggil mengimpor modul
yang dibutuhkannya (`from src.channels.gate import preflight`) supaya paket ini
tetap bebas efek samping dan tanpa siklus import.

Paket ini tidak boleh mengimpor `src.unified_server`, `src.tenant_bridge`, atau
modul legacy QR/Playwright mana pun.
"""

from __future__ import annotations

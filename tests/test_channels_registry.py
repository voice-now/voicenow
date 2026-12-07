"""Registry katalog kanal: WhatsApp aktif, tiga kanal lain "Segera Hadir"."""

from __future__ import annotations

import asyncio

import pytest

from src.channels import registry
from src.channels.base import ChannelNotEnabled


def test_catalog_marks_only_whatsapp_active():
    rows = {row["kind"]: row for row in registry.channel_catalog()}
    assert rows["whatsapp"]["active"] is True
    assert rows["whatsapp"]["coming_soon"] is False
    for kind in ("messenger", "instagram", "tiktok"):
        assert rows[kind]["active"] is False
        assert rows[kind]["coming_soon"] is True
        assert rows[kind]["send_supported"] is False
        assert "Segera Hadir" in rows[kind]["notes"]


def test_catalog_order_starts_with_the_active_channel():
    kinds = [row["kind"] for row in registry.channel_catalog()]
    assert kinds == list(registry.CATALOG_ORDER)
    assert kinds[0] == "whatsapp"
    assert len(kinds) == 4


def test_active_channels_only_whatsapp():
    assert [adapter.kind for adapter in registry.active_channels()] == ["whatsapp"]
    assert registry.is_active("whatsapp") is True
    assert registry.is_active("instagram") is False
    assert registry.is_active("tidak-ada") is False


def test_get_adapter_unknown_channel_raises_typed_error():
    with pytest.raises(ChannelNotEnabled):
        registry.get_adapter("telegram")
    assert registry.adapter_or_none("telegram") is None


@pytest.mark.parametrize("kind", ["messenger", "instagram", "tiktok"])
def test_stub_adapters_do_not_claim_to_work(kind):
    adapter = registry.get_adapter(kind)
    assert adapter.capabilities().active is False
    with pytest.raises(ChannelNotEnabled):
        adapter.parse_inbound({"object": "page"}, tenant_id="t")
    with pytest.raises(ChannelNotEnabled):
        asyncio.run(adapter.send_text({"tenant_id": "t"}, "628111", "halo"))


def test_voice_capability_is_frozen_but_availability_is_gated(monkeypatch):
    monkeypatch.delenv("META_CALLING_ENABLED", raising=False)
    rows = {row["kind"]: row for row in registry.channel_catalog()}
    # Katalog beku: kanal WhatsApp mendukung suara...
    assert rows["whatsapp"]["voice"] is True
    # ...tetapi ketersediaan runtime tetap fail-closed (Calling API belum terbukti).
    assert rows["whatsapp"]["voice_available"] is False

    monkeypatch.setenv("META_CALLING_ENABLED", "1")
    rows = {row["kind"]: row for row in registry.channel_catalog()}
    assert rows["whatsapp"]["voice_available"] is True

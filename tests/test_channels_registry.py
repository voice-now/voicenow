"""Registry katalog kanal: webchat/WhatsApp/Messenger/Instagram DM aktif, TikTok "Segera Hadir"."""

from __future__ import annotations

import asyncio

import pytest

from src.channels import registry
from src.channels.base import ChannelNotEnabled


def test_catalog_marks_active_social_channels_and_tiktok_coming_soon():
    rows = {row["kind"]: row for row in registry.channel_catalog()}
    assert rows["webchat"]["active"] is True
    assert rows["webchat"]["coming_soon"] is False
    assert rows["webchat"]["send_supported"] is True
    assert rows["whatsapp"]["active"] is True
    assert rows["whatsapp"]["coming_soon"] is False
    assert rows["messenger"]["active"] is True
    assert rows["messenger"]["coming_soon"] is False
    assert rows["messenger"]["send_supported"] is True
    assert rows["instagram"]["active"] is True
    assert rows["instagram"]["coming_soon"] is False
    assert rows["instagram"]["send_supported"] is True
    assert "Segera Hadir" not in rows["instagram"]["notes"]
    assert rows["tiktok"]["active"] is False
    assert rows["tiktok"]["coming_soon"] is True
    assert rows["tiktok"]["send_supported"] is False
    assert "Segera Hadir" in rows["tiktok"]["notes"]


def test_catalog_order_starts_with_the_active_channel():
    kinds = [row["kind"] for row in registry.channel_catalog()]
    assert kinds == list(registry.CATALOG_ORDER)
    # Web chat leads: it is the channel a fresh install can use with no
    # third-party account.
    assert kinds[0] == "webchat"
    assert kinds[1] == "whatsapp"
    assert len(kinds) == 5


def test_active_channels_include_messenger_and_instagram():
    assert [adapter.kind for adapter in registry.active_channels()] == [
        "webchat",
        "whatsapp",
        "messenger",
        "instagram",
    ]
    assert registry.is_active("webchat") is True
    assert registry.is_active("whatsapp") is True
    assert registry.is_active("messenger") is True
    assert registry.is_active("instagram") is True
    assert registry.is_active("tidak-ada") is False


def test_get_adapter_unknown_channel_raises_typed_error():
    with pytest.raises(ChannelNotEnabled):
        registry.get_adapter("telegram")
    assert registry.adapter_or_none("telegram") is None


@pytest.mark.parametrize("kind", ["tiktok"])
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

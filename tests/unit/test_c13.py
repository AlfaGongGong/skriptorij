from pathlib import Path

import network.provider_router as pr


def test_call_provider_uklonjen():
    assert not hasattr(pr, "call_provider")
    assert hasattr(pr, "_call_ai_engine")


def test_kljuc_se_skracuje_na_4_znaka():
    assert "api_key[-6:]" not in Path("network/http_client.py").read_text("utf-8")

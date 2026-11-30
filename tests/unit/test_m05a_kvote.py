def test_verifier_ne_dobiva_manji_limit():
    from network.provider_router import _resolve_model_generation_params as r
    assert r("VERIFIER", "gemini-3.5-flash", 0.05, 2500)[1] == 2500
    assert r("VERIFIER", "gemma-4-26b-a4b-it", 0.05, 2500)[1] == 2500
    assert r("VERIFIER", "mistral-small-latest", 0.05, 2500)[1] == 2500


def test_ostale_uloge_nepromijenjene():
    from network.provider_router import _resolve_model_generation_params as r
    assert r("LEKTOR", "gemini-nepoznat", 0.5, 2800)[1] == 2200
    assert r("SCORER", "gemini-3.5-flash", 0.05, 256)[1] == 256


def test_statistika_odvaja_ishode_od_providera(monkeypatch):
    import network.provider_router as pr
    monkeypatch.delenv("BOOKLYFI_G16_STAT", raising=False)
    pr._G16_DELTA.clear()
    pr._G16_N[0] = 1
    pr._g16_zapisi("PREVODILAC", None, "CONTENT_FILTER", 1.0)
    pr._g16_zapisi("PREVODILAC", None, "N/A", 1.0)
    pr._g16_zapisi("PREVODILAC", "tekst", "GEMINI-gemini-3.5-flash", 1.0)
    kljucevi = set(pr._G16_DELTA)
    pr._G16_DELTA.clear()
    assert "PREVODILAC|ISHOD_CONTENT_FILTER" in kljucevi
    assert "PREVODILAC|ISHOD_NA" in kljucevi
    assert "PREVODILAC|GEMINI" in kljucevi
    assert "PREVODILAC|N" not in kljucevi

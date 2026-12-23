import importlib

import pytest

UKLONJENO = {
    "processing.workers": ["_ucitaj_glosar", "_glosar_u_prompt", "_je_toc_fajl"],
    "network.provider_router": ["EXCLUDE_FROM_ROTATION"],
    "network.rate_limiter": ["_ensure_provider_lock", "_PROVIDER_LOCKS"],
    "network.model_discovery": ["set_model_latency"],
    "core.text_utils": ["_booklyfi_fix_spojnice", "_navodnici_u_tekstu"],
    "core.prompts": ["VALIDATOR_SYS", "LEKTOR_TEMPLATE_GEMMA"],
    "core.quality": ["_scoruj_batch", "get_tracker"],
    "network.quota_tracker": [],
    "api_fleet": ["ROLE_PREFERRED_PROVIDERS"],
    "core.engine": [],
}


@pytest.mark.parametrize("modul", sorted(UKLONJENO))
def test_modul_se_uvozi_bez_mrtvog_koda(modul):
    m = importlib.import_module(modul)
    for ime in UKLONJENO[modul]:
        assert not hasattr(m, ime), ime

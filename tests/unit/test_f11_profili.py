import re

from core import model_profiles as M


def test_vlastiti_profili_nisu_prepisani_aliasom():
    for k in ("gemini_25_flash", "gemma3_27b", "llama33_70b_groq", "mistral_large", "gemma4_26b"):
        assert M.PROFILI[k].ime == k


def test_gemma3_blacklist_vrijedi():
    p = M.get_profil("gemma3_27b")
    assert "prevodilac" in p.blacklisted_roles and p.preferred_roles == []
    assert all(x.ime != "gemma3_27b" for x in M.get_profili_za_ulogu("prevodilac"))


def test_get_profil_ima_rezervni_profil(monkeypatch):
    monkeypatch.setattr(M, "_provider_fallback_profil", lambda ime: M.PROFILI["gemini"])
    assert M.get_profil("nepoznat-model-x") is M.PROFILI["gemini"]


def test_nema_duplikata_za_ulogu():
    lst = M.get_profili_za_ulogu("prevodilac")
    assert len(lst) == len({id(p) for p in lst})


def test_anti_patterni_samo_pocetak_ili_ograda():
    for p in M.PROFILI.values():
        for a in p.anti_patterne:
            s = re.sub(r"^\(\?[a-z]+\)", "", a)
            assert s.startswith("^") or "```" in s, (p.ime, a)


def test_rijeci_ostaju_u_prijevodu():
    from processing import workers as W

    t = "<p>Znao je da dolazi. Video sam ga. Sreo je neverovatno malo ljudi.</p>"
    for m in ("groq", "gemini", "gemini_25_flash", "gemma4_26b"):
        assert W._ocisti_anti_patterne(t, m) == t


def test_meta_uvod_se_uklanja_ali_naravno_u_tekstu_ostaje():
    from processing import workers as W

    assert W._ocisti_anti_patterne("Naravno, evo prijevoda:\n<p>Naravno, rekao je.</p>", "gemini") == "<p>Naravno, rekao je.</p>"
    t2 = "<p>Naravno, rekao je.</p>\n<p>Evo ga.</p>"
    assert W._ocisti_anti_patterne(t2, "gemini") == t2
    assert "```" not in W._ocisti_anti_patterne("```html\n<p>x</p>\n```", "gemini")

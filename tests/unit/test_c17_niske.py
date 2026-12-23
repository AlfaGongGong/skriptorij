from core.kalkovi.rod_detektor import _prosiri_imena
from core.lore import primijeni_kanon


def test_kanon_s_kesom():
    t = {"Ring": {"hr": "prsten", "odbacene_varijante": ["karika"]}}
    for _ in range(2):
        assert primijeni_kanon("<p>Karika i karika</p>", t) == ("<p>Prsten i prsten</p>", 2)


def test_ime_iz_punog_imena():
    r = _prosiri_imena({"Katherine Ancrath": "Ž", "Lord Snow": "M", "Ana Kos": "Ž", "Ana Babić": "M"})
    assert r["Katherine"] == "Ž"
    assert "Lord" not in r and "Ana" not in r


def test_uvozi_nakon_brisanja():
    import core.kalkovi.da_konjugator
    import core.kalkovi.engine
    import core.kalkovi.morfologija_blacklist
    import core.skip_oracle
    import core.verifier  # noqa: F401

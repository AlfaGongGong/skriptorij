"""Prevedeni pojmovi u potpunom prijevodu nisu nestala imena."""
from core.strukturna_kapija import provjeri

EN = "<p>" + "He went to the University and the Mess with Sympathy near the Mains. " * 12 + "</p>"


def test_potpun_prijevod_prolazi():
    hr = "<p>" + "Otišao je na sveučilište i u menzu sa simpatijom pokraj glavne zgrade, posve polako. " * 12 + "</p>"
    assert not any("imena" in r for r in provjeri(EN, hr))


def test_kratak_prijevod_se_i_dalje_odbija():
    assert any("imena" in r for r in provjeri(EN, "<p>Otišao je.</p>"))

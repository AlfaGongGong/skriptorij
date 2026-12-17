import pytest

from core.kalkovi.engine import kalkovi_engine
from core.text_utils import _automatska_korekcija


def izlaz(t):
    return kalkovi_engine.primijeni(t)[0]


@pytest.mark.parametrize("recenica", [
    "U odnosu na prošlu godinu.",
    "Na temelju toga.",
    "Malo po malo.",
    "U zavisnosti od vremena.",
    "Po pitanju novca.",
])
def test_fraze_ne_kvare_padez(recenica):
    assert izlaz(recenica) == recenica


def test_da_ne_nestaje_ispred_prezenta():
    assert "da ode" in izlaz("Nije bio u mogućnosti da ode.")
    assert "da ode" in _automatska_korekcija("<p>Morao je da ode.</p>")


def test_infinitiv_se_i_dalje_ispravlja():
    assert "moći doći" in izlaz("Htio je biti u mogućnosti doći.")


def test_nema_dva_se_i_je_ostaje():
    assert izlaz("Tada se sjetio da je zaboravio ključ.").count("se ") == 1
    assert "Čekao je" in izlaz("Čekao je na jedan znak.")

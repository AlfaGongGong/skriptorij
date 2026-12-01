from core.kalkovi.engine import KalkoviEngine
from core.kalkovi.ekavizmi import EKAVIZMI

_E = KalkoviEngine([(p, r, "ekavizmi") for p, r, _ in EKAVIZMI])


def _p(s):
    return _E.primijeni(s)[0]


def test_ne_dira_ispravno():
    for s in [
        "Novi CEO je stigao.",
        "Pogledao je video na telefonu.",
        "Vera je ušla u sobu.",
        "Upalio je svetlo.",
        "Svetla grada su blještala.",
    ]:
        assert _p(s) == s, (s, _p(s))


def test_vjera_i_video_glagol():
    assert _p("Njegova vera je jaka.") == "Njegova vjera je jaka."
    assert _p("Nisam video ništa.") == "Nisam vidio ništa."
    assert _p("Video sam ga.") == "Vidio sam ga."
    assert _p("Ceo dan je prošao.") == "Cijeli dan je prošao."


def test_pobeda():
    assert _p("U pobedi nema radosti.") == "U pobjedi nema radosti."
    assert _p("Neka pobedi u borbi.") == "Neka pobijedi u borbi."
    assert _p("Pobednički govor.") == "Pobjednički govor."


def test_dopuna():
    assert _p("Želeo je da vidi.") == "Želio je da vidi."
    assert _p("Razumeo je svet.") == "Razumio je svijet."
    assert _p("Hteo je videti more.") == "Htio je vidjeti more."
    assert _p("Lepa reka i beli sneg.") == "Lijepa rijeka i bijeli snijeg."


def test_slozeni_izrazi_i_dalje_rade():
    assert _p("Pre toga je došao.") == "Prije toga je došao."
    assert _p("Nema mesta.") == "Nema mjesta."

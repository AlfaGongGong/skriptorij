from epub.redni import popravi, popravi_poglavlja


def test_broj_koji_iskace_iz_niza():
    n = ["OSAMNAESTO", "Prolog", "DEVEDESET DEVETO", "DVADESETO"]
    assert popravi(n) == ["OSAMNAESTO", "Prolog", "DEVETNAESTO", "DVADESETO"]


def test_podnaslov_i_trece():
    assert popravi(["Drugo", "Deveto – Vatra", "Četvrto"])[1] == "Treće – Vatra"


def test_ispravan_niz_i_novi_dio_ostaju():
    n = ["DVADESET DEVETO", "TRIDESETO", "PRVO", "DRUGO"]
    assert popravi(n) == n


def test_h1_u_datoteci():
    pog = [{"_ima_h1": True, "naslov": t, "full_path": str(i)} for i, t in enumerate(["PRVO", "DEVETO", "TREĆE"])]
    f = {str(i): ("<h1>%s</h1>" % p["naslov"]).encode() for i, p in enumerate(pog)}
    assert popravi_poglavlja(pog, f) == [("DEVETO", "DRUGO")]
    assert f["1"].decode() == "<h1>DRUGO</h1>"

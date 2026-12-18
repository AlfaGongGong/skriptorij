import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from processing import parallel as P
from processing import workers as W


class _Fleet:
    def get_total_active_keys(self):
        return 2


class _Eng:
    def __init__(self, ishodi):
        self.fleet = _Fleet()
        self.ishodi = list(ishodi)
        self.poziva = 0
        self.checkpoint_dir = Path("/nepostojeci")
        self.shared_stats = {}

    def log(self, *a, **k):
        pass

    async def process_chunk_with_ai(self, chunk, p, n, idx, fn):
        self.poziva += 1
        r = self.ishodi.pop(0) if self.ishodi else "ok"
        if isinstance(r, Exception):
            raise r
        return (None, "TRUNCATED") if r is None else (r, "T")


def _run(ishodi):
    stara_pauza, P._RETRY_PAUZA = P._RETRY_PAUZA, 0
    stari_prolaz, P._DRUGI_PROLAZ = P._DRUGI_PROLAZ, 0
    try:
        e = _Eng(ishodi)
        ap = P.AdaptiveParallelism(e)
        ap._human_delay = (0, 0)
        res = asyncio.run(ap.process_chunks_parallel(["x"], "f.html", lambda c, i: "", lambda c, i: ""))
    finally:
        P._RETRY_PAUZA, P._DRUGI_PROLAZ = stara_pauza, stari_prolaz
    return e, res


def test_iznimka_se_ponavlja_pa_uspije():
    e, res = _run([RuntimeError("mreza"), RuntimeError("mreza"), "tekst"])
    assert e.poziva == 3 and res[0][0] == "tekst"


def test_iznimka_odustane_nakon_limita():
    e, res = _run([RuntimeError("mreza")] * 20)
    assert e.poziva == 1 + P._MAX_PONOVNIH
    assert res[0] == (None, "ERROR")


def test_marker_za_gresku_ne_ide_u_chk():
    assert W._marker_u_chk_dopusten("ERROR") is False
    assert W._marker_u_chk_dopusten("TRUNCATED") is True
    assert W._marker_u_chk_dopusten("N/A") is True


class _E:
    def __init__(self, g):
        self.glosar_tekst = g


def _p(t, pr):
    return {"termin_original": t, "preporuka": pr}


def test_najvise_tri_korekcije_po_poglavlju():
    e = _E("Alpha -> A\nBeta -> B\nGamma -> G\nDelta -> D\nEpsilon -> E")
    n = W._primijeni_korekcije_glosara(
        e, [_p("Alpha", "Alfa"), _p("Beta", "Beta2"), _p("Gamma", "Gama"), _p("Delta", "Delta2"), _p("Epsilon", "Eps")], "c1.html"
    )
    assert n == 3
    assert e.glosar_tekst.count(W._KOREKCIJA_OZNAKA) == 3


def test_nepoznat_termin_se_ne_dodaje():
    e = _E("Alpha -> A")
    assert W._primijeni_korekcije_glosara(e, [_p("Zeta", "Z")], "c.html") == 0
    assert e.glosar_tekst == "Alpha -> A"


def test_krivi_tipovi_i_duljine_se_odbijaju():
    e = _E("Alpha -> A")
    lose = [
        {"termin_original": "Alpha", "preporuka": ["x"]},
        _p("Alpha", "Alpha"),
        _p("Alpha", "x" * 500),
        _p("Alpha", "dva\nreda"),
        "nije dict",
    ]
    assert W._primijeni_korekcije_glosara(e, lose, "c.html") == 0
    assert e.glosar_tekst == "Alpha -> A"


def test_ukupni_rast_je_ogranicen():
    g = "Alpha -> A\n" + "".join(f"t{i} -> x {W._KOREKCIJA_OZNAKA} c{i}.html]\n" for i in range(W._KOREKCIJA_MAX_UKUPNO))
    e = _E(g)
    assert W._primijeni_korekcije_glosara(e, [_p("Alpha", "Alfa")], "c.html") == 0


def test_ista_korekcija_se_ne_dupla():
    e = _E("Alpha -> A")
    assert W._primijeni_korekcije_glosara(e, [_p("Alpha", "Alfa")], "c.html") == 1
    assert W._primijeni_korekcije_glosara(e, [_p("Alpha", "Alfa")], "c.html") == 0

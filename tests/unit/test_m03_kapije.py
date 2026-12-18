from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EN = ("The man was in the house and he said that it was not the right time. "
      "She had been to the town with her father and they were all of the same mind.")


class _Lazni:
    def __init__(self, d):
        self.checkpoint_dir = d
        self.logovi = []

    def log(self, poruka, nivo="info"):
        self.logovi.append(poruka)

    def _atomic_write(self, p, s):
        p.write_text(s, "utf-8")


def test_kapija_odbija_dvaput_pa_prihvaca(monkeypatch, tmp_path):
    import processing.pipeline as pl
    monkeypatch.setattr(pl, "_hr_oznaci", lambda *a, **k: None)
    s = _Lazni(tmp_path)
    assert pl._kapija_odbij(s, "f", 1) is True
    assert pl._kapija_odbij(s, "f", 1) is True
    assert pl._kapija_odbij(s, "f", 1) is False


def test_chk_write_brise_brojac(tmp_path):
    import processing.pipeline as pl
    s = _Lazni(tmp_path)
    s._kapija_br = {("f", 1): 2, ("f", 2): 1}
    pl._chk_write(s, "f", 1, "<p>tekst bloka koji je prihvacen</p>")
    assert ("f", 1) not in s._kapija_br
    assert s._kapija_br[("f", 2)] == 1


def test_en_recenice_idu_kroz_kapija_odbij(monkeypatch, tmp_path):
    # [S05] R2-10: lektura i prijevod dijele _kapija_en_rec, a ona ide kroz _kapija_odbij
    import inspect

    import processing.pipeline as pl
    monkeypatch.setattr(pl, "_hr_oznaci", lambda *a, **k: None)
    monkeypatch.setattr(pl, "_en_recenice", lambda t: 3)
    s = _Lazni(tmp_path)
    s.chunk_skips = 0
    r = [pl._kapija_en_rec(s, "x", "f", 1, "prijevodu") for _ in range(3)]
    assert r == ["EN_REC", "EN_REC", None]
    assert inspect.getsource(pl.process_chunk_with_ai).count("_kapija_en_rec(self") == 2


def test_popravak_kapija_odbija_en_recenice():
    from core.popravak_kapija import prihvatljiv
    ok, razlozi = prihvatljiv("<p>" + EN + "</p>", "<p>" + EN + "</p>", None, None)
    assert not ok
    assert any("EN recenice" in r for r in razlozi), razlozi

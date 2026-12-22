import json
import os
import sys

KORIJEN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if KORIJEN not in sys.path:
    sys.path.insert(0, KORIJEN)

from core import qa_benchmark as qb  # noqa: E402

TEKST = "Ovo je dovoljno dug ispravan hrvatski tekst koji ima više od šezdeset znakova."


def test_html_atributi_nisu_greska():
    r = qb.analiziraj_blok('<p class="tekst">Ona je otišla kući i zatvorila vrata.</p>')
    assert r["greske"]["tipografija"] == []
    assert r["benchmark_score"] == 10.0


def test_ispravne_fraze_se_ne_kaznjavaju():
    t = ("<p>Prema tome, u cilju dogovora, svakome je rekao. Uspio je da dođe, "
         "na osnovu toga pokušao je da ode.</p>")
    r = qb.analiziraj_blok(t)
    assert r["greske"]["kalkovi"] == []
    assert r["greske"]["ekavizmi"] == []


def test_pravi_ekavizam_i_kalk_se_hvataju():
    r = qb.analiziraj_blok("<p>Dete je kazalo: bio je u stanju da ode.</p>")
    assert r["ima_ekavizama"] and r["ima_kalkova"]


def test_pravi_ascii_navodnici_se_hvataju():
    r = qb.analiziraj_blok('<p>Rekao je "idemo odmah" i otišao.</p>')
    assert r["ima_tipografije"]


def test_mrtvi_popisi_obrisani():
    assert not hasattr(qb, "_EKAVIZMI")
    assert not hasattr(qb, "_EKAVIZMI_JEKAVSKI")


def test_ucitavanje_chk(tmp_path):
    (tmp_path / "pog1.xhtml_blok_3.chk").write_text(
        "<!-- chunk_sha:v2:a:b:c -->\n<p>" + TEKST + "</p>", encoding="utf-8")
    (tmp_path / "pog1.xhtml_blok_4.chk").write_text(
        json.dumps({"finalno_polirano": "<p>" + TEKST + "</p>", "x": 1}), encoding="utf-8")
    (tmp_path / "pog1.xhtml_blok_4.prevod.chk").write_text("<p>" + TEKST + "</p>", encoding="utf-8")
    (tmp_path / "pog1.xhtml_blok_5.chk").write_text('{"finalno_polirano": "abc', encoding="utf-8")
    (tmp_path / "quality_scores.json").write_text(
        json.dumps({"pog1.xhtml_blok_3": 9.1, "pog1.xhtml_blok_4": {"score": 7.5}}), encoding="utf-8")
    lst = qb._ucitaj_chunkove("pog1.epub", chk_dir=tmp_path)
    assert [c["chunk_idx"] for c in lst] == [3, 4]
    assert all(c["poglavlje"] == "pog1.xhtml" for c in lst)
    assert "chunk_sha" not in lst[0]["tekst"]
    assert '"x"' not in lst[1]["tekst"]
    qs = qb._ucitaj_quality_scores(tmp_path / "quality_scores.json")
    assert qb._ocjena_za_blok(qs, lst[0], "pog1") == 9.1
    assert qb._ocjena_za_blok(qs, lst[1], "pog1") == 7.5


def test_uzorak_je_stabilan():
    lst = [{"kljuc": f"p.xhtml_blok_{i}", "poglavlje": "p.xhtml", "chunk_idx": i} for i in range(50)]
    a = qb._izaberi_uzorak(lst, "k")
    b = qb._izaberi_uzorak(list(reversed(lst)), "k")
    assert len(a) == qb.UZORAKA_PO_KNJIZI
    assert [c["kljuc"] for c in a] == [c["kljuc"] for c in b]


def test_trend_ocjena():
    pret = {"summary": {"avg_benchmark_score": 7.0, "pct_ekavizmi": 20.0, "pct_kalkovi": 5.0}}
    nov = {"summary": {"avg_benchmark_score": 8.0, "pct_ekavizmi": 10.0, "pct_kalkovi": 15.0}}
    p = qb._generisi_trend_report(nov, pret)["promjene"]
    assert p["avg_benchmark_score"]["ocjena"] == "bolje"
    assert p["pct_ekavizmi"]["ocjena"] == "bolje"
    assert p["pct_ekavizmi"]["trend"] == "↓"
    assert p["pct_kalkovi"]["ocjena"] == "gore"


def test_cijeli_prolaz_i_trend(tmp_path, monkeypatch):
    chk = tmp_path / "chk"
    chk.mkdir()
    for i in range(25):
        (chk / f"p.xhtml_blok_{i}.chk").write_text("<p>" + TEKST + f" Blok {i}.</p>", encoding="utf-8")
    logs = tmp_path / "logs"
    logs.mkdir()
    monkeypatch.setattr(qb, "_LOGS_DIR", logs)
    m = qb.QABenchmark()
    r1 = m.analiziraj_fajl("knjiga.epub", chk_dir=chk)
    r2 = m.analiziraj_fajl("knjiga.epub", chk_dir=chk)
    assert r1["summary"]["ukupno_uzoraka"] == 20
    assert [u["kljuc"] for u in r1["uzorci"]] == [u["kljuc"] for u in r2["uzorci"]]
    assert r1["trend"]["status"] == "prvi_baseline"
    assert r2["trend"]["status"] == "usporedba"
    assert not list(logs.glob("*.tmp"))


def test_run_poziva_mjerac_za_knjigu(tmp_path, monkeypatch):
    import run

    pozivi, logovi = [], []
    monkeypatch.delenv("BOOKLYFI_QA", raising=False)
    monkeypatch.setattr(
        qb.qa_benchmark, "analiziraj_fajl", lambda **k: pozivi.append(k) or {"greska": "nema blokova"}
    )

    class Motor:
        book_path = str(tmp_path / "knjiga.epub")
        checkpoint_dir = tmp_path

        def log(self, poruka, *a):
            logovi.append(poruka)

    run._qa_mjerac_kraj_knjige(Motor())
    assert pozivi == [{"file_name": "knjiga.epub", "chk_dir": tmp_path}]
    assert "nema blokova" in logovi[0]
    monkeypatch.setenv("BOOKLYFI_QA", "0")
    run._qa_mjerac_kraj_knjige(Motor())
    assert len(pozivi) == 1

"""Blok koji padne cijeli dovrsava se po odlomcima; oznaka ostaje samo na dijelu koji ne prolazi."""
import asyncio
import inspect

from core.dovrsi_blok import dovrsi, dovrsi_sve

EN = ('<div class="x"><h2>The Road</h2><p>He walked down the <i>old</i> road.</p>'
      '<p>BADPART happened there.</p><img src="a.png"/></div>')


class _Motor:
    def __init__(self, pada="BADPART"):
        self.pada, self.pozivi = pada, 0

    async def _call_ai_engine(self, prompt, i, **k):
        self.pozivi += 1
        t = prompt.split("\n", 1)[1]
        if self.pada in t:
            return None, "ALL_FAILED"
        return t.replace("The Road", "Cesta").replace("He walked down the", "Hodao je").replace(" road.", " cestom."), "L"

    def _get_prevodilac_prompt(self, **k):
        return "s"

    def _extract_relevant_glossary(self, c):
        return ""

    def log(self, *a):
        pass


def test_samo_los_dio_ostaje_oznacen():
    r = asyncio.run(dovrsi(_Motor(), EN, 0, "c.html"))
    assert "Cesta" in r and "Hodao je <i>old</i> cestom." in r
    assert r.count("[[NEPREVEDENO") == 1 and "BADPART" in r and '<img src="a.png"/>' in r


def test_sve_uspije_bez_oznake():
    r = asyncio.run(dovrsi(_Motor(pada="@@@"), EN, 0, "c.html"))
    assert "NEPREVEDENO" not in r


def test_nista_ne_prodje_ostaje_stari_put_i_ne_vrti_se():
    m = _Motor(pada="")
    assert asyncio.run(dovrsi(m, "<p>Aa bb.</p>" * 20, 0, "c.html")) is None
    assert m.pozivi <= 30


def test_blok_bez_slova_ostaje_kakav_je():
    m = _Motor()
    assert asyncio.run(dovrsi(m, '<p><img src="a.png"/></p>', 0, "c.html")) == '<p><img src="a.png"/></p>'
    assert m.pozivi == 0


def test_radnik_zove_prije_oznake():
    from processing import workers

    src = inspect.getsource(workers.process_single_file_worker)
    assert src.index("await dovrsi_sve(") < src.index("final_parts = []")
    results = [("<p>ok</p>", "L")]
    asyncio.run(dovrsi_sve(_Motor(), ["<p>ok</p>"], results, "c.html"))
    assert results == [("<p>ok</p>", "L")]

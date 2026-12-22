"""C03: preseljenje baze primjera i sidra u guide-u."""
import json

from core import epub_popravci as ep
from core import few_shot_global as fs


def test_baza_se_preseli_i_stara_ostane(tmp_path, monkeypatch):
    stara = tmp_path / "few_shot_abercombie.json"
    stara.write_text(json.dumps([{"en": "a", "bs": "b", "score": 9.5}]), "utf-8")
    monkeypatch.setattr(fs, "FEW_SHOT_PATH", tmp_path / "few_shot_primjeri.json")
    assert [s["en"] for s in fs.load_shots()] == ["a"]
    assert (tmp_path / "few_shot_primjeri.json").exists()
    assert stara.exists()


def _guide(frag, html):
    opf = f'<reference type="text" href="a.xhtml#{frag}"/>'
    return ep.popravi_guide(opf, "content.opf", {"a.xhtml"}, lambda _: html.encode())


def test_jednostruki_navodnik_se_priznaje():
    opf, st = _guide("s1", "<p id='s1'>x</p>")
    assert "#s1" in opf and st["skinut"] == 0


def test_data_id_nije_sidro():
    opf, st = _guide("s1", '<p data-id="s1">x</p>')
    assert "#s1" not in opf and st["skinut"] == 1

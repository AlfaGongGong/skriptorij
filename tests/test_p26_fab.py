from pathlib import Path


def test_bez_plutajuceg_gumba_revizije():
    s = (Path(__file__).resolve().parent.parent / "templates" / "index.html").read_text("utf-8")
    assert "p26-revizija-fab" not in s
    assert s.count('href="/revizija"') == 1
    assert s.index('id="tab-quality"') < s.index('href="/revizija"') < s.index('id="tab-history"')

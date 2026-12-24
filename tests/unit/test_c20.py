"""C20 (R18b-8): automatska stilizacija se ne preskace nakon pada ni nakon novog prijevoda."""
import os
import time

from api.routes import qualities as q


def test_nakon_pada_automatski_pokusaj_prolazi():
    k = "c20_pad.epub"
    q._STIL_ZAVRSENO.pop(k, None)
    assert q._stil_pocni(k, True) is None
    q._stil_kraj(k, False)
    assert q._stil_pocni(k, True) is None
    q._stil_kraj(k)
    assert q._stil_pocni(k, True)


def test_novija_knjiga_se_ne_preskace(tmp_path):
    f = tmp_path / "k.epub"
    f.write_bytes(b"x")
    k = str(f)
    os.utime(k, (time.time() - 100, time.time() - 100))
    assert q._stil_pocni(k, True) is None
    q._stil_kraj(k)
    assert q._stil_pocni(k, True)
    os.utime(k, (time.time() + 100, time.time() + 100))
    assert q._stil_pocni(k, True) is None
    q._stil_kraj(k)

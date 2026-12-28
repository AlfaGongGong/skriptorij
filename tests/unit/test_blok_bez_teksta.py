"""Blok bez ijednog slova prepisuje se bez poziva modela."""
import asyncio
from types import SimpleNamespace

from processing import pipeline as P


def test_slika_se_prepisuje(tmp_path):
    upisi = {}
    ns = SimpleNamespace(checkpoint_dir=tmp_path, global_done_chunks=0,
                         _atomic_write=lambda p, t: upisi.update({p.name: t}))
    blok = '<p><img alt="" src="images/00002.jpg"/></p><p> </p>'
    r, izvor = asyncio.run(P.process_chunk_with_ai(ns, blok, "", "", 0, "a.html"))
    assert (r, izvor) == (blok, "BEZ_TEKSTA")
    assert ns.global_done_chunks == 1 and len(upisi) == 1

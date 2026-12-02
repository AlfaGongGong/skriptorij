def test_zastita_od_visestrukog_pokretanja():
    from api.routes import qualities as q
    k = "knjiga_test.epub"
    q._STIL_U_TIJEKU.pop(k, None)
    q._STIL_ZAVRSENO.pop(k, None)
    assert q._stil_pocni(k, True) is None        # prvi poziv prolazi
    assert q._stil_pocni(k, True)                # drugi dok traje: preskoceno
    assert q._stil_pocni(k, False)               # i rucni dok traje: preskoceno
    q._stil_kraj(k)
    assert q._stil_pocni(k, True)                # automatski odmah poslije: preskoceno
    assert q._stil_pocni(k, False) is None       # rucni ponovni zahtjev prolazi
    q._stil_kraj(k)

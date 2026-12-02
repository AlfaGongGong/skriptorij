from core import apply_overlay as ao


def _ck(tmp_path, tekst):
    ck = tmp_path / "checkpoints"
    ck.mkdir()
    (ck / "a.xhtml_blok_0.chk").write_bytes(tekst.encode("utf-8"))
    return ck


def _citaj(ck):
    return (ck / "a.xhtml_blok_0.chk").read_text("utf-8")


def _tih(*a, **k):
    pass


def test_dodatak_se_ne_mnozi(tmp_path):
    staro = "Sjena se uvijala."
    novo = staro + " \u2014 Javila si!"
    ck = _ck(tmp_path, "<p>" + staro + "</p>")
    isp = [{"id": "1", "fajl": "a.xhtml", "blok": 0, "staro": staro, "novo": novo}]
    s1 = ao.primijeni(ck, isp, log=_tih)
    s2 = ao.primijeni(ck, isp, log=_tih)
    s3 = ao.primijeni(ck, isp, log=_tih)
    assert _citaj(ck).count("Javila si!") == 1
    assert s1["ok"] == 1 and s2["vec"] == 1 and s3["vec"] == 1 and s3["fail"] == 0


def test_ranija_ponavljanja_se_cisti(tmp_path):
    staro = "Sjena se uvijala."
    dod = " \u2014 Javila si!"
    ck = _ck(tmp_path, "<p>" + staro + dod * 5 + "</p>")
    isp = [{"id": "1", "fajl": "a.xhtml", "blok": 0, "staro": staro, "novo": staro + dod}]
    st = ao.primijeni(ck, isp, log=_tih)
    assert _citaj(ck).count("Javila si!") == 1
    assert st["fail"] == 0 and st["vec"] == 1


def test_lanac_dvije_ispravke(tmp_path):
    a, b = "Sjena se uvijala.", "\u2014 Javila si!"
    isp = [{"id": "1", "fajl": "a.xhtml", "blok": 0, "staro": a, "novo": a + " " + b},
           {"id": "2", "fajl": "a.xhtml", "blok": 0, "staro": b, "novo": b + " \u2014 Pljunuo sam."}]
    ck = _ck(tmp_path, "<p>" + a + (" " + b) * 4 + "</p>")
    for _ in range(3):
        st = ao.primijeni(ck, isp, log=_tih)
    t = _citaj(ck)
    assert t.count("Javila si!") == 1 and t.count("Pljunuo sam.") == 1
    assert st["fail"] == 0


def test_html_se_ne_mnozi(tmp_path):
    from core import zavrsi
    wd = tmp_path / "w"
    (wd / "text").mkdir(parents=True)
    ck = wd / "checkpoints"
    ck.mkdir()
    staro = "Sjena se uvijala."
    novo = staro + " \u2014 Javila si!"
    f = wd / "text" / "a.xhtml"
    f.write_text("<html><body><p>" + staro + "</p></body></html>", "utf-8")
    isp = [{"id": "1", "fajl": "a.xhtml", "staro": staro, "novo": novo}]
    for _ in range(3):
        st = zavrsi.primijeni_u_html(ck, isp, log=_tih)
    assert f.read_text("utf-8").count("Javila si!") == 1
    assert st["vec"] == 1
    f.write_text("<p>" + staro + (" \u2014 Javila si!") * 4 + "</p>", "utf-8")
    zavrsi.primijeni_u_html(ck, isp, log=_tih)
    assert f.read_text("utf-8").count("Javila si!") == 1


def test_chk_obrana_pri_citanju():
    from epub.styler import _popravi_chk_tekst as f
    s = '<p class="x04-Body-Text"\u2014 Ti\u2026 Rekla si!</p><p class="a">ok</p>'
    r = f(s)
    assert '<p class="x04-Body-Text">\u2014 Ti\u2026' in r
    assert '<p class="a">ok</p>' in r
    assert f("lice <unknown>prvo</unknown>, a") == "lice prvo, a"
    rep = ("<p>Sjena je pala. \u2014 Javila si da je pad petnaest stopa!"
           + " \u2014 Javila si da je pad petnaest stopa!" * 2 + "</p>")
    assert f(rep).count("Javila si") == 1
    assert f("<p>Ne! Ne! Ne!</p>") == "<p>Ne! Ne! Ne!</p>"


def test_fleksibilno_trazenje_sidra(tmp_path):
    ck = _ck(tmp_path, "<p>svaki <em>metar</em>\u00a0udaljen od   zida.</p>")
    isp = [{"id": "1", "fajl": "a.xhtml", "blok": 0,
            "staro": "svaki metar udaljen od zida", "novo": "svaka stopa udaljena od zida"}]
    st = ao.primijeni(ck, isp, log=_tih)
    assert st["ok"] == 1
    assert "svaka stopa udaljena od zida" in _citaj(ck)
    st = ao.primijeni(ck, isp, log=_tih)
    assert st["vec"] == 1


def test_fleksibilno_odbija_neuparene_tagove(tmp_path):
    # raspon "svaki <em>metar udaljen" ima otvoreni <em> bez zatvaranja -> odbija se
    ck = _ck(tmp_path, "<p>svaki <em>metar udaljen</em> od zida i dalje</p><p>x</p>")
    isp = [{"id": "1", "fajl": "a.xhtml", "blok": 0,
            "staro": "svaki metar udaljen", "novo": "NOVO"}]
    st = ao.primijeni(ck, isp, log=_tih)
    assert st["ok"] == 0 and st["fail"] == 1
    assert "NOVO" not in _citaj(ck)

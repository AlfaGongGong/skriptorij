from core.naslovi import uskladi


def test_naslovi():
    assert uskladi("<p>CHAPTER NINETEEN</p>", "<p>DEVEDESET DEVETO POGLAVLJE</p>") == "<p>DEVETNAESTO POGLAVLJE</p>"
    assert uskladi("<p>CHAPTER TWENTY-FIVE</p>", "<p>DVADESET PETA GLAVA</p>") == "<p>DVADESET PETO POGLAVLJE</p>"
    assert uskladi("<p>CHAPTER THIRTY-EIGHT</p>", "<p>CHAPTER THIRTY-EIGHT</p>") == "<p>TRIDESET OSMO POGLAVLJE</p>"
    assert uskladi("<h1>Chapter 3</h1>", "<h1>Poglavlje 3</h1>") == "<h1>Treće poglavlje</h1>"


def test_proza_ostaje():
    t = "<p>Vrati se na prvo poglavlje.</p>"
    assert uskladi("<p>CHAPTER TWO</p>", t) == t

from core.autor_analiza import _html_imena, _je_engleski, analiziraj_tekst

EN_PROSLO_3 = "He walked to the door and she looked at him. They had waited for hours, and the rain was falling. " * 8
EN_PROSLO_1 = "I walked to the door and my brother looked at me. We had waited for hours, and I was tired. " * 8
EN_PREZENT = (
    "He is tired. She says nothing. He knows the answer. She thinks about it. "
    "He looks at the door. They are waiting. " * 8
)
EN_MRACNO = "Blood and death filled the dark room, and fear was everywhere around him. " * 10
EN_VEDRO = "She smiled with joy and laughter in the warm sun, and he was happy and gentle. " * 10
HR_TEKST = (
    "Marko je otišao u grad i vidio je Anu. Ana je rekla da je bila umorna, a on je pomislio "
    "da nije znao ništa. Oni su došli kasno i bili su sretni. " * 6
)


def test_en_proza_u_proslom_vremenu_nije_sadasnje():
    p = analiziraj_tekst(EN_PROSLO_3)
    assert p["vrijeme"] == "prošlo"
    assert p["lice"] == "treće"


def test_en_prvo_lice():
    assert analiziraj_tekst(EN_PROSLO_1)["lice"] == "prvo"


def test_en_sadasnje_vrijeme():
    assert analiziraj_tekst(EN_PREZENT)["vrijeme"] == "sadašnje"


def test_en_ton():
    assert analiziraj_tekst(EN_MRACNO)["ton"] == "mračan"
    assert analiziraj_tekst(EN_VEDRO)["ton"] == "vedar"


def test_dijalog_ne_mijenja_vrijeme_naracije():
    t = EN_PROSLO_3.replace("him.", 'him. "I am sure that you are right and I know it."', 8)
    assert analiziraj_tekst(t)["vrijeme"] == "prošlo"


def test_prepoznavanje_jezika():
    assert _je_engleski(EN_PROSLO_3) is True
    assert _je_engleski(HR_TEKST) is False


def test_hrvatski_tekst_ostaje_na_starim_pravilima():
    p = analiziraj_tekst(HR_TEKST)
    assert (p["vrijeme"], p["lice"], p["ton"], p["ima_unutarnji"]) == (
        "sadašnje",
        "treće",
        "neutralan",
        True,
    )


def test_poglavlja_prirodnim_redoslijedom():
    imena = ["OEBPS/ch10.xhtml", "OEBPS/ch2.xhtml", "OEBPS/ch1.xhtml"]
    assert _html_imena(imena) == ["OEBPS/ch1.xhtml", "OEBPS/ch2.xhtml", "OEBPS/ch10.xhtml"]


def test_iskljucivanje_po_rijeci_a_ne_podnizu():
    imena = [
        "OEBPS/discovery.xhtml",
        "OEBPS/navarro.xhtml",
        "OEBPS/autocomplete.xhtml",
        "OEBPS/toc.xhtml",
        "OEBPS/nav.xhtml",
        "OEBPS/cover.xhtml",
        "OEBPS/cover-page.xhtml",
        "OEBPS/titlepage.xhtml",
        "OEBPS/style.css",
    ]
    assert _html_imena(imena) == [
        "OEBPS/autocomplete.xhtml",
        "OEBPS/discovery.xhtml",
        "OEBPS/navarro.xhtml",
    ]

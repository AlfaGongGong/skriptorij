# -*- coding: utf-8 -*-
from core.text_utils import detektuj_tip_bloka


def test_engleske_slozenice_nisu_dijalog():
    html = ("<p>The well-known, one-eyed, half-forgotten king ruled the ice-cold, wind-blown north. "
            "His well-worn crown was a one-of-a-kind relic.</p>")
    assert detektuj_tip_bloka(html) != "dijalog"


def test_apostrof_nije_navodnik():
    html = "<p>It's the king's crown, isn't it? They don't know that he's gone.</p>"
    assert detektuj_tip_bloka(html) != "dijalog"


def test_pravi_dijalog_ostaje_dijalog():
    html = "<p>— Dolazi li?</p><p>— Ne, ne dolazi.</p><p>— Dobro.</p>"
    assert detektuj_tip_bloka(html) == "dijalog"
